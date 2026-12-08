import json
import os
import stat

import pytest

from agentpilot import config as cfg
from agentpilot import wizard

BASE = {"language": "en", "agent": "codex", "workdir": "~/code", "alarms": True, "timezone": "Europe/London",
        "weather": "51.5,-0.12", "character": "dog", "voice": "elevenlabs", "eleven_key": "el-key-123",
        "eleven_voice": "AbCdEfGhIjKlMnOp", "notes": "obsidian", "vault": "~/Vault", "subfolder": "Inbox",
        "network": "home", "wifi_ssid": "Home", "wifi_pass": 'p"w\\d', "host": "mac.local", "hook": False}


def mode(p):
    return stat.S_IMODE(os.stat(p).st_mode)


def test_build_maps_answers():
    conf, sec, dev = wizard.build(BASE, token="x" * 40)
    assert conf["agent"]["type"] == "codex" and conf["features"]["character"] == "dog"
    assert (conf["alarms"]["lat"], conf["alarms"]["lon"]) == (51.5, -0.12)
    assert conf["voice"]["engine"] == "elevenlabs" and conf["voice"]["eleven_voice"] == "AbCdEfGhIjKlMnOp"
    assert conf["notes"]["mode"] == "obsidian" and conf["network"]["mode"] == "home"
    assert sec == {"ELEVENLABS_API_KEY": "el-key-123"}
    assert dev == {"ssid": "Home", "pass": 'p"w\\d', "host": "mac.local", "port": 8788, "token": "x" * 40}
    assert "el-key-123" not in json.dumps(conf)  # keys never in config.json


def test_build_rejects_bad_choice():
    with pytest.raises(cfg.ConfigError):
        wizard.build(dict(BASE, character="dragon"))


def test_write_all_private_files(tmp_path):
    fw = tmp_path / "firmware"
    (fw / "include").mkdir(parents=True)
    settings = tmp_path / "claude" / "settings.json"
    written = wizard.write_all(BASE, str(tmp_path / "cfg"), str(fw), str(settings))
    for name in ("config.json", "secrets.env", "device.json"):
        p = tmp_path / "cfg" / name
        assert str(p) in written and mode(p) == 0o600
    assert mode(tmp_path / "cfg") == 0o700
    h = (fw / "include" / "secrets.h").read_text()
    assert mode(fw / "include" / "secrets.h") == 0o600
    assert '#define PILOT_WIFI_PASS "p\\"w\\\\d"' in h and "#define PILOT_PORT 8788" in h
    assert not settings.exists()  # hook only when asked
    loaded = cfg.load(str(tmp_path / "cfg" / "config.json"))
    assert loaded["secrets_file"] == str(tmp_path / "cfg" / "secrets.env")
    assert cfg.read_secret(loaded, "ELEVENLABS_API_KEY") == "el-key-123"


def test_write_all_installs_hook_only_with_consent(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"model": "opus"}))
    wizard.write_all(dict(BASE, hook=True, voice="system", eleven_key=""), str(tmp_path / "cfg"), None,
                     str(settings))
    data = json.loads(settings.read_text())
    assert data["model"] == "opus" and set(data["hooks"]) == {"Notification", "Stop"}
    assert not (tmp_path / "cfg" / "secrets.env").exists()


class Script:
    def __init__(self, answers):
        self.answers = list(answers)
        self.said = []

    def ask(self, prompt):
        return self.answers.pop(0)

    def say(self, s):
        self.said.append(s)


def test_interactive_polish_vps_mode(monkeypatch):
    monkeypatch.setattr(wizard.shutil, "which", lambda x: None)
    s = Script(["1", "", "t", "", "", "2", "t", "3", "1", "~/notatki", "2", "http://zle", "https://pilot.example.com/",
                "Dom", "haslo"])
    a = wizard.ask_all(wizard.Interactive(ask=s.ask, say=s.say), "pl")
    assert a["agent"] == "claude" and a["character"] == "dog" and a["voice"] == "off" and a["carol"] is True
    assert a["notes"] == "folder" and a["notes_dir"] == "~/notatki"
    assert a["network"] == "vps" and a["vps_url"] == "https://pilot.example.com"
    assert any("https://" in x for x in s.said)  # the bad address was refused once
    assert "host" not in a  # no LAN address question in VPS mode
    assert a["hook"] is False  # no claude on PATH -> not even asked
    assert not s.answers
    conf, _, dev = wizard.build(a)
    assert conf["language"] == "pl" and dev["ssid"] == "Dom"
    assert conf["network"] == {"mode": "vps", "vps_url": "https://pilot.example.com"}
    assert conf["host"] == "127.0.0.1"
    assert dev["url"] == "https://pilot.example.com" and "host" not in dev


def test_build_vps_device_and_secrets_h():
    conf, _, dev = wizard.build(dict(BASE, network="vps", vps_url="https://p.example.com/pilot"), token="t" * 40)
    assert dev == {"ssid": "Home", "pass": 'p"w\\d', "url": "https://p.example.com/pilot", "token": "t" * 40}
    h = wizard.secrets_h(dev)
    assert '#define PILOT_URL "https://p.example.com/pilot"' in h and '#define PILOT_HOST ""' in h


def test_build_vps_needs_https():
    with pytest.raises(cfg.ConfigError):
        wizard.build(dict(BASE, network="vps", vps_url="http://p.example.com"))
    with pytest.raises(cfg.ConfigError):
        wizard.build(dict(BASE, network="vps", vps_url=""))


def test_valid_vps_url():
    assert cfg.valid_vps_url("https://m5-1-2-3-4.sslip.io")
    assert cfg.valid_vps_url("https://example.com:8443/pilot")
    for bad in ("http://x.com", "https://", "https://a b.com", "https://x.com/?t=1", "https://u@x.com",
                "https://x.com/" + "a" * 130):
        assert not cfg.valid_vps_url(bad), bad


def test_interactive_english_hook_question(monkeypatch):
    monkeypatch.setattr(wizard.shutil, "which", lambda x: "/usr/bin/" + x)
    s = Script(["1", "~/proj", "n", "3", "", "1", "3", "1", "Net", "pw", "", "y"])
    a = wizard.ask_all(wizard.Interactive(ask=s.ask, say=s.say), "en")
    assert a["alarms"] is False and a["character"] == "none" and a["notes"] == "off" and a["carol"] is False
    assert a["hook"] is True and a["host"].endswith(".local") or a["host"]


def test_secrets_h_escaping():
    h = wizard.secrets_h({"ssid": "a\"b", "pass": "x", "host": "h", "port": 1, "token": "t"})
    assert '#define PILOT_WIFI_SSID "a\\"b"' in h


def test_default_system_voice_picks_language(monkeypatch):
    class P:
        stdout = "Alex en_US # hi\nZosia pl_PL # czesc\nSamantha en_US # hi\n"
    monkeypatch.setattr(wizard.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(wizard.shutil, "which", lambda x: "/usr/bin/say")
    assert wizard.default_system_voice("pl", lambda *a, **k: P()) == "Zosia"
    assert wizard.default_system_voice("en", lambda *a, **k: P()) == "Samantha"
    assert wizard.build(dict(BASE, system_voice="Zosia"))[0]["voice"]["system_voice"] == "Zosia"
