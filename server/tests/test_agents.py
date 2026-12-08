import json
import os
from types import SimpleNamespace

import pytest

from agentpilot import agents


class FakeRun:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, argv, stdin_text, cwd, timeout):
        self.calls.append((argv, stdin_text, cwd))
        r = self.results.pop(0)
        return r(argv) if callable(r) else r


def test_prompt_has_safety_note_en_and_pl():
    en = agents.build_prompt("check the build", 3, "faster_whisper", "en")
    assert en.startswith("check the build")
    assert "Do NOT send emails" in en and "may contain errors" in en
    pl = agents.build_prompt("sprawdź build", 3, "faster_whisper", "pl")
    assert "NIE wysyłaj maili" in pl and "po polsku" in pl


def test_subprocess_env_marks_internal_runs():
    assert agents._env()["AGENT_PILOT_INTERNAL"] == "1"


def test_claude_headless_json_and_resume(conf):
    out1 = json.dumps({"type": "result", "result": "Build is green.", "session_id": "s-1", "is_error": False})
    out2 = json.dumps({"type": "result", "result": "Done.", "session_id": "s-1", "is_error": False})
    run = FakeRun((0, out1, ""), (0, out2, ""))
    a = agents.ClaudeCode(conf, run=run)
    assert a.ask("prompt one") == "Build is green."
    argv, stdin, cwd = run.calls[0]
    assert argv[:4] == ["claude", "-p", "--output-format", "json"]
    assert stdin == "prompt one" and "prompt one" not in argv  # prompt never in argv (ps)
    assert cwd == conf["agent"]["workdir"]
    a.ask("prompt two")
    assert run.calls[1][0][4:6] == ["--resume", "s-1"]


def test_claude_error_and_forbidden_flag(conf):
    run = FakeRun((1, json.dumps({"is_error": True, "result": "Not logged in"}), ""))
    with pytest.raises(agents.AgentError, match="Not logged in"):
        agents.ClaudeCode(conf, run=run).ask("x")
    conf["agent"]["claude_args"] = ["--dangerously-skip-permissions"]
    with pytest.raises(agents.AgentError):
        agents.ClaudeCode(conf, run=FakeRun()).ask("x")


def test_claude_not_json(conf):
    with pytest.raises(agents.AgentError, match="no JSON"):
        agents.ClaudeCode(conf, run=FakeRun((0, "oops", ""))).ask("x")


def test_codex_exec_reads_last_message(conf):
    def write_answer(argv):
        out = argv[argv.index("-o") + 1]
        with open(out, "w") as f:
            f.write("Tests pass.")
        return 0, "", ""
    run = FakeRun(write_answer)
    assert agents.Codex(conf, run=run).ask("run tests") == "Tests pass."
    argv, stdin, _ = run.calls[0]
    assert argv[:2] == ["codex", "exec"] and argv[-1] == "-"
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert stdin == "run tests"


def test_codex_refuses_full_access_and_reports_failure(conf):
    conf["agent"]["codex_sandbox"] = "danger-full-access"
    with pytest.raises(agents.AgentError):
        agents.Codex(conf, run=FakeRun()).ask("x")
    conf["agent"]["codex_sandbox"] = "read-only"
    with pytest.raises(agents.AgentError, match="exit 1"):
        agents.Codex(conf, run=FakeRun((1, "", "auth needed"))).ask("x")


def test_workdir_must_exist(conf):
    conf["agent"]["workdir"] = "/no/such/dir/xyz"
    with pytest.raises(agents.AgentError, match="workdir"):
        agents.ClaudeCode(conf, run=FakeRun()).ask("x")


class FakeClient:
    def __init__(self, stop="end_turn"):
        self.kw = None
        self.stop = stop
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.kw = kw
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text="Hi there.")])


def test_api_adapter_uses_default_model_and_fallbacks(conf):
    c = FakeClient()
    assert agents.Api(conf, client=c).ask("hello") == "Hi there."
    assert c.kw["model"] == "claude-opus-5-5"
    assert c.kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in c.kw["betas"]
    assert agents.Api(conf, client=FakeClient("refusal")).ask("x").startswith("The model declined")


def test_orca_send_and_read_reply(conf):
    conf["agent"]["type"] = "orca"
    conf["agent"]["orca_bot"] = "Helper"
    sent = {}

    def send(argv):
        sent["argv"] = argv
        return 0, json.dumps({"ok": True, "result": {"message": {"to_handle": "orca_session_id:abcd1234-0000"}}}), ""

    def read(argv):
        marker = sent["stdin"].split("\n")[-1]
        chat = {"state": "done", "entries": [
            {"kind": "message", "role": "user", "text": "cmd " + marker},
            {"kind": "message", "role": "assistant", "text": "All good."}]}
        return 0, json.dumps({"ok": True, "result": chat}), ""

    run = FakeRun(send, read)
    orig = run.__call__

    def capture(argv, stdin_text, cwd, timeout):
        if stdin_text:
            sent["stdin"] = stdin_text
        return orig(argv, stdin_text, cwd, timeout)

    a = agents.make(conf, run=capture, sleep=lambda s: None)
    assert a.ask("check") == "All good."
    assert sent["argv"][1:5] == ["orchestration", "send", "--to", "bot:Helper"]
    assert "--dangerously" not in " ".join(sent["argv"])


def test_orca_needs_bot_name(conf):
    conf["agent"]["type"] = "orca"
    with pytest.raises(agents.AgentError, match="orca_bot"):
        agents.make(conf, run=FakeRun(), sleep=lambda s: None).ask("x")


def test_find_reply_states():
    m = "[pilot:1]"
    assert agents.find_reply({"entries": []}, m)[0] == "lost"
    waiting = {"state": "working", "entries": [{"kind": "message", "role": "user", "text": m}]}
    assert agents.find_reply(waiting, m) == ("waiting", None)


def test_make_unknown(conf):
    conf["agent"]["type"] = "x"
    with pytest.raises(agents.AgentError):
        agents.make(conf)
