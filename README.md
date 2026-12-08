# Agent Pilot

A pocket voice remote for AI coding agents. Hold a button on an **M5StickS3**, say what you want, and
**Claude Code** (or **Codex**, an **Orca** bot, or plain **Claude API**) gets the command. The answer comes
back as speech from the tiny speaker plus text on the screen. The remote also **beeps when Claude Code
needs your approval or has finished**, keeps voice **notes** in a folder or Obsidian vault, and works as
an **alarm clock with reminders** you set by voice.

[Polska wersja: README.pl.md](README.pl.md)

![Cat and dog characters: idle, listening, thinking, talking](docs/characters.png)

```
M5StickS3  --home Wi-Fi-->  your computer: server/ (Python)  -->  claude -p / codex exec / orca / API
 hold B: talk                faster-whisper (local speech-to-text)
 hold A: note                system voice or ElevenLabs (reply audio)
 beeps on hook events  <--   Claude Code hooks (Notification / Stop) on the same computer
```

## 1. What to buy

- **M5StickS3** (ESP32-S3, 1.14" screen, microphone, speaker, battery): https://docs.m5stack.com/en/core/sticks3
- A **USB-C cable that carries data** (a charge-only cable will not show the device to the computer).
- A computer that stays on while you use the remote (macOS or Linux), on the same **2.4 GHz** Wi-Fi.

## 2. Install, step by step

You need Python 3.10+ and, for the agent you pick, a working `claude` (Claude Code) or `codex` CLI that you
are already logged in to.

**Step 1. Get the code**

```sh
git clone <this repository> agent-pilot && cd agent-pilot/server
```

**Step 2. Speech-to-text in its own virtual environment** (~1 GB with the `small` model; downloaded once,
then it works offline). Use a separate venv: in some system Pythons faster-whisper crashes with
`OMP: Error #15` (two OpenMP runtimes).

```sh
python3 -m venv ~/.venvs/agent-pilot
~/.venvs/agent-pilot/bin/pip install -r requirements-voice.txt
~/.venvs/agent-pilot/bin/pip install pyserial          # optional: USB setup from the terminal
```

**Step 3. Run the setup wizard** (English or Polish). It asks:

- which agent: Claude Code, Codex, Orca bot, or Claude API only;
- alarms and reminders: yes/no (and optional weather for the alarm);
- character on the screen: cat / dog / none;
- Christmas fun: "play Jingle Bells" plays the melody while the character dances (yes/no);
- voice: system voice / ElevenLabs with your own key / off;
- where notes go: a folder / an Obsidian vault / off;
- network: home (device and computer on the same Wi-Fi) or VPS (section 8);
- Wi-Fi name and password, and the address of this computer (home mode) or the HTTPS address (VPS mode);
- whether to add the Claude Code hook (only with your yes).

```sh
~/.venvs/agent-pilot/bin/python -m agentpilot setup            # or: setup --lang pl
```

It creates a random token and writes, outside git and readable only by you (chmod 600):
`~/.config/agent-pilot/config.json`, `~/.config/agent-pilot/secrets.env` (only if you typed an API key),
`~/.config/agent-pilot/device.json` and `firmware/include/secrets.h` (git-ignored, for PlatformIO builds).
Non-interactive: `setup --answers answers.json` with the same keys (see `server/tests/test_wizard.py`).

**Step 4. Put the firmware on the device**

- *No tools needed:* open the browser installer (`web-installer/`, served over https or localhost, see
  `web-installer/README.md`) in Chrome or Edge, connect the StickS3 and click **Install**.
- *With PlatformIO:* `cd firmware && pio run -t upload`.

**Step 5. Give the device your Wi-Fi and token** (they are stored in the device's own memory)

```sh
~/.venvs/agent-pilot/bin/python -m agentpilot device         # over USB, needs pyserial
~/.venvs/agent-pilot/bin/python -m agentpilot device --print  # or paste this line into the browser installer
```

If you built with PlatformIO after running the wizard, `secrets.h` already contains these values.

**Step 6. Start the server**

```sh
~/.venvs/agent-pilot/bin/python -m agentpilot start
```

macOS asks whether Python may accept incoming connections: click **Allow**. Check from the computer:
`curl http://localhost:8788/health` should print `{"ok":true}`. Test the agent without the device:
`python -m agentpilot ask "what is in this folder?"`. To start at login: `server/autostart/`
(LaunchAgent generator for macOS, systemd user unit for Linux).

**Step 7 (optional). Beep when Claude Code needs you**

If you said yes in the wizard, this is done. Otherwise: `python -m agentpilot hook-install`
(adds `Notification` and `Stop` hooks to `~/.claude/settings.json`, keeps your other settings and writes
`settings.json.agent-pilot.bak` first). Remove with `python -m agentpilot hook-remove`.
The remote shows "Claude needs you" (2 beeps) or "Claude finished" (1 beep) with the project folder name.

## 3. Using it

| Button | Short press | Hold |
|---|---|---|
| **B** (side) | refresh; on an alarm page: delete (press again to confirm) | **talk to the agent**, release = send (max 12 s) |
| **A** (front) | play the waiting reply / dismiss a hook event / next page (main, then alarms) | **voice note** (max 2 min), never sent to the agent |
| while an alarm rings | A = stop, B = snooze (9 min alarm, 10 min reminder) | |

- After a command the character "thinks"; when the reply is ready the remote plays three rising tones and
  reads the first 1-2 sentences (if you sent the command in the last 5 minutes it plays at once).
- Alarms by voice (in the language you chose): "wake me up at 7", "alarm every day at 6:30",
  "alarm on weekdays at 6", "remind me in 10 minutes to call mum", "remind me tomorrow at 3 pm about the
  invoice", "what alarms do I have", "delete all reminders". These never go to the agent.
- If you enabled it: "play Jingle Bells" / "play a Christmas carol" (Polish: "zagraj kolędę") plays
  Jingle Bells (public domain) from the speaker while the cat or dog bobs to the beat and sings. Recognised on
  the server, never sent to the agent. A or B stops it.
- The screen dims after 15 s and turns off after 45 s; any button wakes it.
- Changing character, voice, notes or alarms: edit `~/.config/agent-pilot/config.json` (or run the wizard
  again) and restart the server. No re-flash needed: the device reads features from the server.

## 4. Agents

| Agent | What the server runs | Notes |
|---|---|---|
| Claude Code | `claude -p --output-format json` in `agent.workdir`, prompt on stdin | Keeps one conversation (`--resume`). Headless mode cannot ask you for permission, so tools that need approval are refused. Allow specific tools with `agent.claude_args`, e.g. `["--allowedTools", "Read,Grep"]`. `--dangerously-skip-permissions` is refused. |
| Codex | `codex exec --sandbox read-only -C <workdir> -o <file> -` | `agent.codex_sandbox` may be `read-only` (default) or `workspace-write`; full access is refused. |
| Orca | `orca orchestration send --to bot:<name>`, reply read from the bot's chat | Set `agent.orca_bot`. |
| Claude API | Messages API, model `claude-opus-5-5`, no tools | `pip install anthropic`; key from `secrets.env`, `ANTHROPIC_API_KEY` or `ant auth login`. Refusal fallback is on. |

Every command carries a note for the agent: it is a voice message, the transcript may contain errors, and the
agent must **not send emails, pay, publish, deploy, merge or change ads** based on it.

## 5. Privacy: what leaves your computer

| Data | Where it goes |
|---|---|
| Your voice recording | Wi-Fi from the device to **your computer only**. Transcribed locally (faster-whisper). Not stored (notes: only the transcript, and the WAV only if transcription failed). |
| The transcript of a command | To the agent you chose. Claude Code / Codex / the API send it to Anthropic or OpenAI as part of their normal operation, under your own account. |
| The reply text | Spoken with the system voice locally, or sent to **ElevenLabs** if you chose it (your key). |
| Alarm weather | Only if you gave a location: a request to Open-Meteo with those coordinates. |
| Hook events | From Claude Code on your computer to `127.0.0.1` only. Message text shown on the device can be turned off (`hook.show_text: false`). |
| Logs | Timings and sizes only; no recording, transcript, reply text, token or key. |

Nothing is sent to the authors of this project. There is no telemetry.

## 6. Security

- The server accepts only localhost, private LAN ranges (and Tailscale 100.64/10) and requires the token
  (`X-Pilot-Token`, compared in constant time). `/event` (hooks) is accepted only from this computer.
- In home mode the device talks plain HTTP inside your Wi-Fi. Use a network you trust. In VPS mode it uses
  HTTPS with certificate checking (section 8).
- Keys are never in `config.json`; they live in `secrets.env` (chmod 600) or your environment.
- New token: run the wizard again, then `python -m agentpilot device`.
- A firmware `.bin` built with `secrets.h` contains your Wi-Fi password and token: never share it.

**Checking the device without pressing buttons** (USB serial, 115200 baud, e.g. `pio device monitor`):
`STATE` (Wi-Fi, server error, waiting reply, hook event, alarms), `POLL` (ask the server now), `PLAY` (play the
waiting reply), `SONG` (Jingle Bells), `BEEP`, `INFO`, `CFG?`. The log shows `[reply]`, `[event]`, `[alarm]`,
`[audio]` and `[song]` lines; it never prints the token or the Wi-Fi password.

## 7. Limits (version 0.1)

- Home mode: the device and the computer must be on the same 2.4 GHz Wi-Fi (ESP32 cannot join
  Tailscale or 5 GHz networks).
- No deep sleep yet: with Wi-Fi on, the 250 mAh battery lasts a few hours; best on a USB charger or dock.
- One agent at a time; commands are processed in order.
- Built-in fonts have no diacritics: the screen shows ASCII ("zolw" for "żółw"); speech keeps them.
- Voice alarm commands are understood in English and Polish.
- Tested: server unit tests, the firmware builds, and a run with the real `claude -p` on macOS. The new
  firmware has not yet been run on a device; the server on Linux (Ubuntu 24.04) was tested in VPS mode with the real
  `claude -p` (section 8); the Codex/Orca/API adapters were tested with fakes only.

## 8. VPS mode (no computer at home)

The server **and** the agent run on a small Linux VPS. The remote then works on any 2.4 GHz Wi-Fi, including
a phone hotspot, and no computer at home has to be on. The device talks to the VPS over **HTTPS** and checks
the certificate against the Let's Encrypt roots (ISRG Root X1/X2) built into the firmware; a certificate from
another CA is refused.

```
M5StickS3 --any Wi-Fi--> internet --HTTPS--> VPS: nginx or Caddy (Let's Encrypt) --> 127.0.0.1:8788 server/
                                                   faster-whisper, Piper/espeak-ng/ElevenLabs, claude -p
```

You need: a Linux VPS (tested on Ubuntu 24.04, 4 vCPU) with about **1 GB of free RAM**, Python 3.10+, ports
80 and 443 open, and a name for it. No domain? `sslip.io` gives one for free: for the IP `1.2.3.4` use
`pilot-1-2-3-4.sslip.io`.

**Step 1. Code and speech-to-text** (as an ordinary user, not root)

```sh
git clone <this repository> ~/agent-pilot
python3 -m venv ~/agent-pilot/venv
~/agent-pilot/venv/bin/pip install -r ~/agent-pilot/server/requirements-voice.txt
```

**Step 2. A voice on Linux** (there is no `say`). Pick one:

- *Piper* (natural, offline, ~60 MB per voice): `~/agent-pilot/venv/bin/pip install piper-tts`, then download
  a voice (`.onnx` **and** `.onnx.json`) from https://huggingface.co/rhasspy/piper-voices, e.g.
  `en/en_US/lessac/medium/` or `pl/pl_PL/gosia/medium/`, and set `voice.piper_model` to the `.onnx` path.
- *espeak-ng* (robotic, tiny): `sudo apt install espeak-ng`. Used when `voice.piper_model` is empty.
- *ElevenLabs*: choose it in the wizard. If there is no system voice at all and ElevenLabs fails, the reply is
  shown as text only.

**Step 3. The agent on the VPS.** Install Claude Code for this user and log in once (`claude`). On a server
without a browser you can instead make a long-lived token on your computer (`claude setup-token`), save it
on the VPS in `~/.config/agent-pilot/claude-token` (chmod 600) and set `agent.claude_bin` to
`server/deploy/claude-with-token.sh`. Check: `echo "say ok" | claude -p`. To let it answer questions like
"what's the weather tomorrow", allow read-only web tools: `"claude_args": ["--allowedTools", "WebSearch,WebFetch"]`.

**Step 4. Wizard:** `~/agent-pilot/venv/bin/python -m agentpilot setup`, choose **VPS** and type the HTTPS
address (e.g. `https://pilot-1-2-3-4.sslip.io`). The server then listens on `127.0.0.1` only; there is no
question about the computer's LAN address.

**Step 5. Start at boot:** `server/autostart/agent-pilot-vps.service` (systemd system service with `User=`,
`MemoryMax=2G`; the comments in the file show the commands). Check: `curl http://127.0.0.1:8788/health`.

**Step 6. HTTPS in front of it.** Pick one:

- *nginx + certbot:* `server/deploy/nginx-agent-pilot.conf` (copy to `sites-available`, enable,
  `nginx -t`, reload), then `sudo certbot --nginx -d pilot-1-2-3-4.sslip.io`. certbot adds the certificate to
  this file only and renews it by itself. Keep `proxy_read_timeout 120s` and `client_max_body_size 8m`.
- *Caddy:* `server/deploy/Caddyfile`. Caddy gets and renews the certificate on its own.

Check from your computer: `curl https://pilot-1-2-3-4.sslip.io/health` prints `{"ok":true}`, and `/status`
without the token answers 401.

**Step 7. Put the address on the device.** On the VPS: `python -m agentpilot device --print` prints the line
(`CFG {"ssid":..,"pass":..,"url":"https://..","token":..}`); paste it into the browser installer, or send it
over USB from your computer. Use the Wi-Fi the remote will live on (home or phone hotspot).

**Measured** (08.12.2026, the request sent from a computer exactly like the device sends it, over HTTPS to a
4 vCPU / 8 GB VPS, faster-whisper `small` int8, Piper):

| Step | Time |
|---|---|
| upload + transcription of a 1.5-3 s command | 1.7-2.9 s |
| alarm, reminder, list of alarms (no agent) | 2.7-3.1 s until the spoken confirmation is downloaded |
| voice note saved | 2.1 s |
| Claude Code, short question ("what is six times seven") | 5.8 s after the upload, 8.2 s in total |
| Claude Code with web search ("weather in Krakow tomorrow") | 42 s after the upload, 45 s in total |
| server memory | ~500-670 MB after the model is loaded, peak ~930 MB |

The device itself adds a TLS handshake (~1-4 s on the ESP32) to every request.

**Security in VPS mode.** The server listens on `127.0.0.1` only, so the proxy is the only way in; every
request needs the token. Hook events (`/event`) are refused when they come through the proxy
(`X-Forwarded-For` / `X-Real-IP`). Public names like `*.sslip.io` are scanned by bots within minutes; they get
404/401, but keep the token secret and long (the wizard makes 43 characters).

**Limits.** With `url` set the device always uses the VPS (no automatic home/VPS switching yet). VPS mode was
tested end to end from a computer; the firmware's HTTPS path builds and passes the logic tests but has not yet
been run on a device.

## 9. Development

```sh
cd server && python3 -m pytest -q          # server, adapters, wizard, hook
cd firmware && pio run                     # build only (no upload)
cd firmware && pio test -e native          # firmware logic and character drawing on the computer
firmware/tools/characters_png.sh           # render the cat and the dog to docs/characters/
```

## License

MIT, see [LICENSE](LICENSE). The browser installer loads ESP Web Tools (Apache-2.0) from unpkg.
