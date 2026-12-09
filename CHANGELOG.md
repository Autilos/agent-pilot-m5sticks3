# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- GitHub Actions workflow (`.github/workflows/tests.yml`): server tests on Python 3.10 and 3.13,
  firmware native logic tests and a firmware build for the M5StickS3; status badge in both READMEs.
- `CHANGELOG.md` (this file).
- `AGENTS.md` with rules for AI coding agents working in this repository, and `CLAUDE.md` pointing to it.
- `CONTRIBUTING.md`, issue templates (bug report, feature request) and a pull request template.
  Security reports are directed to `SECURITY.md`.

## [0.1.0] - 2026-12-08

First public release.

### Added
- Firmware for the M5StickS3: hold B to give a voice command, hold A to record a note; the reply is spoken
  through the speaker and shown on the screen. Cat and dog characters (idle, listening, thinking, talking).
- Python server (`server/`): local speech-to-text with faster-whisper, reply audio from the system voice or
  ElevenLabs, adapters for Claude Code (`claude -p`), Codex (`codex exec`), Orca bots and the Claude API.
- Beeps on Claude Code hook events (needs approval / finished), installed with `agentpilot hook-install`.
- Voice notes saved to a folder or an Obsidian vault.
- Alarm clock and reminders set by voice in English and Polish, with optional weather from Open-Meteo.
- Setup wizard (`agentpilot setup`), device configuration over USB (`agentpilot device`) and autostart
  files for launchd and systemd.
- VPS mode: the server and Claude Code run on a Linux VPS behind HTTPS (Caddy or nginx examples), and the
  device connects over HTTPS with certificate checking.
- Browser installer on GitHub Pages (ESP Web Tools) with a generic factory image that contains no Wi-Fi
  name, password or token.
- README in English and Polish with privacy and security sections, troubleshooting and a photo of the device.
- Security policy (`SECURITY.md`) with private vulnerability reporting.

[Unreleased]: https://github.com/Autilos/agent-pilot-m5sticks3/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Autilos/agent-pilot-m5sticks3/releases/tag/v0.1.0
