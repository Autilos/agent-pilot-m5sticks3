"""Background work: agent replies, spoken clips and Claude Code hook events, all kept in memory only.

Reply text and audio never touch the disk and are never logged (only lengths and timings).
"""
import secrets
import threading
import time

from .agents import AgentError
from .speech import SpeechError, shorten
from .text import pod_ekran


class Job:
    def __init__(self, id_, label):
        self.id, self.label = id_, label
        self.state = "waiting"  # waiting | ready | error
        self.text = ""
        self.wav = b""
        self.seconds = 0.0
        self.started = time.time()
        self.ready_at = 0.0
        self.played = False
        self.error = ""


class Jobs:
    def __init__(self, conf, agent, speech, log=None, clock=time.time, background=True):
        self.conf, self.agent, self.speech = conf, agent, speech
        self.log = log or (lambda m: None)
        self.clock = clock
        self.background = background
        self._lock = threading.Lock()
        self._agent_lock = threading.Lock()  # one agent run at a time (keeps one session in order)
        self._all = {}

    def _new(self, label):
        job = Job(secrets.token_hex(4), label)
        job.started = self.clock()
        with self._lock:
            self._clean()
            self._all[job.id] = job
        return job

    def ask(self, prompt):
        job = self._new(self.agent.name)
        if self.background:
            threading.Thread(target=self._work, args=(job, prompt), daemon=True, name=f"job-{job.id}").start()
        else:
            self._work(job, prompt)
        return job

    def _work(self, job, prompt):
        start = self.clock()
        try:
            with self._agent_lock:
                reply = self.agent.ask(prompt)
        except AgentError as e:
            job.state, job.error = "error", str(e)
            job.text = str(e)
            self.log(f"agent: error after {self.clock() - start:.0f} s: {e}")
            return
        v = self.conf["voice"]
        job.text = shorten(reply, int(v.get("sentences", 2)), int(v.get("max_chars", 260))) or "-"
        self._voice(job)
        job.state, job.ready_at = "ready", self.clock()
        self.log(f"agent: reply ready after {self.clock() - start:.0f} s ({len(reply)} chars)")

    def _voice(self, job):
        try:
            out = self.speech(job.text) if job.text and job.text != "-" else None
        except SpeechError as e:
            self.log(f"speech: {e}")
            out = None
        if out:
            job.wav, job.seconds = out

    def clip(self, label, text):
        """Ready-made spoken clip (alarm confirmation, alarm ringing). Not announced in /status."""
        job = self._new(label)
        job.text = text
        self._voice(job)
        job.state, job.ready_at, job.played = "ready", self.clock(), True
        return job

    def _clean(self):
        now = self.clock()
        for k, j in list(self._all.items()):
            age = now - (j.ready_at or j.started)
            if age > 7200 or (j.played and now - j.ready_at > 600) or (j.state == "error" and age > 3600):
                del self._all[k]

    def status(self):
        """Field `r` in /status: oldest unplayed finished reply + how many are still running."""
        with self._lock:
            self._clean()
            done = sorted((j for j in self._all.values() if j.state in ("ready", "error") and not j.played),
                          key=lambda j: j.ready_at or j.started)
            running = sum(1 for j in self._all.values() if j.state == "waiting")
        out = {"wait": running, "n": len(done)}
        if done:
            j = done[0]
            out.update({"id": j.id, "b": pod_ekran(j.label, 20), "t": pod_ekran(j.text, 300),
                        "bt": len(j.wav), "s": round(j.seconds, 1), "err": j.state == "error"})
        return out

    def audio(self, id_):
        with self._lock:
            j = self._all.get(id_)
            return j.wav if j is not None and j.state == "ready" and j.wav else None

    def mark_played(self, id_):
        with self._lock:
            j = self._all.get(id_)
            if j is None or j.state == "waiting":
                return False
            j.played = True
            j.ready_at = self.clock()
            return True


class Events:
    """Claude Code hook events (needs approval / finished). Newest unseen one goes to /status `ev`."""

    KINDS = ("attention", "done")

    def __init__(self, clock=time.time, keep=10):
        self.clock, self.keep = clock, keep
        self._lock = threading.Lock()
        self._list = []

    def add(self, kind, title, text=""):
        if kind not in self.KINDS:
            raise ValueError("kind must be attention or done")
        ev = {"id": secrets.token_hex(3), "k": kind, "t": pod_ekran(title, 40), "x": pod_ekran(text, 160),
              "at": int(self.clock()), "seen": False}
        with self._lock:
            self._list.append(ev)
            self._list = self._list[-self.keep:]
        return ev

    def status(self):
        with self._lock:
            fresh = [e for e in self._list if not e["seen"] and self.clock() - e["at"] < 3600]
        if not fresh:
            return {}
        e = fresh[-1]
        return {"id": e["id"], "k": e["k"], "t": e["t"], "x": e["x"], "n": len(fresh)}

    def seen(self, id_):
        """Marks this event and every older one as seen (the device shows only the newest)."""
        with self._lock:
            ids = [e["id"] for e in self._list]
            if id_ not in ids:
                return False
            for e in self._list[: ids.index(id_) + 1]:
                e["seen"] = True
            return True
