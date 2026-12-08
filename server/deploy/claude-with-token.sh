#!/bin/sh
# Optional: start Claude Code with a long-lived token on a headless server (no browser login there).
# Make the token once on a computer with a browser: `claude setup-token`, then on the VPS:
#   install -m 600 /dev/null ~/.config/agent-pilot/claude-token && nano ~/.config/agent-pilot/claude-token
# and set "claude_bin" in config.json to the full path of this script. The token never enters config.json.
TOKEN_FILE="${AGENT_PILOT_CLAUDE_TOKEN_FILE:-$HOME/.config/agent-pilot/claude-token}"
if [ -r "$TOKEN_FILE" ]; then
  CLAUDE_CODE_OAUTH_TOKEN="$(cat "$TOKEN_FILE")"
  export CLAUDE_CODE_OAUTH_TOKEN
fi
exec claude "$@"
