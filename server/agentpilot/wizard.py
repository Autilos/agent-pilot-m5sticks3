"""Setup wizard (English / Polish). Interactive, or non-interactive from an answers JSON file.

Writes, all OUTSIDE git and readable only by you (chmod 600):
  ~/.config/agent-pilot/config.json    server settings + token
  ~/.config/agent-pilot/secrets.env    API keys you typed (ElevenLabs, Anthropic), if any
  ~/.config/agent-pilot/device.json    Wi-Fi, server address (home) or https URL (VPS), token for the device
  firmware/include/secrets.h           same values for a PlatformIO build (git-ignored), optional
and, only if you say yes, adds the Claude Code hook to ~/.claude/settings.json (backup kept).
"""
import json
import os
import platform
import shutil
import socket
import subprocess

from . import config as cfg
from . import hook

T = {
    "en": {
        "hello": "Agent Pilot setup. Press Enter to accept the [default].",
        "agent": "Which agent should the remote talk to?",
        "agent_opts": {"claude": "Claude Code (claude -p)", "codex": "Codex (codex exec)",
                       "orca": "Orca bot (orca CLI)", "api": "Claude API only (your API key, no tools)"},
        "workdir": "Folder the agent works in",
        "orca_bot": "Name of the Orca bot",
        "anthropic_key": "Anthropic API key (Enter = use ANTHROPIC_API_KEY / `ant auth` login)",
        "missing": "Warning: '{x}' is not on PATH. Install it before starting the server.",
        "alarms": "Alarms and reminders set by voice?",
        "tz": "Time zone",
        "weather": "Weather in the alarm? Type 'lat,lon' (e.g. 51.5,-0.12) or Enter for none",
        "character": "Character on the screen?",
        "character_opts": {"cat": "cat", "dog": "dog", "none": "none (text only)"},
        "carol": "Christmas fun: \"play Jingle Bells\" plays the melody and the character dances?",
        "voice": "Voice for replies?",
        "voice_opts": {"system": "system voice (free, offline; Linux: espeak-ng or Piper)", "elevenlabs": "ElevenLabs (your own key)",
                       "off": "off (text on screen only)"},
        "eleven_key": "ElevenLabs API key",
        "eleven_voice": "ElevenLabs voice id",
        "notes": "Where should dictaphone notes go?",
        "notes_opts": {"folder": "a folder", "obsidian": "an Obsidian vault", "off": "dictaphone off"},
        "notes_dir": "Folder for notes",
        "vault": "Path to your Obsidian vault",
        "subfolder": "Subfolder in the vault",
        "network": "Network mode",
        "network_opts": {"home": "home only (device and computer on the same Wi-Fi)",
                         "vps": "VPS: this server runs on a VPS behind HTTPS, the device works on any Wi-Fi"},
        "vps_url": "HTTPS address of this server as the device will see it (e.g. https://pilot.example.com)",
        "vps_bad": "It must start with https:// (no spaces, ?, #), at most 128 characters.",
        "vps_note": "VPS mode: the server listens on 127.0.0.1 only. Put nginx or Caddy with a Let's Encrypt "
                    "certificate in front of it (README, section VPS mode).",
        "ssid": "Wi-Fi name (2.4 GHz)",
        "wifi_pass": "Wi-Fi password",
        "host": "Address of this computer as seen from the device",
        "hook": "Add a Claude Code hook so the remote beeps when Claude needs you or finishes? "
                "(edits ~/.claude/settings.json, backup kept)",
        "yes": "y", "no": "n", "yn": "[y/n]",
        "done": "Done. Files written:",
        "next": "Next: start the server (python3 -m agentpilot start) and put Wi-Fi + token on the device "
                "(python3 -m agentpilot device, or the browser installer).",
    },
    "pl": {
        "hello": "Instalacja Agent Pilot. Enter = wartość [domyślna].",
        "agent": "Z jakim agentem ma rozmawiać pilot?",
        "agent_opts": {"claude": "Claude Code (claude -p)", "codex": "Codex (codex exec)",
                       "orca": "bot w Orce (orca CLI)", "api": "samo API Claude (Twój klucz, bez narzędzi)"},
        "workdir": "Folder, w którym pracuje agent",
        "orca_bot": "Nazwa bota w Orce",
        "anthropic_key": "Klucz API Anthropic (Enter = ANTHROPIC_API_KEY albo logowanie `ant auth`)",
        "missing": "Uwaga: nie ma '{x}' w PATH. Zainstaluj przed startem serwera.",
        "alarms": "Budzik i przypomnienia ustawiane głosem?",
        "tz": "Strefa czasowa",
        "weather": "Pogoda w budziku? Wpisz 'szer,dł' (np. 52.23,21.01) albo Enter = bez pogody",
        "character": "Postać na ekranie?",
        "character_opts": {"cat": "kot", "dog": "pies", "none": "brak (sam tekst)"},
        "carol": "Świąteczna zabawa: „zagraj kolędę” gra Jingle Bells, a postać tańczy?",
        "voice": "Głos odpowiedzi?",
        "voice_opts": {"system": "głos systemowy (za darmo, offline; Linux: espeak-ng albo Piper)", "elevenlabs": "ElevenLabs (Twój klucz)",
                       "off": "wyłączony (tylko tekst na ekranie)"},
        "eleven_key": "Klucz API ElevenLabs",
        "eleven_voice": "Id głosu ElevenLabs",
        "notes": "Dokąd zapisywać notatki z dyktafonu?",
        "notes_opts": {"folder": "do folderu", "obsidian": "do vaulta Obsidiana", "off": "dyktafon wyłączony"},
        "notes_dir": "Folder na notatki",
        "vault": "Ścieżka do vaulta Obsidiana",
        "subfolder": "Podfolder w vaulcie",
        "network": "Tryb sieci",
        "network_opts": {"home": "tylko dom (pilot i komputer w tej samej sieci Wi-Fi)",
                         "vps": "VPS: serwer na VPS za HTTPS, pilot działa w każdej sieci Wi-Fi"},
        "vps_url": "Adres HTTPS tego serwera widziany z pilota (np. https://pilot.example.com)",
        "vps_bad": "Musi zaczynać się od https:// (bez spacji, ?, #), najwyżej 128 znaków.",
        "vps_note": "Tryb VPS: serwer słucha tylko na 127.0.0.1. Przed nim postaw nginx albo Caddy z certyfikatem "
                    "Let's Encrypt (README, sekcja Tryb VPS).",
        "ssid": "Nazwa sieci Wi-Fi (2,4 GHz)",
        "wifi_pass": "Hasło Wi-Fi",
        "host": "Adres tego komputera widziany z pilota",
        "hook": "Dopisać hook Claude Code, żeby pilot pikał, gdy Claude czeka na zgodę albo skończył? "
                "(zmienia ~/.claude/settings.json, kopia zapasowa zostaje)",
        "yes": "t", "no": "n", "yn": "[t/n]",
        "done": "Gotowe. Zapisane pliki:",
        "next": "Dalej: uruchom serwer (python3 -m agentpilot start) i wgraj Wi-Fi + token do pilota "
                "(python3 -m agentpilot device albo instalator w przeglądarce).",
    },
}


def default_host():
    if platform.system() == "Darwin" and shutil.which("scutil"):
        try:
            name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True,
                                  timeout=3).stdout.strip()
            if name:
                return name + ".local"
        except (OSError, subprocess.SubprocessError):
            pass
    name = socket.gethostname().split(".")[0]
    return name + ".local" if name else "192.168.1.10"


def default_system_voice(language, run=subprocess.run):
    """macOS: a voice that speaks the chosen language (the system default may be another language)."""
    if platform.system() != "Darwin" or not shutil.which("say"):
        return ""
    want = {"en": ("Samantha", "Daniel", "Alex"), "pl": ("Zosia", "Krzysztof")}.get(language, ())
    try:
        listing = run(["say", "-v", "?"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    names = {line.split()[0] for line in listing.splitlines() if line.strip()}
    return next((v for v in want if v in names), "")


class Interactive:
    def __init__(self, ask=input, say=print, secret=None):
        self.ask_fn, self.say = ask, say
        self.secret_fn = secret or ask

    def text(self, q, default="", secret=False):
        prompt = f"{q} [{'***' if secret and default else default}]: " if default else f"{q}: "
        v = (self.secret_fn if secret else self.ask_fn)(prompt).strip()
        return v or default

    def choice(self, q, opts, default):
        self.say(q)
        keys = list(opts)
        for i, k in enumerate(keys, 1):
            self.say(f"  {i}) {opts[k]}")
        while True:
            v = self.ask_fn(f"> [{keys.index(default) + 1}]: ").strip()
            if not v:
                return default
            if v.isdigit() and 1 <= int(v) <= len(keys):
                return keys[int(v) - 1]
            if v in keys:
                return v

    def yes(self, q, t, default=True):
        d = t["yes"] if default else t["no"]
        while True:
            v = self.ask_fn(f"{q} {t['yn']} [{d}]: ").strip().lower() or d
            if v[:1] in ("y", "t"):
                return True
            if v[:1] == "n":
                return False


def ask_all(io, language=None):
    """Interactive questions -> answers dict (same keys as the non-interactive answers file)."""
    if language not in ("en", "pl"):
        language = io.choice("Language / Język:", {"en": "English", "pl": "Polski"}, "en")
    t = T[language]
    io.say(t["hello"])
    a = {"language": language}
    a["agent"] = io.choice(t["agent"], t["agent_opts"], "claude")
    if a["agent"] in ("claude", "codex"):
        a["workdir"] = io.text(t["workdir"], "~")
        exe = "claude" if a["agent"] == "claude" else "codex"
        if not shutil.which(exe):
            io.say(t["missing"].format(x=exe))
    elif a["agent"] == "orca":
        a["orca_bot"] = io.text(t["orca_bot"])
    else:
        a["anthropic_key"] = io.text(t["anthropic_key"], secret=True)
    a["alarms"] = io.yes(t["alarms"], t, True)
    if a["alarms"]:
        from .alarms import local_zone_name
        a["timezone"] = io.text(t["tz"], local_zone_name())
        a["weather"] = io.text(t["weather"], "")
    a["character"] = io.choice(t["character"], t["character_opts"], "cat")
    a["carol"] = io.yes(t["carol"], t, False)
    a["voice"] = io.choice(t["voice"], t["voice_opts"], "system")
    if a["voice"] != "off":
        a["system_voice"] = default_system_voice(language)
    if a["voice"] == "elevenlabs":
        a["eleven_key"] = io.text(t["eleven_key"], secret=True)
        a["eleven_voice"] = io.text(t["eleven_voice"], cfg.DEFAULTS["voice"]["eleven_voice"])
    a["notes"] = io.choice(t["notes"], t["notes_opts"], "folder")
    if a["notes"] == "folder":
        a["notes_dir"] = io.text(t["notes_dir"], cfg.DEFAULTS["notes"]["dir"])
    elif a["notes"] == "obsidian":
        a["vault"] = io.text(t["vault"])
        a["subfolder"] = io.text(t["subfolder"], "Inbox")
    a["network"] = io.choice(t["network"], t["network_opts"], "home")
    if a["network"] == "vps":
        while True:
            a["vps_url"] = io.text(t["vps_url"]).rstrip("/")
            if cfg.valid_vps_url(a["vps_url"]):
                break
            io.say(t["vps_bad"])
        io.say(t["vps_note"])
    a["wifi_ssid"] = io.text(t["ssid"])
    a["wifi_pass"] = io.text(t["wifi_pass"], secret=True)
    if a["network"] == "home":
        a["host"] = io.text(t["host"], default_host())
    a["hook"] = io.yes(t["hook"], t, False) if shutil.which("claude") else False
    return a


def _latlon(s):
    try:
        lat, lon = (float(x) for x in str(s or "").replace(";", ",").split(","))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    except ValueError:
        pass
    return None, None


def build(answers, token=None):
    """answers -> (config dict, secrets dict, device dict). Pure function (tested)."""
    a = answers
    conf = cfg.deep_merge(cfg.DEFAULTS, {})
    conf["token"] = token or cfg.new_token()
    conf["language"] = a.get("language", "en") if a.get("language") in ("en", "pl") else "en"
    conf["port"] = int(a.get("port", 8788))
    ag = conf["agent"]
    ag["type"] = a.get("agent", "claude")
    ag["workdir"] = a.get("workdir") or "~"
    ag["orca_bot"] = a.get("orca_bot") or ""
    conf["features"]["alarms"] = bool(a.get("alarms", True))
    conf["features"]["character"] = a.get("character", "cat")
    conf["features"]["carol"] = bool(a.get("carol", False))
    conf["alarms"]["timezone"] = a.get("timezone") or ""
    conf["alarms"]["lat"], conf["alarms"]["lon"] = _latlon(a.get("weather"))
    conf["voice"]["engine"] = a.get("voice", "system")
    conf["voice"]["system_voice"] = a.get("system_voice") or ""
    conf["voice"]["piper_model"] = a.get("piper_model") or ""
    if a.get("claude_bin"):
        ag["claude_bin"] = a["claude_bin"]
    if a.get("eleven_voice"):
        conf["voice"]["eleven_voice"] = a["eleven_voice"]
    conf["notes"]["mode"] = a.get("notes", "folder")
    if a.get("notes_dir"):
        conf["notes"]["dir"] = a["notes_dir"]
    conf["notes"]["vault"] = a.get("vault") or ""
    conf["notes"]["subfolder"] = a.get("subfolder") or "Inbox"
    vps = a.get("network") == "vps"
    conf["network"]["mode"] = "vps" if vps else "home"
    conf["network"]["vps_url"] = str(a.get("vps_url") or "").rstrip("/") if vps else ""
    if vps:
        conf["host"] = "127.0.0.1"  # only the reverse proxy on the same machine talks to the server
    cfg.validate(conf)
    secrets_ = {}
    if a.get("eleven_key"):
        secrets_["ELEVENLABS_API_KEY"] = a["eleven_key"]
    if a.get("anthropic_key"):
        secrets_["ANTHROPIC_API_KEY"] = a["anthropic_key"]
    device = {"ssid": a.get("wifi_ssid") or "", "pass": a.get("wifi_pass") or ""}
    if vps:
        device["url"] = conf["network"]["vps_url"]
    else:
        device.update({"host": a.get("host") or default_host(), "port": conf["port"]})
    device["token"] = conf["token"]
    return conf, secrets_, device


def _c_string(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def secrets_h(device):
    return ("// Generated by `python3 -m agentpilot setup`. Git-ignored - never commit or share a .bin built with it.\n"
            "#pragma once\n"
            f"#define PILOT_WIFI_SSID {_c_string(device['ssid'])}\n"
            f"#define PILOT_WIFI_PASS {_c_string(device['pass'])}\n"
            f"#define PILOT_HOST {_c_string(device.get('host', ''))}\n"
            f"#define PILOT_PORT {int(device.get('port', 8788))}\n"
            f"#define PILOT_URL {_c_string(device.get('url', ''))}\n"
            f"#define PILOT_TOKEN {_c_string(device['token'])}\n")


def write_all(answers, config_dir=None, firmware_dir=None, claude_settings=None, token=None):
    """Writes every file; returns the list of written paths."""
    config_dir = config_dir or cfg.CONFIG_DIR
    conf, secrets_, device = build(answers, token)
    if conf["voice"]["engine"] != "off" and not conf["voice"]["system_voice"]:
        # setup --answers without "system_voice": still pick a voice that speaks the chosen language
        # (macOS `say` otherwise reads Polish with the system's default, often English, voice).
        conf["voice"]["system_voice"] = default_system_voice(conf["language"])
    conf["secrets_file"] = os.path.join(config_dir, "secrets.env")
    conf["alarms"]["file"] = os.path.join(config_dir, "alarms.json")
    written = [cfg.save(conf, os.path.join(config_dir, "config.json"))]
    if secrets_:
        written.append(cfg.write_private(conf["secrets_file"],
                                         "".join(f"{k}={v}\n" for k, v in secrets_.items())))
    written.append(cfg.write_private(os.path.join(config_dir, "device.json"), json.dumps(device, indent=2) + "\n"))
    if firmware_dir and os.path.isdir(os.path.join(firmware_dir, "include")):
        written.append(cfg.write_private(os.path.join(firmware_dir, "include", "secrets.h"), secrets_h(device)))
    if answers.get("hook"):
        settings = claude_settings or os.path.expanduser("~/.claude/settings.json")
        hook.install(settings, hook.hook_command())
        written.append(settings)
    return written
