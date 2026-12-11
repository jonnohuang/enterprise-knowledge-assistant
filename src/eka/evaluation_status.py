"""Separate stopped attempts from completed-case evaluation denominators."""

SECURITY_REASONS = frozenset({"security", "forbidden", "egress_denied"})


def completion(planned, completed, *, reason=None, case=None, completed_repeats=None):
    security = reason in SECURITY_REASONS
    attempted = completed + (case is not None)
    stop = (
        {
            "category": "security" if security else "operational",
            "reason": reason,
            "stage": "case" if case is not None else "setup",
            "case": case,
        }
        if reason is not None
        else None
    )
    if stop is not None and completed_repeats is not None:
        stop["completed_repeats"] = completed_repeats
    return {
        "planned_cases": planned,
        "attempted_cases": attempted,
        "completed_cases": completed,
        "unattempted_cases": None if planned is None else planned - attempted,
        "security_stops": int(security),
        "stop": stop,
    }
