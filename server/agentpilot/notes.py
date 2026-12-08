"""Dictaphone: voice note -> Markdown file in a folder or an Obsidian vault.

Nothing goes to the agent. Note content is never logged. Files are never overwritten
(YYYY-MM-DD-HHMM-voice-note.md, then -2, -3 ...).
"""
import os
import time

from . import config as cfg

NAMES = {"en": "voice-note", "pl": "notatka-glosowa"}


class NoteError(Exception):
    pass


def file_text(text, seconds, engine, when, language="en"):
    stamp = time.strftime("%Y-%m-%d %H:%M", when)
    return ("---\n"
            f"date: {stamp}\n"
            "source: agent-pilot\n"
            f"length: {seconds:.0f} s\n"
            f"transcription: {engine}\n"
            f"tags: [{NAMES.get(language, NAMES['en'])}]\n"
            "---\n\n"
            f"{text.strip()}\n")


def _new_file(folder, base, ext, data):
    os.makedirs(folder, exist_ok=True)
    for n in range(1, 100):
        path = os.path.join(folder, base + (f"-{n}" if n > 1 else "") + ext)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return path
    raise NoteError("Too many notes in this minute.")


def _base(conf, when):
    return time.strftime("%Y-%m-%d-%H%M", when) + "-" + NAMES.get(conf.get("language"), NAMES["en"])


def save(conf, text, seconds, engine, when=None):
    folder = cfg.notes_dir(conf)
    if not folder:
        raise NoteError("Notes are off.")
    when = when or time.localtime()
    data = file_text(text, seconds, engine, when, conf.get("language", "en")).encode("utf-8")
    return _new_file(folder, _base(conf, when), ".md", data)


def save_failed(conf, wav, seconds, when=None):
    """Transcription failed: keep the recording in `recordings/` and leave a note pointing to it."""
    folder = cfg.notes_dir(conf)
    if not folder:
        raise NoteError("Notes are off.")
    when = when or time.localtime()
    wav_path = _new_file(os.path.join(folder, "recordings"), _base(conf, when), ".wav", wav)
    text = f"Transcription failed. Recording: ![[{os.path.basename(wav_path)}]]"
    data = file_text(text, seconds, "none", when, conf.get("language", "en")).encode("utf-8")
    return _new_file(folder, _base(conf, when), ".md", data)
