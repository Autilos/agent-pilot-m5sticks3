"""Agent adapters: one interface - send a text command, get a text reply.

  claude  headless Claude Code: `claude -p --output-format json` (prompt on stdin)
  codex   `codex exec --sandbox read-only -o <file> -` (prompt on stdin)
  orca    a bot in Orca: `orca orchestration send --to bot:<name>`, reply read from the bot's chat
  api     Anthropic Messages API with your own key (text only, no tools)

Every command gets a safety note: it is a voice message, transcription may contain errors and the agent
must not send emails, pay, publish or change anything outward-facing based on it.
Subprocesses get AGENT_PILOT_INTERNAL=1, so our own Claude Code hook ignores the pilot's own runs.
"""
import json
import os
import re
import secrets
import subprocess
import tempfile
import time

from . import config as cfg

SAFETY = {
    "en": ("---\nThis is a voice message from the Agent Pilot device ({sec:.0f} s, automatic transcription: "
           "{engine}; it may contain errors). If something is unclear, ask. Do NOT send emails, make payments, "
           "publish anything, deploy, merge or change ads based on this message - the user approves such things "
           "at the computer.\nAnswer in plain {lang_name}. Start with the point: the first 1-2 sentences of your "
           "reply are read aloud on a tiny speaker, so no links, tables or code there."),
    "pl": ("---\nTo wiadomość głosowa z pilota Agent Pilot ({sec:.0f} s, transkrypcja automatyczna: {engine}; "
           "może zawierać błędy). Jeśli coś jest niejasne, dopytaj. NIE wysyłaj maili, nie płać, nie publikuj, "
           "nie wdrażaj, nie scalaj ani nie zmieniaj reklam na podstawie tej wiadomości - takie rzeczy "
           "użytkownik zatwierdza przy komputerze.\nOdpowiedz zwykłym językiem po polsku. Zacznij od sedna: "
           "pierwsze 1-2 zdania odpowiedzi pilot przeczyta na głos, więc bez linków, tabel i kodu."),
}
LANG_NAMES = {"en": "English", "pl": "Polish"}


class AgentError(Exception):
    pass


def build_prompt(text, seconds, engine, language="en"):
    note = SAFETY.get(language, SAFETY["en"]).format(sec=seconds, engine=engine,
                                                       lang_name=LANG_NAMES.get(language, "English"))
    return f"{text.strip()}\n\n{note}"


def _env():
    env = dict(os.environ)
    env["AGENT_PILOT_INTERNAL"] = "1"
    return env


def _run(argv, stdin_text, cwd, timeout):
    try:
        p = subprocess.run(argv, input=stdin_text, capture_output=True, text=True, cwd=cwd, timeout=timeout,
                           env=_env())
    except FileNotFoundError as e:
        raise AgentError(f"{os.path.basename(argv[0])} not found - is it installed and on PATH?") from e
    except subprocess.TimeoutExpired as e:
        raise AgentError("The agent did not answer in time") from e
    return p.returncode, p.stdout, p.stderr


def _workdir(conf):
    d = os.path.expanduser(conf["agent"].get("workdir") or "~")
    if not os.path.isdir(d):
        raise AgentError(f"agent.workdir does not exist: {d}")
    return d


class ClaudeCode:
    name = "Claude Code"

    def __init__(self, conf, run=_run):
        self.conf, self.run = conf, run
        self.session_id = None

    def argv(self):
        a = self.conf["agent"]
        argv = [a.get("claude_bin") or "claude", "-p", "--output-format", "json"]
        if a.get("keep_session") and self.session_id:
            argv += ["--resume", self.session_id]
        extra = a.get("claude_args") or []
        if "--dangerously-skip-permissions" in extra:
            raise AgentError("--dangerously-skip-permissions is not allowed from a voice remote")
        return argv + [str(x) for x in extra]

    def ask(self, prompt):
        a = self.conf["agent"]
        code, out, err = self.run(self.argv(), prompt, _workdir(self.conf), float(a.get("timeout_s", 300)))
        try:
            data = json.loads(out)
        except (json.JSONDecodeError, TypeError):
            raise AgentError(f"claude returned no JSON (exit {code}): {(err or out or '')[:160]}")
        if data.get("session_id"):
            self.session_id = data["session_id"]
        if data.get("is_error") or code != 0:
            raise AgentError(f"Claude Code: {str(data.get('result') or data.get('subtype') or 'error')[:160]}")
        return str(data.get("result") or "")


class Codex:
    name = "Codex"

    def __init__(self, conf, run=_run):
        self.conf, self.run = conf, run

    def argv(self, out_file):
        a = self.conf["agent"]
        sandbox = a.get("codex_sandbox", "read-only")
        if sandbox not in ("read-only", "workspace-write"):
            raise AgentError("codex_sandbox must be read-only or workspace-write")
        return [a.get("codex_bin") or "codex", "exec", "--skip-git-repo-check", "--sandbox", sandbox,
                "-C", _workdir(self.conf), "-o", out_file, "-"]

    def ask(self, prompt):
        with tempfile.TemporaryDirectory(prefix="agentpilot-codex-") as d:
            out_file = os.path.join(d, "last.txt")
            code, out, err = self.run(self.argv(out_file), prompt, _workdir(self.conf),
                                      float(self.conf["agent"].get("timeout_s", 300)))
            try:
                with open(out_file, encoding="utf-8") as f:
                    text = f.read()
            except OSError:
                text = ""
        if code != 0 and not text:
            raise AgentError(f"codex exec failed (exit {code}): {(err or '')[-160:]}")
        return text


class Api:
    name = "Claude API"

    def __init__(self, conf, client=None):
        self.conf = conf
        self._client = client

    def client(self):
        if self._client is None:
            try:
                import anthropic
            except ImportError as e:
                raise AgentError("pip install anthropic (needed for agent type 'api')") from e
            key = cfg.read_secret(self.conf, "ANTHROPIC_API_KEY")
            self._client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return self._client

    def ask(self, prompt):
        a = self.conf["agent"]
        model = a.get("api_model") or "claude-opus-5-5"
        kwargs = dict(model=model, max_tokens=int(a.get("api_max_tokens", 1024)),
                      system="You answer voice questions from a small handheld remote. Be brief.",
                      messages=[{"role": "user", "content": prompt}])
        try:
            # Refusal fallback on by default (server side): a declined request is retried on a fallback model.
            r = self.client().beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                                   **kwargs)
        except AgentError:
            raise
        except Exception as e:  # SDK errors: auth, rate limit, network
            raise AgentError(f"API: {type(e).__name__}") from e
        if getattr(r, "stop_reason", None) == "refusal":
            return "The model declined this request."
        return "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")


# ---------- Orca ----------
def find_reply(chat, marker):
    """(state, text): state = waiting | ready | lost. Reply = last assistant message after ours."""
    entries = (chat or {}).get("entries") or []
    start = None
    for i, e in enumerate(entries):
        if e.get("role") == "user" and marker in (e.get("text") or ""):
            start = i
    if start is None:
        return "lost", None
    reply, done = None, False
    for e in entries[start + 1:]:
        if e.get("kind") == "message" and e.get("role") == "user":
            done = True
            break
        if e.get("kind") == "message" and e.get("role") == "assistant":
            t = (e.get("text") or "").strip()
            if t and t != "NO_REPLY":
                reply = t
    if (chat or {}).get("state") == "done":
        done = True
    return ("ready", reply) if done else ("waiting", None)


class Orca:
    name = "Orca"

    def __init__(self, conf, run=_run, sleep=time.sleep, clock=time.time):
        self.conf, self.run, self.sleep, self.clock = conf, run, sleep, clock

    def _json(self, *args, stdin_text=None):
        a = self.conf["agent"]
        code, out, err = self.run([a.get("orca_bin") or "orca", *args, "--json"], stdin_text, None, 30)
        try:
            data = json.loads(out)
        except (json.JSONDecodeError, TypeError):
            raise AgentError(f"Orca returned no JSON (exit {code})")
        if not data.get("ok"):
            raise AgentError(f"Orca: {(data.get('error') or {}).get('message') or 'error'}")
        return data.get("result") or {}

    def _bot(self):
        bot = self.conf["agent"].get("orca_bot") or ""
        if not bot or bot.startswith("-") or len(bot) > 64 or any(c in bot for c in "\n\r\0"):
            raise AgentError("Set agent.orca_bot to the name of an Orca bot")
        return bot

    def ask(self, prompt):
        bot = self._bot()
        marker = f"[pilot:{secrets.token_hex(4)}]"
        res = self._json("orchestration", "send", "--to", f"bot:{bot}", "--type", "handoff",
                         "--subject", "Voice command from Agent Pilot", "--body-file", "-",
                         "--from", self.conf["agent"].get("orca_sender") or "agent-pilot", "--full",
                         stdin_text=prompt + f"\n\nReply in this chat (not by mail).\n{marker}")
        to = ((res or {}).get("message") or {}).get("to_handle") or ""
        chat = to if re.fullmatch(r"orca_session_id:[0-9a-fA-F-]{8,64}", to) else None
        deadline = self.clock() + float(self.conf["agent"].get("timeout_s", 300))
        while self.clock() < deadline:
            self.sleep(5)
            for c in ([chat] if chat else self._recent_chats(bot)):
                state, text = find_reply(self._json("agent", "read", c, "--limit", "100"), marker)
                if state == "ready":
                    return text or ""
                if state == "waiting":
                    chat = c
        raise AgentError("No reply from the Orca bot in time")

    def _recent_chats(self, bot):
        chats = [c for c in self._json("bot", "chats", "--bot", bot).get("chats", [])
                 if str(c.get("closed")).lower() != "true" and c.get("id")]
        chats.sort(key=lambda c: -int(c.get("lastActivityAt") or 0))
        return ["orca_session_id:" + str(c["id"]) for c in chats[:4]]


def make(conf, **kw):
    kind = conf["agent"]["type"]
    cls = {"claude": ClaudeCode, "codex": Codex, "orca": Orca, "api": Api}.get(kind)
    if cls is None:
        raise AgentError(f"Unknown agent type: {kind}")
    return cls(conf, **kw)
