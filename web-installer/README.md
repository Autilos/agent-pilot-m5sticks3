# Browser installer (ESP Web Tools)

The page flashes the firmware from Chrome/Edge (Web Serial) and then writes Wi-Fi + server + token to
the device over the same USB cable. Only whoever builds the binary needs PlatformIO.

Published page: https://autilos.github.io/agent-pilot-m5sticks3/ (branch `gh-pages`: `index.html`,
`manifest.json`, `firmware.factory.bin`, `.nojekyll`). The same binary is attached to each GitHub Release.

## Build the binary (maintainer, once per release)

```sh
cd firmware
test ! -e include/secrets.h || echo "REMOVE include/secrets.h first"   # generic image, no personal data
pio run -e sticks3
cp .pio/build/sticks3/firmware.factory.bin ../web-installer/
strings -n 6 ../web-installer/firmware.factory.bin | grep -E "/Users/|/home/"   # expect no output (no home-folder paths)
```

With `include/secrets.h` present, your Wi-Fi password and token end up inside the `.bin`. Never publish
such a build.

## Serve the page

Web Serial needs `https://` or `http://localhost`:

```sh
cd web-installer && python3 -m http.server 8000     # open http://localhost:8000 in Chrome / Edge
```

or publish the folder on GitHub Pages (https). The manifest points to `firmware.factory.bin`
(bootloader + partitions + app, offset 0x0).

## Why the serial line and not a Wi-Fi access point for setup

Both are possible on ESP32; the serial line is simpler here. The wizard already runs on the same computer
and writes one line (`CFG {...}`) over the cable, the token never travels over a temporary open Wi-Fi
network, and the device needs no captive-portal code. Without a browser:
`python3 -m agentpilot device` (needs `pip install pyserial`).
