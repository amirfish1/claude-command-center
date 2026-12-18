"""`ccc send <reply address>` reaches the peer that advertised it.

Regression for OPS-1930: a message header said `reply: ccc send uds:<socket>`,
but `ccc send` passed the socket address to the server as a session id and
failed with repo_required. The sender's registry name also missed because the
census lists sessions under CCC's own title.
"""

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
from unittest import mock

import sender_envelope


def _load_ccc_cli():
    ccc_path = Path(__file__).resolve().parent.parent / "ccc"
    loader = importlib.machinery.SourceFileLoader("ccc_cli_reply_address", str(ccc_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ccc = _load_ccc_cli()
PEER = "f2179abe-7221-4e14-ab20-c97d1d0da7b2"


def _registry(tmp_path, monkeypatch, sock):
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / f"{os.getpid()}.json").write_text(json.dumps({
        "pid": os.getpid(), "sessionId": PEER, "messagingSocketPath": sock,
        "name": "i-want-to-revisit",
    }))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    census = {"sessions": [{"session_id": PEER, "name": "Posthog auditing"}]}
    return mock.patch.object(ccc, "_get_json", return_value=census)


def test_advertised_reply_address_resolves_to_the_advertising_session(tmp_path, monkeypatch):
    sock = "/var/folders/4k/abcdefghijklmnopqrstuvw0000gn/T/cc-socks/3149751.sock"
    attr = sender_envelope.make(PEER, who=sender_envelope.author("session", PEER, "peer", "claude"))
    attr["reply_to"] = {"addr": "uds:" + sock}
    advertised = sender_envelope._COMPACT_RE.match(sender_envelope.header(attr))["reply"]
    with _registry(tmp_path, monkeypatch, sock):
        assert ccc._resolve_target("http://x", advertised) == (PEER, None)
        assert ccc._resolve_target("http://x", "i-want-to-revisit") == (PEER, None)


def test_socket_without_a_live_owner_is_an_error_not_a_server_session_id(tmp_path, monkeypatch):
    with _registry(tmp_path, monkeypatch, "/run/user/1/cc-socks/1.sock"):
        sid, err = ccc._resolve_target("http://x", "uds:/run/user/1/cc-socks/2.sock")
    assert sid is None and "no live session" in err
