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
- network: home only (the VPS mode is listed as "coming soon");
- Wi-Fi name and password, and the address of this computer;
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
- In home mode the device talks plain HTTP inside your Wi-Fi. Use a network you trust.
- Keys are never in `config.json`; they live in `secrets.env` (chmod 600) or your environment.
- New token: run the wizard again, then `python -m agentpilot device`.
- A firmware `.bin` built with `secrets.h` contains your Wi-Fi password and token: never share it.

**Checking the device without pressing buttons** (USB serial, 115200 baud, e.g. `pio device monitor`):
`STATE` (Wi-Fi, server error, waiting reply, hook event, alarms), `POLL` (ask the server now), `PLAY` (play the
waiting reply), `SONG` (Jingle Bells), `BEEP`, `INFO`, `CFG?`. The log shows `[reply]`, `[event]`, `[alarm]`,
`[audio]` and `[song]` lines; it never prints the token or the Wi-Fi password.

## 7. Limits (version 0.1)

- Home network only: the device and the computer must be on the same 2.4 GHz Wi-Fi (ESP32 cannot join
  Tailscale or 5 GHz networks).
- No deep sleep yet: with Wi-Fi on, the 250 mAh battery lasts a few hours; best on a USB charger or dock.
- One agent at a time; commands are processed in order.
- Built-in fonts have no diacritics: the screen shows ASCII ("zolw" for "żółw"); speech keeps them.
- Voice alarm commands are understood in English and Polish.
- Tested: server unit tests, the firmware builds, and a run with the real `claude -p` on macOS. The new
  firmware has not yet been run on a device; Linux and the Codex/Orca/API adapters were tested with fakes only.

## 8. Planned: VPS mode

Away from home the remote could use a phone hotspot and reach a small VPS that runs this server **and**
Claude Code, so no computer at home has to be on. The config already has `network.mode` and
`network.vps_url` reserved; the wizard shows the option as "coming soon". Planned: HTTPS with certificate
checking on the device, the server and the agent on the VPS, and automatic switching between home and VPS.

## 9. Development

```sh
cd server && python3 -m pytest -q          # server, adapters, wizard, hook
cd firmware && pio run                     # build only (no upload)
cd firmware && pio test -e native          # firmware logic and character drawing on the computer
firmware/tools/characters_png.sh           # render the cat and the dog to docs/characters/
```

## License

MIT, see [LICENSE](LICENSE). The browser installer loads ESP Web Tools (Apache-2.0) from unpkg.
