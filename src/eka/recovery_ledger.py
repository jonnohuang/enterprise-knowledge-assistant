"""Append-only recovery control records over the existing, halted R1 usage journal."""

from contextlib import closing, contextmanager

from . import recovery
from .campaign import EMBED_INPUT, GEN_INPUT, RATES
from .campaign_transport import UsageLedger
from .egress import CampaignFailure
from .hosted import MAX_OUTPUT_TOKENS

_RECOVERY_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS recovery_activation (
           id INTEGER PRIMARY KEY CHECK (id = 1),
           reference TEXT NOT NULL, proposal_digest TEXT NOT NULL, execution_sha TEXT NOT NULL
       )""",
    """CREATE TABLE IF NOT EXISTS recovery_phases (
           name TEXT PRIMARY KEY, start_after INTEGER NOT NULL, decision_digest TEXT
       )""",
    """CREATE TABLE IF NOT EXISTS recovery_results (
           phase TEXT PRIMARY KEY REFERENCES recovery_phases(name),
           report_digest TEXT NOT NULL UNIQUE, eligible INTEGER NOT NULL CHECK (eligible IN (0, 1))
       )""",
    """CREATE TABLE IF NOT EXISTS recovery_stop (
           id INTEGER PRIMARY KEY CHECK (id = 1), reason TEXT NOT NULL, last_attempt INTEGER NOT NULL
       )""",
    """CREATE TABLE IF NOT EXISTS generation_diagnostics (
           attempt_id INTEGER PRIMARY KEY REFERENCES attempts(id),
           http_status INTEGER, validation_stage TEXT, finish TEXT
       )""",
)

_RESERVATIONS = {
    "token_counts": (0, 0),
    "query_embeddings": (EMBED_INPUT, EMBED_INPUT * RATES[0]),
    "generations": (
        GEN_INPUT + MAX_OUTPUT_TOKENS,
        GEN_INPUT * RATES[1] + MAX_OUTPUT_TOKENS * RATES[2],
    ),
}


class RecoveryLedger(UsageLedger):
    def __init__(self, path, campaign, grant):
        if (
            not grant.reference
            or grant.reference == recovery.R1_REFERENCE
            or grant.proposal_sha256 != recovery.proposal_digest()
        ):
            raise ValueError("Recovery proposal is unauthorized")
        if campaign.manifest_hash != recovery.R1_MANIFEST:
            raise ValueError("Recovery requires the original R1 manifest")
        self.grant = grant
        self.plan = recovery.proposal()
        self._phase = None
        super().__init__(path, campaign, create=False, expected_id=recovery.R1_LEDGER_ID)

    def _check_original(self, db, *, halted=1):
        super()._check_original(db, halted=halted)

    def _activation(self, db):
        return db.execute(
            "SELECT reference, proposal_digest, execution_sha FROM recovery_activation WHERE id = 1"
        ).fetchone()

    def _require_activation(self, db):
        self._check_original(db)
        if self._activation(db) != (
            self.grant.reference,
            self.grant.proposal_sha256,
            self.grant.execution_sha,
        ):
            raise CampaignFailure("forbidden")

    @staticmethod
    def _last_attempt(db):
        return db.execute("SELECT coalesce(max(id), 0) FROM attempts").fetchone()[0]

    def claim(self, slot):
        # Legacy index, browser and evaluator slots remain immutable.
        raise CampaignFailure("forbidden")

    def _eligible_round(self, db, split, round_id):
        raise CampaignFailure("forbidden")

    @contextmanager
    def phase(self, name, decision=None):
        with self.operation():
            with closing(self.connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                recovery.verify_history(db)
                for statement in _RECOVERY_SCHEMA:
                    db.execute(statement)
                if self._activation(db) is None:
                    if name != "validation" or self._last_attempt(db) != recovery.R1_ATTEMPTS:
                        raise CampaignFailure("forbidden")
                    db.execute(
                        "INSERT INTO recovery_activation VALUES (1, ?, ?, ?)",
                        (
                            self.grant.reference,
                            self.grant.proposal_sha256,
                            self.grant.execution_sha,
                        ),
                    )
                self._require_activation(db)
                self._require_running(db)
                self._check_phase_order(db, name, decision)
                start_after = self._last_attempt(db)
                db.execute(
                    "INSERT INTO recovery_phases VALUES (?, ?, ?)",
                    (
                        name,
                        start_after,
                        None if decision is None else decision.file_digest,
                    ),
                )
            self._phase = name, start_after
            try:
                yield start_after
            finally:
                self._phase = None

    def _check_phase_order(self, db, name, decision):
        phases = db.execute(
            """SELECT p.name, r.report_digest, r.eligible FROM recovery_phases p
               LEFT JOIN recovery_results r ON p.name = r.phase ORDER BY p.rowid"""
        ).fetchall()
        index = recovery.PHASES.index(name)
        if tuple(row[0] for row in phases) != recovery.PHASES[:index]:
            raise CampaignFailure("forbidden")
        if not phases:
            if decision is not None:
                raise CampaignFailure("forbidden")
            return
        previous, report_digest, eligible = phases[-1]
        if (
            not eligible
            or decision is None
            or decision.phase != previous
            or decision.report_digest != report_digest
        ):
            raise CampaignFailure("forbidden")

    @staticmethod
    def _require_running(db):
        if db.execute("SELECT 1 FROM recovery_stop").fetchone():
            raise CampaignFailure("limit")

    def require_active(self, db):
        if self._phase is None:
            raise CampaignFailure("forbidden")
        self._require_activation(db)
        self._require_running(db)
        try:
            recovery.verify_history(db)
        except ValueError:
            raise CampaignFailure("security") from None
        if db.execute(
            "SELECT 1 FROM recovery_results WHERE phase = ?", (self._phase[0],)
        ).fetchone():
            raise CampaignFailure("forbidden")

    def _check_reservation(self, db, stage, tokens, cost):
        if _RESERVATIONS.get(stage) != (tokens, cost):
            raise CampaignFailure("security")
        # Includes every historical and recovery reservation, even unfinished attempts.
        super()._check_reservation(db, stage, tokens, cost)
        name, start_after = self._phase
        for lower_bound, budget in (
            (start_after, self.plan["phase_budgets"][name]),
            (recovery.R1_ATTEMPTS, self.plan["total"]),
        ):
            count, used_tokens, used_cost, used_stage = db.execute(
                """SELECT count(*), coalesce(sum(reserved_tokens), 0),
                          coalesce(sum(reserved_cost), 0), count(CASE WHEN stage=? THEN 1 END)
                   FROM attempts WHERE id > ?""",
                (stage, lower_bound),
            ).fetchone()
            stage_key = "count_requests" if stage == "token_counts" else stage
            if (
                count >= budget["attempts"]
                or used_stage >= budget[stage_key]
                or used_tokens + tokens > budget["reserved_tokens"]
                or used_cost + cost > budget["reserved_nano_usd"]
            ):
                raise CampaignFailure("exhausted")

    def _check_finish(self, db, attempt):
        self._require_activation(db)
        if (
            self._phase is None
            or attempt <= self._phase[1]
            or db.execute("SELECT outcome FROM attempts WHERE id = ?", (attempt,)).fetchone()
            != ("unknown",)
        ):
            raise CampaignFailure("security")

    def record_result(self, digest, *, eligible):
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("Invalid recovery report SHA-256")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._require_activation(db)
            phase, start_after = self._phase
            if eligible:
                self._require_running(db)
                if db.execute(
                    "SELECT 1 FROM attempts WHERE id > ? AND outcome = 'unknown'", (start_after,)
                ).fetchone():
                    raise CampaignFailure("security")
            db.execute("INSERT INTO recovery_results VALUES (?, ?, ?)", (phase, digest, eligible))

    def stop(self, reason=None):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._require_activation(db)
            db.execute(
                "INSERT OR IGNORE INTO recovery_stop VALUES (1, ?, ?)",
                (
                    reason or "operator",
                    self._last_attempt(db),
                ),
            )
