## What changed

<!-- Short description and why. Link the issue if there is one. -->

## How it was tested

- [ ] `cd server && python3 -m pytest -q`
- [ ] `cd firmware && pio test -e native` / `pio run -e sticks3` (if firmware changed)
- [ ] On a real device (optional, say which mode and agent)

## Checklist

- [ ] No secrets, tokens, Wi-Fi passwords, personal data or local paths in the diff
- [ ] `README.md` and `README.pl.md` both updated (if docs changed)
- [ ] No new network calls or telemetry (or documented in the README privacy section)
- [ ] `CHANGELOG.md` updated under `Unreleased` (if user-visible)
