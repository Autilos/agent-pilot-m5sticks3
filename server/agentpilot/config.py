"""Configuration. The file lives OUTSIDE the repository: ~/.config/agent-pilot/config.json (chmod 600).

API keys (ElevenLabs, Anthropic) are NOT stored here but in a separate secrets file
(default ~/.config/agent-pilot/secrets.env, chmod 600, KEY=value lines).
"""
import copy
import json
import os
import secrets

CONFIG_DIR = os.path.expanduser("~/.config/agent-pilot")
DEFAULT_PATH = os.path.join(CONFIG_DIR, "config.json")

DEFAULTS = {
    "token": "",
    # 0.0.0.0 = all interfaces; the server still rejects addresses outside LAN/localhost/Tailscale.
    "host": "0.0.0.0",
    "port": 8788,
    # Language of the wizard, spoken phrases and voice-command parsing: "en" | "pl".
    "language": "en",
    "agent": {
        # claude | codex | orca | api
        "type": "claude",
        # Folder the agent works in (claude -p / codex exec run there).
        "workdir": "~",
        "timeout_s": 300,
        "claude_bin": "claude",
        # Extra arguments for `claude -p`, e.g. ["--allowedTools", "Read,Grep"]. Empty = Claude Code's
        # own permission settings apply; anything that needs approval is refused in headless mode.
        "claude_args": [],
        # Keep one conversation: next voice command resumes the previous session (--resume <id>).
        "keep_session": True,
        "codex_bin": "codex",
        # read-only | workspace-write (danger-full-access is refused by the server).
        "codex_sandbox": "read-only",
        "orca_bin": "orca",
        "orca_bot": "",
        "orca_sender": "agent-pilot",
        "api_model": "claude-opus-5-5",
        "api_max_tokens": 1024,
    },
    "features": {
        "alarms": True,
        # cat | dog | none
        "character": "cat",
        # "play Jingle Bells" / "zagraj kolędę": melody on the device, recognised locally (no agent).
        "carol": False,
    },
    "voice": {
        # system (macOS say; Linux: piper if piper_model is set, else espeak-ng)
        # | elevenlabs (your own key) | off (text only on screen)
        "engine": "system",
        "system_voice": "",
        # Linux only: path to a Piper voice (.onnx, e.g. pl_PL-gosia-medium.onnx); empty = espeak-ng.
        "piper_model": "",
        "piper_bin": "piper",
        "rate": 185,
        "eleven_voice": "21m00Tcm4TlvDq8ikWAM",
        "eleven_model": "eleven_multilingual_v2",
        "eleven_timeout_s": 6,
        "rms_db": -8.0,
        "sentences": 2,
        "max_chars": 260,
    },
    "notes": {
        # folder | obsidian | off
        "mode": "folder",
        "dir": "~/Documents/Voice notes",
        "vault": "",
        "subfolder": "Inbox",
        "max_seconds": 125,
    },
    "network": {
        # home = device and computer on the same Wi-Fi.
        # vps  = this server runs on a VPS behind an HTTPS reverse proxy (nginx or Caddy); the device
        #        connects to vps_url (https://...) and the server listens on 127.0.0.1 only.
        "mode": "home",
        "vps_url": "",
    },
    "alarms": {
        "file": "~/.config/agent-pilot/alarms.json",
        # IANA zone, e.g. "Europe/London". Empty = the computer's local zone.
        "timezone": "",
        # Weather in the alarm text (Open-Meteo, no key). Empty = no weather.
        "lat": None,
        "lon": None,
        "snooze_alarm_min": 9,
        "snooze_reminder_min": 10,
    },
    "transcription": {
        # auto | faster_whisper | whisper_cli | whisper_cpp
        "engine": "auto",
        "model": "small",
        "whisper_cpp_model": "",
        "max_seconds": 15,
    },
    "hook": {
        # Show the first words of Claude's message on the device (Notification text). Off = only the event type.
        "show_text": True,
    },
    "secrets_file": "~/.config/agent-pilot/secrets.env",
}


class ConfigError(Exception):
    pass


def deep_merge(base, extra):
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def validate(conf):
    if not conf.get("token") or len(conf["token"]) < 24:
        raise ConfigError("Token is empty or too short (min. 24 characters). Run: python3 -m agentpilot setup")
    if conf["agent"]["type"] not in ("claude", "codex", "orca", "api"):
        raise ConfigError("agent.type must be claude, codex, orca or api.")
    if conf["agent"].get("codex_sandbox") not in ("read-only", "workspace-write"):
        raise ConfigError("agent.codex_sandbox must be read-only or workspace-write.")
    if conf["voice"]["engine"] not in ("system", "elevenlabs", "off"):
        raise ConfigError("voice.engine must be system, elevenlabs or off.")
    if conf["notes"]["mode"] not in ("folder", "obsidian", "off"):
        raise ConfigError("notes.mode must be folder, obsidian or off.")
    if conf["features"]["character"] not in ("cat", "dog", "none"):
        raise ConfigError("features.character must be cat, dog or none.")
    if conf["language"] not in ("en", "pl"):
        raise ConfigError("language must be en or pl.")
    if conf["network"]["mode"] not in ("home", "vps"):
        raise ConfigError("network.mode must be home or vps.")
    if conf["network"]["mode"] == "vps" and not valid_vps_url(conf["network"].get("vps_url")):
        raise ConfigError("network.vps_url must be an https:// address (e.g. https://pilot.example.com).")
    return conf


def valid_vps_url(url):
    """https://host[:port][/path], no spaces, query or fragment; at most 128 characters (device limit)."""
    url = str(url or "")
    if not url.startswith("https://") or len(url) > 128 or any(c in url for c in " ?#\"'\\"):
        return False
    host = url[len("https://"):].split("/", 1)[0]
    return bool(host) and "@" not in host


def load(path=None):
    path = path or os.environ.get("AGENT_PILOT_CONFIG") or DEFAULT_PATH
    if not os.path.exists(path):
        raise ConfigError(f"No config file {path}. Run: python3 -m agentpilot setup")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    conf = validate(deep_merge(DEFAULTS, data))
    conf["_path"] = path
    return conf


def new_token():
    return secrets.token_urlsafe(32)


def write_private(path, text):
    """Write a file readable only by the owner (chmod 600), creating the folder (chmod 700)."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o600)
    return path


def save(conf, path=None):
    path = path or DEFAULT_PATH
    clean = {k: v for k, v in conf.items() if not k.startswith("_")}
    return write_private(path, json.dumps(clean, ensure_ascii=False, indent=2) + "\n")


def read_secret(conf, name):
    """KEY=value from the secrets file; the environment variable wins if set."""
    if os.environ.get(name):
        return os.environ[name]
    path = os.path.expanduser(conf.get("secrets_file") or DEFAULTS["secrets_file"])
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == name:
                    return v.strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def notes_dir(conf):
    n = conf["notes"]
    if n["mode"] == "obsidian":
        return os.path.join(os.path.expanduser(n["vault"]), n.get("subfolder") or "")
    if n["mode"] == "folder":
        return os.path.expanduser(n["dir"])
    return None
