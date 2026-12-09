# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex and others) working in this repository.

## What this is

Agent Pilot is a pocket voice remote for AI coding agents on an M5StickS3. The device records speech and
sends it to a Python server on the user's computer (or VPS), which transcribes it locally and passes the
command to Claude Code, Codex, an Orca bot or the Claude API. See `README.md` for the full picture.

## Layout

| Path | What |
|---|---|
| `server/agentpilot/` | Python server (standard library only; optional extras in `server/requirements-*.txt`) |
| `server/tests/` | pytest tests for the server, adapters, wizard and hooks |
| `server/autostart/`, `server/deploy/` | launchd/systemd units, Caddy/nginx examples for VPS mode |
| `firmware/` | PlatformIO project for the M5StickS3 (`src/`, `include/`, `test/`, `tools/`) |
| `firmware/src/logic.h` | hardware-free logic, covered by `firmware/test/test_logic/` |
| `web-installer/` | browser installer published with GitHub Pages (ESP Web Tools) |
| `docs/` | images used by the READMEs |

## Running tests

```sh
cd server && python3 -m pytest -q        # needs only pytest; numpy enables two extra WAV tests
cd firmware && pio test -e native        # firmware logic on the computer, no device needed
cd firmware && pio run -e sticks3        # firmware build check
```

CI (`.github/workflows/tests.yml`) runs the same commands. Keep it green. Do not make the server tests need
faster-whisper, a microphone, the network, a real agent CLI or a device: use fakes and `tmp_path`.

## Building and flashing the firmware

- Build: `cd firmware && pio run -e sticks3`.
- Flash a connected StickS3: `cd firmware && pio run -t upload`; serial monitor: `pio device monitor`
  (115200 baud; `STATE`, `INFO`, `CFG?` print the device state).
- Only flash when the user asks you to. Never publish a `.bin` built with `include/secrets.h`.
- Web installer image: see `web-installer/README.md` (generic image, checked for home-folder paths).

## Rules

- **Never commit secrets.** `firmware/include/secrets.h`, `config.json`, `device.json`, `.env*` and `*.env`
  are git-ignored. Use `firmware/include/secrets.example.h` as the template and only change placeholders
  there. No tokens, API keys, Wi-Fi names or passwords, real IP addresses (other than documentation
  examples), e-mail addresses or local home-folder paths in code, docs, tests or commit messages.
- **Keep `README.md` and `README.pl.md` in sync.** Any change to one goes into the other in the same pull
  request (English and Polish). Other repository files are in English.
- **Privacy is a feature.** Sections 5 and 6 of the README list everything that leaves the user's computer.
  Do not add telemetry, analytics, crash reporting, update checks or any new network call. If a change has to
  send data somewhere new, it must be opt-in and documented in both READMEs' privacy sections in the same
  pull request. Logs carry timings and sizes only: never recordings, transcripts, reply text, tokens or keys.
- **Security.** Keep the server's network checks (localhost/private ranges, constant-time token compare,
  `/event` only from this computer) and the firmware's certificate checking in VPS mode. Report suspected
  vulnerabilities privately as described in `SECURITY.md`, not in public issues.
- **Changelog.** Add a line under `## [Unreleased]` in `CHANGELOG.md` for user-visible changes.
- Work on a branch and open a pull request; do not push to `main` or rewrite published history.
