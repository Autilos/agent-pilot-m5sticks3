// OPTIONAL. Only for building with PlatformIO yourself. The setup wizard writes include/secrets.h for you
// (git-ignored). Without this file the firmware takes Wi-Fi/server/token from its own memory (NVS),
// written over USB by `python3 -m agentpilot device` or by the browser installer.
// Never share a .bin built with secrets.h: it contains your Wi-Fi password and token.
#pragma once
#define PILOT_WIFI_SSID "YourWifi"      // 2.4 GHz network (ESP32 does not see 5 GHz)
#define PILOT_WIFI_PASS "wifi-password"
#define PILOT_HOST "my-computer.local"  // or an IP address, e.g. "192.168.1.20"
#define PILOT_PORT 8788
#define PILOT_URL ""             // VPS mode: "https://pilot.example.com" (then PILOT_HOST is not used)
#define PILOT_TOKEN "paste-token-from-python3-m-agentpilot-token"
