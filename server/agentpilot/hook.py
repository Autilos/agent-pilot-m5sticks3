"""Claude Code hook -> Agent Pilot: the remote beeps when Claude needs you or has finished.

Runs as a standalone script (standard library only, no package imports), so the command in
~/.claude/settings.json is simply:  "<python>" "<path>/agentpilot/hook.py"

Claude Code passes the hook input as JSON on stdin:
  Notification  {"hook_event_name": "Notification", "message": "...", "cwd": "..."}  -> "attention"
  Stop          {"hook_event_name": "Stop", "cwd": "..."}                             -> "done"
The event goes ONLY to http://127.0.0.1:<port>/event (this computer). The hook never blocks Claude:
2 s timeout, always exit code 0, no output. Runs started by the pilot itself (AGENT_PILOT_INTERNAL=1)
are skipped, so you do not get a "finished" beep on top of the spoken reply.
"""
import json
import os
import sys
import urllib.request

CONFIG = os.path.expanduser("~/.config/agent-pilot/config.json")
MARK = "agentpilot/hook.py"
TITLES = {
    "en": {"attention": "Claude needs you", "done": "Claude finished"},
    "pl": {"attention": "Claude czeka na Ciebie", "done": "Claude skonczyl"},
}


def event_from_hook(data, language="en", show_text=True):
    """Hook input -> {"kind", "title", "text"} or None (event we do not show)."""
    name = (data or {}).get("hook_event_name") or ""
    project = os.path.basename(str(data.get("cwd") or "").rstrip("/")) if data else ""
    titles = TITLES.get(language, TITLES["en"])
    if name == "Notification":
        msg = str(data.get("message") or "")
        text = msg if show_text else ""
        if project:
            text = f"[{project}] {text}".strip()
        return {"kind": "attention", "title": titles["attention"], "text": text[:300]}
    if name == "Stop":
        return {"kind": "done", "title": titles["done"], "text": f"[{project}]" if project else ""}
    return None


def send(event, conf, opener=urllib.request.urlopen):
    req = urllib.request.Request(
        f"http://127.0.0.1:{int(conf.get('port', 8788))}/event",
        data=json.dumps(event).encode(),
        headers={"Content-Type": "application/json", "X-Pilot-Token": conf.get("token", "")})
    with opener(req, timeout=2) as r:
        return r.status


def main(stdin=sys.stdin, environ=os.environ, config_path=None, opener=urllib.request.urlopen):
    try:
        if environ.get("AGENT_PILOT_INTERNAL") == "1":
            return 0
        with open(config_path or environ.get("AGENT_PILOT_CONFIG") or CONFIG, encoding="utf-8") as f:
            conf = json.load(f)
        data = json.loads(stdin.read() or "{}")
        ev = event_from_hook(data, conf.get("language", "en"), (conf.get("hook") or {}).get("show_text", True))
        if ev:
            send(ev, conf, opener)
    except Exception:  # the pilot being off must never disturb Claude Code
        pass
    return 0


# ---------- installing into ~/.claude/settings.json ----------
def hook_command(python=None, script=None):
    python = python or sys.executable
    script = script or os.path.abspath(__file__)
    return f'"{python}" "{script}"'


def _has_ours(entries):
    return any(MARK in (h.get("command") or "") for e in entries or [] for h in (e.get("hooks") or []))


def install(settings_path, command, backup=True):
    """Adds Notification and Stop hooks. Keeps everything else; a backup copy is written first.
    Returns the list of events added (empty = already there)."""
    data, raw = {}, None
    if os.path.exists(settings_path):
        with open(settings_path, encoding="utf-8") as f:
            raw = f.read()
        data = json.loads(raw) if raw.strip() else {}
    hooks = data.setdefault("hooks", {})
    added = []
    for name in ("Notification", "Stop"):
        entries = hooks.setdefault(name, [])
        if not _has_ours(entries):
            entries.append({"hooks": [{"type": "command", "command": command, "timeout": 5}]})
            added.append(name)
    if not added:
        return []
    bak = settings_path + ".agent-pilot.bak"
    if backup and raw is not None and not os.path.exists(bak):  # keep the very first original
        with open(bak, "w", encoding="utf-8") as f:
            f.write(raw)
    os.makedirs(os.path.dirname(settings_path) or ".", exist_ok=True)
    tmp = settings_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, settings_path)
    return added


def uninstall(settings_path):
    if not os.path.exists(settings_path):
        return []
    with open(settings_path, encoding="utf-8") as f:
        data = json.load(f)
    removed = []
    for name, entries in list((data.get("hooks") or {}).items()):
        keep = [e for e in entries if not _has_ours([e])]
        if len(keep) != len(entries):
            removed.append(name)
            if keep:
                data["hooks"][name] = keep
            else:
                del data["hooks"][name]
    if removed:
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
    return removed


if __name__ == "__main__":
    sys.exit(main())
