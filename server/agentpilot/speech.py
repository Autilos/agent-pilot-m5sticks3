"""Text -> short spoken WAV for the device speaker.

shorten(): agent replies are long markdown; the device reads only the first 1-2 sentences.
Speech(): engine from config - "system" (macOS `say`; Linux Piper or `espeak-ng`/`espeak`), "elevenlabs"
(user's own API key from the secrets file; falls back to the system voice on any error) or "off".
Output: WAV 16 kHz mono 16-bit with a clean 44-byte header, loudness normalised for the tiny speaker.
Spoken text is never logged.
"""
import array
import io
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave

from . import config as cfg

_SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9„\"(])")


class SpeechError(Exception):
    pass


def clean(text):
    """Markdown, links, IDs, paths -> plain one-line text."""
    t = str(text or "")
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]{0,40})`", r"\1", t)
    t = re.sub(r"`[^`]*`", " ", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"<?(?:https?|file|obsidian)://\S+>?", " ", t)
    t = re.sub(r"\bwww\.\S+", " ", t)
    t = re.sub(r"\[pilot:[^\]]*\]", " ", t)
    t = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", " ", t, flags=re.I)
    t = re.sub(r"\b[0-9a-f]{7,40}\b",
               lambda m: " " if re.search(r"\d", m.group(0)) and re.search(r"[a-f]", m.group(0)) else m.group(0), t)
    t = re.sub(r"(?:~|\.{1,2})?/(?:[\w.@-]+/)+[\w.@-]*", " ", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", t, flags=re.M)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)
    t = re.sub(r"^\s*\|.*\|\s*$", " ", t, flags=re.M)
    t = re.sub(r"(\*\*|__|~~)(.+?)\1", r"\2", t)
    t = re.sub(r"(?<!\w)[*_](\S.*?)[*_](?!\w)", r"\1", t)
    t = t.replace("**", "").replace("__", "")
    t = re.sub(r"[\U0001F300-\U0001FAFF☀-➿✅❌⚠→←•▪·]", " ", t)
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    lines = [l if re.search(r"[.!?…:;]$", l) else l + "." for l in lines]
    t = " ".join(lines)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?])\.+", r"\1", t)
    t = re.sub(r":\.", ".", t)
    return " ".join(t.split())


def shorten(text, sentences=2, max_chars=260):
    t = clean(text)
    if not t:
        return ""
    parts = [z.strip() for z in _SENTENCE.split(t) if z.strip()]
    out = ""
    for z in parts[:sentences]:
        trial = (out + " " + z).strip()
        if out and len(trial) > max_chars:
            break
        out = trial
    if len(out) > max_chars:
        cut = out[: max_chars - 1]
        sp = cut.rfind(" ")
        if sp > max_chars // 2:
            cut = cut[:sp]
        out = cut.rstrip(" ,;:-") + "."
    if out and out[-1] not in ".!?…":
        out += "."
    return out


def louder(frames, target_rms_db=-8.0, peak_db=-1.0):
    """Raise average loudness to target_rms_db and softly compress peaks (tanh) below peak_db."""
    a = array.array("h")
    a.frombytes(frames)
    if not a:
        return frames
    rms = math.sqrt(sum(x * x for x in a) / len(a)) / 32768.0
    if rms <= 1e-5:
        return frames
    gain = 10 ** (target_rms_db / 20.0) / rms
    ceil = 10 ** (peak_db / 20.0)
    knee = 0.5 * ceil
    out = array.array("h", bytes(len(a) * 2))
    for i, x in enumerate(a):
        y = x / 32768.0 * gain
        m = abs(y)
        if m > knee:
            m = knee + (ceil - knee) * math.tanh((m - knee) / (ceil - knee))
            y = m if y > 0 else -m
        out[i] = int(round(y * 32767))
    return out.tobytes()


def wav_from_pcm(frames, rate, target_rms_db=-8.0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(louder(frames, target_rms_db) if target_rms_db is not None else frames)
    return buf.getvalue(), len(frames) / 2 / float(rate)


def _read_wav(path):
    try:
        with wave.open(path, "rb") as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                raise SpeechError("TTS returned an unexpected WAV format")
            return w.readframes(w.getnframes()), w.getframerate()
    except (wave.Error, EOFError) as e:
        raise SpeechError("TTS returned a broken WAV") from e


def _piper_exe(voice_conf):
    """Piper CLI: next to this Python (pip install piper-tts in the same venv) or on PATH."""
    name = voice_conf.get("piper_bin") or "piper"
    if os.path.isabs(name):
        return name if os.access(name, os.X_OK) else None
    beside = os.path.join(os.path.dirname(sys.executable), name)
    return beside if os.access(beside, os.X_OK) else shutil.which(name)


def system_argv(src, dst, voice_conf, language="en", system=None):
    """Command for the offline voice: macOS `say`, Linux Piper (if a model is set) or espeak-ng/espeak."""
    system = system or platform.system()
    if system == "Darwin" and shutil.which("say"):
        argv = ["say", "-r", str(int(voice_conf.get("rate", 185))), "-f", src, "-o", dst,
                "--file-format=WAVE", "--data-format=LEI16@16000"]
        if voice_conf.get("system_voice"):
            argv[1:1] = ["-v", voice_conf["system_voice"]]
        return argv, None
    model = os.path.expanduser(voice_conf.get("piper_model") or "")
    if model:
        exe = _piper_exe(voice_conf)
        if not exe or not os.path.isfile(model):
            raise SpeechError("Piper is set (voice.piper_model) but the program or the model is missing")
        return [exe, "--model", model, "--output_file", dst], src  # text on stdin
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        raise SpeechError("No system voice found: install espeak-ng, set voice.piper_model, or use ElevenLabs")
    return [exe, "-v", voice_conf.get("system_voice") or language, "-f", src, "-w", dst], None


def system_tts(text, voice_conf, language="en", run=subprocess.run):
    """Offline voice (macOS say / Linux Piper or espeak-ng) -> (wav, seconds)."""
    if not text:
        raise SpeechError("Empty text")
    with tempfile.TemporaryDirectory(prefix="agentpilot-tts-") as d:
        src, dst = os.path.join(d, "t.txt"), os.path.join(d, "t.wav")
        with open(src, "w", encoding="utf-8") as f:
            f.write(text)
        argv, stdin_file = system_argv(src, dst, voice_conf, language)
        try:
            if stdin_file:
                with open(stdin_file, "rb") as inp:
                    run(argv, stdin=inp, capture_output=True, timeout=60, check=True)
            else:
                run(argv, capture_output=True, timeout=60, check=True)
        except (OSError, subprocess.SubprocessError) as e:
            raise SpeechError(f"System TTS failed: {type(e).__name__}") from e
        frames, rate = _read_wav(dst)
    return wav_from_pcm(frames, rate, voice_conf.get("rms_db", -8.0))


ELEVEN_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=pcm_16000"


def eleven_tts(text, voice_conf, key, language="en", opener=urllib.request.urlopen):
    if not key:
        raise SpeechError("No ELEVENLABS_API_KEY in the secrets file")
    if not re.fullmatch(r"[A-Za-z0-9]{10,40}", str(voice_conf.get("eleven_voice") or "")):
        raise SpeechError("Bad ElevenLabs voice id")
    body = {"text": text, "model_id": voice_conf.get("eleven_model", "eleven_multilingual_v2"),
            "language_code": language}
    req = urllib.request.Request(ELEVEN_URL.format(voice=voice_conf["eleven_voice"]),
                                 data=json.dumps(body).encode(),
                                 headers={"xi-api-key": key, "Content-Type": "application/json",
                                          "Accept": "audio/pcm"})
    try:
        with opener(req, timeout=float(voice_conf.get("eleven_timeout_s", 6))) as r:
            pcm = r.read()
    except urllib.error.HTTPError as e:
        raise SpeechError(f"ElevenLabs HTTP {e.code}") from e
    except Exception as e:  # URLError, timeout, reset
        raise SpeechError(f"ElevenLabs network: {type(e).__name__}") from e
    if len(pcm) < 3200 or len(pcm) % 2:
        raise SpeechError("ElevenLabs: unexpected audio format")
    return wav_from_pcm(pcm, 16000, voice_conf.get("rms_db", -8.0))


class Speech:
    """Called like a function: speech(text) -> (wav, seconds), or None when voice is off."""

    def __init__(self, conf, log=None, system=None, eleven=None):
        self.conf = conf
        self.log = log or (lambda m: None)
        lang = conf.get("language", "en")
        v = conf["voice"]
        self.system = system or (lambda t: system_tts(t, v, lang))
        self.eleven = eleven or (lambda t: eleven_tts(t, v, cfg.read_secret(conf, "ELEVENLABS_API_KEY"), lang))
        self.last = None

    @property
    def enabled(self):
        return self.conf["voice"]["engine"] != "off"

    def __call__(self, text):
        engine = self.conf["voice"]["engine"]
        if engine == "off" or not text:
            self.last = "off"
            return None
        start = time.monotonic()
        if engine == "elevenlabs":
            try:
                out = self.eleven(text)
                self.last = "elevenlabs"
                self.log(f"speech: elevenlabs {time.monotonic() - start:.1f} s, {len(text)} chars")
                return out
            except SpeechError as e:
                self.log(f"speech: {e} - using the system voice")
        out = self.system(text)
        self.last = "system"
        self.log(f"speech: system {time.monotonic() - start:.1f} s")
        return out
