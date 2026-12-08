import io
import json
import threading
import urllib.error
import urllib.request
import wave
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from agentpilot import alarms_en, server
from agentpilot.agents import AgentError

LONDON = ZoneInfo("Europe/London")
NOW = int(datetime(2026, 12, 8, 10, 0, tzinfo=LONDON).timestamp())  # Tuesday 10:00


def wav(seconds=1.0):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x10\x00" * int(16000 * seconds))
    return b.getvalue()


class FakeAgent:
    name = "Claude Code"

    def __init__(self, reply="**Done.** The build is green. Details: https://x.y/z", fail=False):
        self.reply, self.fail, self.prompts = reply, fail, []

    def ask(self, prompt):
        self.prompts.append(prompt)
        if self.fail:
            raise AgentError("claude not found")
        return self.reply


class FakeTranscriber:
    def __init__(self, text):
        self.text = text

    def transcribe(self, w):
        return self.text, "fake"

    def warm_up(self):
        return False


class FakeSpeech:
    enabled = True

    def __init__(self):
        self.said = []

    def __call__(self, text):
        self.said.append(text)
        return wav(0.5), 0.5


def make_app(conf, text="what is the status of the build", agent=None):
    return server.App(conf, agent=agent or FakeAgent(), transcriber=FakeTranscriber(text), voice=FakeSpeech(),
                      log=lambda m: None, clock=lambda: NOW, background=False, weather=type(
                          "W", (), {"teraz": lambda self: {"temp": 3.4, "kod": 3, "dzien": True}})())


def test_status_features(conf):
    conf["features"]["character"] = "dog"
    conf["notes"]["mode"] = "off"
    code, s = make_app(conf).status()
    assert code == 200 and s["agent"] == "Claude Code"
    assert s["f"] == {"a": True, "c": "dog", "n": False, "v": True, "s": False}
    assert s["ts"] == NOW and s["tz"] == 0 and s["bz"] == [] and s["ev"] == {}


def test_voice_goes_to_agent_and_reply_is_spoken(conf):
    agent = FakeAgent()
    app = make_app(conf, agent=agent)
    code, r = app.voice(wav(), "audio/wav")
    assert code == 200 and r["wait"] and r["said"] == "what is the status of the build"
    assert "Do NOT send emails" in agent.prompts[0]
    st = app.status()[1]["r"]
    assert st["n"] == 1 and st["t"] == "Done. The build is green." and st["bt"] > 1000
    assert app.jobs.audio(st["id"])
    assert app.action({"a": "played", "id": st["id"]})[0] == 200
    assert app.status()[1]["r"]["n"] == 0


def test_agent_error_is_shown_not_spoken(conf):
    app = make_app(conf, agent=FakeAgent(fail=True))
    app.voice(wav(), "audio/wav")
    st = app.status()[1]["r"]
    assert st["err"] is True and "claude not found" in st["t"] and st["bt"] == 0


def test_voice_off_means_text_only(conf):
    conf["voice"]["engine"] = "off"
    app = server.App(conf, agent=FakeAgent(), transcriber=FakeTranscriber("hello"), log=lambda m: None,
                     clock=lambda: NOW, background=False)
    app.voice(wav(), "audio/wav")
    st = app.status()[1]
    assert st["f"]["v"] is False and st["r"]["bt"] == 0 and st["r"]["t"]


def test_alarm_by_voice_english(conf):
    app = make_app(conf, text="Wake me up tomorrow at 7")
    agent = app.agent
    code, r = app.voice(wav(), "audio/wav")
    assert code == 200 and not r["wait"] and not agent.prompts  # nothing to the agent
    assert r["speak"]["t"].startswith("Alarm set tomorrow at 7 a.m.")
    assert r["bz"][0]["r"] == "b"
    id_ = r["bz"][0]["id"]
    code, ring = app.action({"a": "alarm", "id": id_, "do": "ring"})
    assert code == 200 and "3 degrees" in ring["t"]
    assert app.action({"a": "alarm", "id": id_, "do": "snooze"})[1]["bz"][0]["k"] == NOW + 9 * 60
    assert app.action({"a": "alarm", "id": id_, "do": "stop"})[1]["bz"] == []


def test_alarm_by_voice_polish(conf):
    conf["language"] = "pl"
    app = make_app(conf, text="przypomnij mi za 10 minut o praniu")
    code, r = app.voice(wav(), "audio/wav")
    assert r["bz"][0]["k"] == NOW + 600 and "przypomne za 10 minut" in r["speak"]["t"]


def test_alarms_off_go_to_agent(conf):
    conf["features"]["alarms"] = False
    app = make_app(conf, text="wake me up at 7")
    assert app.voice(wav(), "audio/wav")[1]["wait"]
    assert "bz" not in app.status()[1]
    assert app.action({"a": "alarm", "id": "abc", "do": "stop"})[0] == 403


def test_note_to_obsidian_and_off(conf, tmp_path):
    conf["notes"]["mode"] = "obsidian"
    conf["notes"]["vault"] = str(tmp_path / "Vault")
    app = make_app(conf, text="buy milk and call the plumber")
    code, r = app.note(wav(3), "audio/wav")
    assert code == 200
    f = tmp_path / "Vault" / "Inbox" / r["file"]
    assert f.read_text().endswith("buy milk and call the plumber\n") and r["file"].endswith("-voice-note.md")
    assert not app.agent.prompts
    conf["notes"]["mode"] = "off"
    assert app.note(wav(3), "audio/wav")[0] == 403


def test_hook_event_flow(conf):
    app = make_app(conf)
    a = app.event({"kind": "attention", "title": "Claude needs you", "text": "[shop] Allow Bash?"})[1]["id"]
    b = app.event({"kind": "done", "title": "Claude finished", "text": "[shop]"})[1]["id"]
    ev = app.status()[1]["ev"]
    assert ev["id"] == b and ev["k"] == "done" and ev["n"] == 2
    assert app.action({"a": "seen", "id": b})[0] == 200
    assert app.status()[1]["ev"] == {}
    assert app.event({"kind": "bogus"})[0] == 400
    assert a


def test_address_rules():
    assert server.address_allowed("127.0.0.1") and server.address_allowed("192.168.1.5")
    assert server.address_allowed("100.100.1.1") and not server.address_allowed("8.8.8.8")
    assert server.is_loopback("::ffff:127.0.0.1") and not server.is_loopback("192.168.1.5")


@pytest.fixture
def http(conf):
    app = make_app(conf)
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield app, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def call(url, data=None, token="t" * 32, ctype="application/json", headers=None):
    req = urllib.request.Request(url, data=data, headers=dict({"X-Pilot-Token": token, "Content-Type": ctype},
                                                              **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_http_token_and_endpoints(http):
    app, base = http
    assert call(base + "/health", token="")[0] == 200
    assert call(base + "/status", token="wrong")[0] == 401
    code, body = call(base + "/status")
    assert code == 200 and json.loads(body)["f"]["c"] == "cat"
    code, body = call(base + "/voice", wav(), ctype="audio/wav")
    rid = json.loads(app.status()[1]["r"]["id"] and json.dumps(app.status()[1]["r"]["id"]))
    code, audio = call(base + "/audio?id=" + rid)
    assert code == 200 and audio[:4] == b"RIFF"
    assert call(base + "/event", json.dumps({"kind": "done", "title": "x"}).encode())[0] == 200
    assert call(base + "/event", json.dumps({"kind": "done"}).encode(), token="bad")[0] == 401
    assert call(base + "/action", b"[1]")[0] == 400
    assert call(base + "/nope")[0] == 404


def test_english_parser_cases():
    p = lambda t: alarms_en.rozpoznaj(t, NOW, LONDON)  # noqa: E731
    assert p("set an alarm for 6:30 am")["ts"] == int(datetime(2026, 12, 9, 6, 30, tzinfo=LONDON).timestamp())
    assert p("alarm every day at 7")["powtarzaj"] == "codziennie"
    assert p("wake me up on weekdays at 6")["powtarzaj"] == "robocze"
    r = p("remind me in 10 minutes to call mum")
    assert r["ts"] == NOW + 600 and r["tekst"] == "call mum"
    r = p("remind me at 3 pm about the invoice")
    assert r["ts"] == int(datetime(2026, 12, 8, 15, 0, tzinfo=LONDON).timestamp()) and r["tekst"] == "about the invoice"
    assert p("remind me tomorrow to pay rent")["ts"] == int(datetime(2026, 12, 9, 9, 0, tzinfo=LONDON).timestamp())
    assert p("remind me on friday at 10 to send the report")["tekst"] == "send the report"
    assert p("delete all reminders")["typ"] == "usun"
    assert p("what alarms do I have")["typ"] == "lista"
    assert p("wake me up")["typ"] == "blad"
    assert p("what is the weather like") is None
    assert p("fix the failing test in the alarm module") is None


def test_carol_plays_locally_when_enabled(conf):
    conf["features"]["carol"] = True
    for said in ("Zagraj kolędę!", "Zagraj kolendy.", "play jingle bells", "Zaśpiewaj coś świątecznego", "Play a Christmas carol."):
        app = make_app(conf, text=said)
        code, r = app.voice(wav(), "audio/wav")
        assert code == 200 and r["song"] == "jingle" and not r["wait"], said
        assert not app.agent.prompts
    assert make_app(conf).status()[1]["f"]["s"] is True


def test_carol_off_or_long_sentence_goes_to_agent(conf):
    app = make_app(conf, text="zagraj kolędę")
    assert app.voice(wav(), "audio/wav")[1]["wait"]  # feature off by default
    conf["features"]["carol"] = True
    app = make_app(conf, text="play the test suite again and tell me why the jingle bells module fails")
    assert app.voice(wav(), "audio/wav")[1]["wait"]


def test_proxied_requests_work_but_never_post_hook_events(http):
    # VPS mode: nginx/Caddy on the same machine forwards the device (client 127.0.0.1 + X-Forwarded-For).
    app, base = http
    fwd = {"X-Forwarded-For": "203.0.113.7", "X-Real-IP": "203.0.113.7"}
    assert call(base + "/status", headers=fwd)[0] == 200
    assert call(base + "/status", headers=fwd, token="bad")[0] == 401
    ev = json.dumps({"kind": "done", "title": "x"}).encode()
    assert call(base + "/event", ev, headers=fwd)[0] == 403
    assert call(base + "/event", ev, headers={"Forwarded": "for=203.0.113.7"})[0] == 403
    assert call(base + "/event", ev)[0] == 200  # the hook on the VPS itself still works
