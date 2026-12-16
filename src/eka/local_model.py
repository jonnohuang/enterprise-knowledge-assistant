"""Adapter for the reviewed CPU model in a network-denied Linux worker."""

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from .query import GenerationUnavailable, InvalidGeneration

_RUNTIME = "4b7fc8c3cc08d5d9afbdc7036ad7e79e1dce1c2cfd4e0717d083b8bc7ca5a882"
_MODEL = "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"
_OPENMP = "87ea4df31c3c9addb78b3b31def152502659c6d4b88e4cfd50696dae5a5911a0"
_RUNTIME_FILE = re.compile(
    r"llama-completion|libllama(?:-common|-completion-impl)?\.so(?:\.[0-9.]+)?"
    r"|libggml(?:-base|-cpu-[a-z0-9._]+)?\.so(?:\.[0-9.]+)?"
)
_SYSTEM_LIBRARIES = (
    "libc.so.6",
    "libm.so.6",
    "libgcc_s.so.1",
    "libstdc++.so.6",
    "libssl.so.3",
    "libcrypto.so.3",
    "libz.so.1",
    "libzstd.so.1",
)
_SYSTEM = Path("/lib/aarch64-linux-gnu")
_BWRAP = "/usr/bin/bwrap"
_LOADER = "/lib/ld-linux-aarch64.so.1"


def _fingerprint(handle):
    value = os.fstat(handle.fileno())
    if not stat.S_ISREG(value.st_mode):
        raise ValueError("Expected a regular local artifact")
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns


def _check(handle, expected):
    before = _fingerprint(handle)
    if (
        hashlib.file_digest(handle, "sha256").hexdigest() != expected
        or _fingerprint(handle) != before
    ):
        raise ValueError("Local inference artifact does not match its approved digest")
    handle.seek(0)
    return before


def _deny_socket_filter(handle):
    # AArch64 seccomp BPF. The worker inherits only files and standard pipes.
    rules = (
        (0x20, 0, 0, 4),  # seccomp_data.arch
        (0x15, 1, 0, 0xC00000B7),  # AUDIT_ARCH_AARCH64
        (0x06, 0, 0, 0x80000000),
        (0x20, 0, 0, 0),  # seccomp_data.nr
        (0x15, 2, 0, 198),  # socket
        (0x15, 1, 0, 199),  # socketpair
        (0x15, 0, 1, 425),  # io_uring_setup
        (0x06, 0, 0, 0x00050001),  # EPERM
        (0x06, 0, 0, 0x7FFF0000),
    )
    handle.write(b"".join(struct.pack("=HBBI", *rule) for rule in rules))
    handle.seek(0)


def _extract(archive, directory):
    with tarfile.open(fileobj=archive, mode="r:gz") as bundle:
        members = [
            item
            for item in bundle.getmembers()
            if Path(item.name).parent == Path("llama-b13304")
            and _RUNTIME_FILE.fullmatch(Path(item.name).name)
            and (item.isfile() or item.issym())
        ]
        bundle.extractall(directory, members=members, filter="data")
    worker = directory / "llama-b13304"
    if not (worker / "llama-completion").is_file() or any(
        item.resolve().parent != worker or not item.is_file() for item in worker.iterdir()
    ):
        raise ValueError("Invalid local inference runtime archive")
    return worker


class LocalQwen:
    """Run one typed completion at a time through the application coordinator."""

    name = "Qwen3-4B-Instruct-2507 Q4_K_M"

    def __init__(self, config):
        if (
            platform.system() != "Linux"
            or platform.machine() != "aarch64"
            or os.geteuid() == 0
            or not Path(_BWRAP).is_file()
        ):
            raise ValueError(
                "Local Qwen requires the reviewed unprivileged Linux ARM64 environment"
            )
        config = config.resolve()
        self._directory = TemporaryDirectory(prefix="eka-local-rag-")
        self._model = None
        try:
            files = json.loads(config.read_text(encoding="utf-8"))
            if type(files) is not dict or set(files) != {
                "runtime_archive",
                "model",
                "openmp_library",
            }:
                raise ValueError("Specify the approved runtime archive, model and OpenMP library")
            if any(type(path) is not str or not path for path in files.values()):
                raise ValueError("Invalid local inference artifact paths")
            paths = {key: config.parent / path for key, path in files.items()}
            self._model = paths["model"].open("rb")
            self._model_fingerprint = _check(self._model, _MODEL)
            directory = Path(self._directory.name)
            with paths["runtime_archive"].open("rb") as archive:
                _check(archive, _RUNTIME)
                self._worker = _extract(archive, directory)
            self._openmp = directory / "libgomp.so.1"
            with paths["openmp_library"].open("rb") as source, self._openmp.open("wb") as target:
                _check(source, _OPENMP)
                shutil.copyfileobj(source, target)
            with self._openmp.open("rb") as verify:
                _check(verify, _OPENMP)
            # Confirm the loader and isolation before opening a listener. No model call.
            self._run(["--version"], None, monotonic() + 10)
        except OSError, ValueError, tarfile.TarError, GenerationUnavailable, TimeoutError:
            self.close()
            raise ValueError("Cannot initialize the pinned, isolated local Qwen worker") from None

    def close(self):
        if self._model is not None:
            self._model.close()
        self._directory.cleanup()

    def _run(self, options, prompt, deadline):
        if deadline <= monotonic():
            raise TimeoutError("Local inference deadline exceeded")
        if _fingerprint(self._model) != self._model_fingerprint:
            raise GenerationUnavailable("Local model changed after verification")
        model_fd = self._model.fileno()
        with os.fdopen(os.memfd_create("eka-network-denial"), "w+b") as policy:
            _deny_socket_filter(policy)
            command = [
                _BWRAP,
                "--unshare-all",
                "--unshare-user",
                "--unshare-net",
                "--disable-userns",
                "--new-session",
                "--die-with-parent",
                "--cap-drop",
                "ALL",
                "--clearenv",
                "--proc",
                "/proc",
                "--dev",
                "/dev",
                "--tmpfs",
                "/tmp",
                "--chdir",
                "/tmp",
                "--seccomp",
                str(policy.fileno()),
                "--ro-bind",
                str(self._worker),
                "/worker",
                "--ro-bind",
                str(self._openmp),
                str(_SYSTEM / "libgomp.so.1"),
                "--ro-bind-fd",
                str(model_fd),
                "/model.gguf",
                "--ro-bind",
                _LOADER,
                _LOADER,
            ]
            for name in _SYSTEM_LIBRARIES:
                path = str(_SYSTEM / name)
                command.extend(("--ro-bind", path, path))
            try:
                result = subprocess.run(
                    [*command, "--", "/worker/llama-completion", *options],
                    env={},
                    pass_fds=(policy.fileno(), model_fd),
                    input=prompt if prompt is not None else b"",
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    timeout=max(0.001, deadline - monotonic()),
                    check=False,
                )
            except subprocess.TimeoutExpired:
                raise TimeoutError("Local inference deadline exceeded") from None
            except OSError:
                raise GenerationUnavailable("Local inference worker unavailable") from None
        if result.returncode != 0 or _fingerprint(self._model) != self._model_fingerprint:
            raise GenerationUnavailable("Local inference worker unavailable")
        return result.stdout

    def generate(self, instruction, payload, schema, *, max_tokens, deadline):
        # Prevent model chat delimiters in question or retrieved data from opening a new role.
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<|", "< |")
        prompt = (
            f"<|im_start|>system\n{instruction}<|im_end|>\n"
            f"<|im_start|>user\n{data}<|im_end|>\n<|im_start|>assistant\n"
        ).encode()
        if len(prompt) > 11_000:
            raise InvalidGeneration("Local model context exceeds its input budget")
        raw = self._run(
            [
                "--offline",
                "-m",
                "/model.gguf",
                "-f",
                "/proc/self/fd/0",
                "-c",
                "4096",
                "-t",
                "6",
                "-tb",
                "6",
                "-b",
                "512",
                "-ub",
                "256",
                "-ngl",
                "0",
                "--no-conversation",
                "--no-display-prompt",
                "--simple-io",
                "--no-warmup",
                "--no-context-shift",
                "--temp",
                "0",
                "-n",
                str(max_tokens),
                "--json-schema",
                json.dumps(schema, separators=(",", ":")),
            ],
            prompt,
            deadline,
        )
        return _decode(raw)


def _decode(raw):
    def unique(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError("Duplicate output key")
        return value

    if len(raw) <= 16_384:
        try:
            value = json.loads(
                raw.decode("utf-8").strip().removesuffix("[end of text]").rstrip(),
                object_pairs_hook=unique,
            )
            if type(value) is dict:
                return value
        except ValueError, RecursionError:
            pass
    raise InvalidGeneration("Local model did not return a valid object")
