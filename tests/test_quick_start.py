import json
import socket
from pathlib import Path

import pytest


def test_quick_start_reuses_fallback_port_and_stops_only_its_process(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import demo_runtime

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    config = {"EKA_DATABASE": str(tmp_path / "offline.db"), "EKA_PROVIDER": "offline"}
    state = tmp_path / "demo.json"
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        default_port = occupied.getsockname()[1]
        monkeypatch.setattr(demo_runtime, "DEFAULT_PORT", default_port)
        with pytest.raises(RuntimeError, match=f"Port {default_port} is in use"):
            demo_runtime.start(None, state, config, default_port, "offline")
        assert not state.exists()

        chosen = demo_runtime.start(None, state, config, None, "offline")
        record = json.loads(state.read_text())
        try:
            assert chosen != default_port
            assert record["setup"][1] == chosen
            assert demo_runtime.ready(chosen)
            assert demo_runtime.start(record, state, config, None, "offline") == chosen
            with pytest.raises(RuntimeError, match="other settings"):
                demo_runtime.start(record, state, config, default_port, "offline")
        finally:
            demo_runtime.stop(record, state)
        assert not state.exists()
        with socket.create_connection(("127.0.0.1", default_port), timeout=1):
            pass
        assert not demo_runtime.ready(chosen)
