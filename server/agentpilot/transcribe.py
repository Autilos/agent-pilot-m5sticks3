"""Recording from the device: WAV/PCM 16 kHz -> text. Local only, nothing leaves the computer.

Order in "auto" mode:
  1. faster_whisper (pip install faster-whisper) - offline after the first model download,
  2. `whisper` CLI (openai-whisper, runs locally),
  3. `whisper-cli` from whisper.cpp + a ggml model file set in transcription.whisper_cpp_model.
"""
import io
import os
import shutil
import struct
import subprocess
import tempfile
import threading
import wave

MAX_BYTES = 2 * 1024 * 1024
MAX_BYTES_NOTE = 4_300_000  # ~130 s at 16 kHz 16-bit mono


class AudioError(Exception):
    pass


def wav_samples(path):
    """16 kHz mono 16-bit WAV -> float32 array for faster-whisper, without PyAV (some PyAV releases break
    faster-whisper's decode_audio: "open() got an unexpected keyword argument 'metadata_errors'").
    Any other format: the path itself, decoded by faster-whisper."""
    try:
        import numpy as np
        with wave.open(path, "rb") as w:
            if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
                return path
            frames = w.readframes(w.getnframes())
        return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    except (ImportError, wave.Error, EOFError):
        return path


def pcm_to_wav(pcm, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def normalize_recording(data, content_type="", max_seconds=15, max_bytes=MAX_BYTES):
    """Returns (valid 16-bit mono WAV, length in seconds)."""
    if not data:
        raise AudioError("Empty recording.")
    if len(data) > max_bytes:
        raise AudioError("Recording too large.")
    typ = (content_type or "").lower()
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        wav = data
    elif "l16" in typ or "pcm" in typ or "octet-stream" in typ:
        wav = pcm_to_wav(data[: len(data) // 2 * 2])
    else:
        raise AudioError("Unknown format (send WAV or 16 kHz PCM with Content-Type audio/L16).")
    try:
        with wave.open(io.BytesIO(wav), "rb") as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                raise AudioError("Expected 16-bit mono.")
            seconds = w.getnframes() / float(w.getframerate() or 1)
    except (wave.Error, EOFError, struct.error) as e:
        raise AudioError(f"Broken WAV: {e}")
    if seconds < 0.3:
        raise AudioError("Recording too short.")
    if seconds > float(max_seconds) + 1:
        raise AudioError("Recording too long.")
    return wav, seconds


class Transcriber:
    def __init__(self, conf):
        self.conf = conf
        self.t = conf["transcription"]
        self.language = conf.get("language", "en")
        self._model = None
        self._lock = threading.Lock()

    def available(self):
        engines = []
        try:
            import faster_whisper  # noqa: F401
            engines.append("faster_whisper")
        except Exception:
            pass
        if shutil.which("whisper"):
            engines.append("whisper_cli")
        if shutil.which("whisper-cli") and self.t.get("whisper_cpp_model"):
            engines.append("whisper_cpp")
        return engines

    def choose(self):
        want = self.t.get("engine", "auto")
        have = self.available()
        if want != "auto":
            if want not in have:
                raise AudioError(f"Engine {want} not available (found: {', '.join(have) or 'none'}).")
            return want
        if not have:
            raise AudioError("No transcription engine. Install: pip install faster-whisper")
        return have[0]

    def warm_up(self):
        try:
            if self.choose() == "faster_whisper":
                self._faster_whisper(None, None)
                return True
        except Exception:
            pass
        return False

    def transcribe(self, wav):
        engine = self.choose()
        with tempfile.TemporaryDirectory(prefix="agentpilot-") as d:
            path = os.path.join(d, "rec.wav")
            with open(path, "wb") as f:
                f.write(wav)
            text = getattr(self, "_" + engine)(path, d)
        return " ".join((text or "").split()), engine

    def _faster_whisper(self, path, _d):
        from faster_whisper import WhisperModel
        with self._lock:
            if self._model is None:
                self._model = WhisperModel(self.t.get("model", "small"), device="cpu", compute_type="int8")
            if path is None:
                return ""
            segments, _ = self._model.transcribe(wav_samples(path), language=self.language, vad_filter=True,
                                                 beam_size=5)
            return " ".join(s.text.strip() for s in segments)

    def _whisper_cli(self, path, d):
        subprocess.run(["whisper", path, "--language", self.language, "--model", self.t.get("model", "small"),
                        "--output_format", "txt", "--output_dir", d, "--fp16", "False"],
                       capture_output=True, timeout=180, check=True)
        with open(os.path.join(d, "rec.txt"), encoding="utf-8") as f:
            return f.read()

    def _whisper_cpp(self, path, d):
        out = os.path.join(d, "out")
        subprocess.run(["whisper-cli", "-m", os.path.expanduser(self.t["whisper_cpp_model"]), "-l", self.language,
                        "-f", path, "-otxt", "-of", out, "-nt"], capture_output=True, timeout=180, check=True)
        with open(out + ".txt", encoding="utf-8") as f:
            return f.read()
