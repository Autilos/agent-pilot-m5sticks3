import wave

import pytest

from agentpilot import transcribe


def _wav(path, rate=16000, channels=1, frames=b"\x00\x40" * 1600):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return str(path)


def test_wav_samples_16k_mono_is_an_array_without_pyav(tmp_path):
    np = pytest.importorskip("numpy")
    a = transcribe.wav_samples(_wav(tmp_path / "a.wav"))
    assert isinstance(a, np.ndarray) and a.dtype == np.float32 and len(a) == 1600
    assert abs(float(a[0]) - 0.5) < 1e-6


def test_wav_samples_other_format_falls_back_to_path(tmp_path):
    pytest.importorskip("numpy")
    p = _wav(tmp_path / "b.wav", rate=44100)
    assert transcribe.wav_samples(p) == p
    bad = tmp_path / "c.wav"
    bad.write_bytes(b"not a wav")
    assert transcribe.wav_samples(str(bad)) == str(bad)
