#!/bin/sh
# macOS: prints a LaunchAgent that starts the server at login. It loads nothing by itself.
#   autostart/make_launchd.sh /path/to/venv/bin/python > ~/Library/LaunchAgents/dev.agentpilot.server.plist
#   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.agentpilot.server.plist
#   launchctl bootout gui/$(id -u)/dev.agentpilot.server          # stop
set -e
PY="${1:?usage: make_launchd.sh /path/to/python}"
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cat <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>dev.agentpilot.server</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-m</string><string>agentpilot</string><string>start</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/agent-pilot.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/agent-pilot.log</string>
</dict></plist>
PLIST
