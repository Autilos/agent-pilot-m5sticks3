import io
import urllib.error

import pytest

from agentpilot import speech


def test_shorten_cleans_markdown():
    t = speech.shorten("## Result\n**Tests pass.** See `src/app.py` and https://ci.example/run/1.\n- next item\nMore text.", 2)
    assert t == "Result. Tests pass."


def test_shorten_limits_length():
    t = speech.shorten("A " * 400, 2, 50)
    assert len(t) <= 50 and t.endswith(".")


def test_wav_from_pcm_header():
    w, sec = speech.wav_from_pcm(b"\x00\x10" * 16000, 16000)
    assert w[:4] == b"RIFF" and len(w) == 44 + 32000 and sec == 1.0


def test_elevenlabs_falls_back_to_system(conf):
    conf["voice"]["engine"] = "elevenlabs"
    logs = []

    def bad(t):
        raise speech.SpeechError("ElevenLabs HTTP 401")

    s = speech.Speech(conf, logs.append, system=lambda t: (b"RIFFsys", 1.0), eleven=bad)
    assert s("hi") == (b"RIFFsys", 1.0) and s.last == "system"
    assert any("401" in l for l in logs) and not any("hi" in l for l in logs)


def test_voice_off_returns_none(conf):
    conf["voice"]["engine"] = "off"
    s = speech.Speech(conf, system=lambda t: pytest.fail("no TTS when off"))
    assert s("hello") is None and not s.enabled


def test_eleven_request_uses_key_header_and_validates_voice(conf):
    got = {}

    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def opener(req, timeout):
        got["key"], got["url"] = req.get_header("Xi-api-key"), req.full_url
        return R(b"\x01\x00" * 4000)

    w, sec = speech.eleven_tts("hello", conf["voice"], "secret-key", "en", opener)
    assert got["key"] == "secret-key" and conf["voice"]["eleven_voice"] in got["url"] and sec == 0.25
    with pytest.raises(speech.SpeechError, match="No ELEVENLABS"):
        speech.eleven_tts("x", conf["voice"], "", "en", opener)
    with pytest.raises(speech.SpeechError, match="voice id"):
        speech.eleven_tts("x", dict(conf["voice"], eleven_voice="../x"), "k", "en", opener)

    def http_err(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 429, "quota", {}, None)
    with pytest.raises(speech.SpeechError, match="429"):
        speech.eleven_tts("x", conf["voice"], "k", "en", http_err)


def test_read_secret_file_and_env(conf, tmp_path, monkeypatch):
    from agentpilot import config as cfg
    (tmp_path / "secrets.env").write_text("# keys\nELEVENLABS_API_KEY='abc'\n")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert cfg.read_secret(conf, "ELEVENLABS_API_KEY") == "abc"
    monkeypatch.setenv("ELEVENLABS_API_KEY", "env")
    assert cfg.read_secret(conf, "ELEVENLABS_API_KEY") == "env"
