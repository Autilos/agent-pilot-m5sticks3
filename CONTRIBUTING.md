# Contributing

Thanks for helping with Agent Pilot. Bug reports, ideas and pull requests are welcome.

## Before you start

- For a bigger change, open an issue first so we can agree on the approach.
- Security problems: do not open a public issue, follow [SECURITY.md](SECURITY.md).
- Never include tokens, API keys, Wi-Fi passwords or your `secrets.h` / `config.json` in issues, logs or commits.

## Running the tests

```sh
cd server && python3 -m pip install pytest && python3 -m pytest -q
cd firmware && pio test -e native     # needs PlatformIO
cd firmware && pio run -e sticks3     # firmware build check
```

The same checks run in GitHub Actions on every pull request.

## Pull requests

- One topic per pull request, with a short description of what changed and how you tested it
  (unit tests, and a real device if you have one).
- Add tests for server or firmware logic changes.
- If you change `README.md`, change `README.pl.md` too (and the other way round). A rough translation is fine.
- Do not add telemetry or new network calls; see the privacy section of the README.
- Add a line to `CHANGELOG.md` under `Unreleased` for user-visible changes.
- A DCO sign-off (`Signed-off-by`) is not required.

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
