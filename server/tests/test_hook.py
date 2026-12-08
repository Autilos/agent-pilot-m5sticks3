import io
import json

from agentpilot import hook


def test_event_mapping():
    ev = hook.event_from_hook({"hook_event_name": "Notification", "message": "Claude needs your permission to use Bash",
                               "cwd": "/home/u/shop"}, "en")
    assert ev == {"kind": "attention", "title": "Claude needs you",
                  "text": "[shop] Claude needs your permission to use Bash"}
    assert hook.event_from_hook({"hook_event_name": "Stop", "cwd": "/x/app"}, "pl") == \
        {"kind": "done", "title": "Claude skonczyl", "text": "[app]"}
    assert hook.event_from_hook({"hook_event_name": "PreToolUse"}) is None
    hidden = hook.event_from_hook({"hook_event_name": "Notification", "message": "secret", "cwd": "/p"}, "en", False)
    assert "secret" not in hidden["text"]


def test_main_posts_to_localhost(tmp_path):
    cfgp = tmp_path / "c.json"
    cfgp.write_text(json.dumps({"token": "tok", "port": 9999, "language": "en"}))
    seen = {}

    class R:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def opener(req, timeout):
        seen["url"], seen["tok"], seen["body"], seen["timeout"] = req.full_url, req.get_header("X-pilot-token"), \
            json.loads(req.data), timeout
        return R()

    stdin = io.StringIO(json.dumps({"hook_event_name": "Stop", "cwd": "/a/b"}))
    assert hook.main(stdin, {}, str(cfgp), opener) == 0
    assert seen["url"] == "http://127.0.0.1:9999/event" and seen["tok"] == "tok" and seen["timeout"] == 2
    assert seen["body"]["kind"] == "done"


def test_main_never_fails_and_skips_internal(tmp_path):
    def boom(*a, **k):
        raise OSError("server down")
    cfgp = tmp_path / "c.json"
    cfgp.write_text(json.dumps({"token": "tok"}))
    assert hook.main(io.StringIO('{"hook_event_name": "Stop"}'), {}, str(cfgp), boom) == 0
    assert hook.main(io.StringIO("not json"), {}, str(cfgp), boom) == 0
    assert hook.main(io.StringIO("{}"), {}, str(tmp_path / "missing.json"), boom) == 0
    called = []
    assert hook.main(io.StringIO('{"hook_event_name": "Stop"}'), {"AGENT_PILOT_INTERNAL": "1"}, str(cfgp),
                     lambda *a, **k: called.append(1)) == 0
    assert not called


def test_install_is_idempotent_keeps_settings_and_backup(tmp_path):
    p = tmp_path / "settings.json"
    original = {"permissions": {"allow": ["Read"]},
                "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
    p.write_text(json.dumps(original))
    cmd = hook.hook_command("/usr/bin/python3", "/opt/ap/agentpilot/hook.py")
    assert hook.install(str(p), cmd) == ["Notification", "Stop"]
    assert hook.install(str(p), cmd) == []
    data = json.loads(p.read_text())
    assert data["permissions"] == original["permissions"]
    assert len(data["hooks"]["Stop"]) == 2 and data["hooks"]["Stop"][0]["hooks"][0]["command"] == "echo mine"
    assert json.loads((tmp_path / "settings.json.agent-pilot.bak").read_text()) == original
    assert sorted(hook.uninstall(str(p))) == ["Notification", "Stop"]
    data = json.loads(p.read_text())
    assert data["hooks"] == {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}


def test_install_creates_file(tmp_path):
    p = tmp_path / "new" / "settings.json"
    hook.install(str(p), hook.hook_command())
    assert "agentpilot/hook.py" in p.read_text()
