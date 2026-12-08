// Pure logic without Arduino - tested on a computer: pio test -e native
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include <string>
#include <vector>

namespace logic {

// WAV header (PCM 16-bit mono), 44 bytes.
inline void wavHeader(uint8_t* h, uint32_t samples, uint32_t rate = 16000) {
  const uint32_t data = samples * 2, bps = rate * 2, size = 36 + data;
  auto u32 = [&](int o, uint32_t v) { h[o] = v; h[o + 1] = v >> 8; h[o + 2] = v >> 16; h[o + 3] = v >> 24; };
  auto u16 = [&](int o, uint16_t v) { h[o] = v; h[o + 1] = v >> 8; };
  memcpy(h, "RIFF", 4); u32(4, size); memcpy(h + 8, "WAVEfmt ", 8);
  u32(16, 16); u16(20, 1); u16(22, 1); u32(24, rate); u32(28, bps); u16(32, 2); u16(34, 16);
  memcpy(h + 36, "data", 4); u32(40, data);
}

// PCM 16-bit mono WAV: finds the "data" chunk (skips others). False when not such a WAV or truncated.
inline bool parseWav(const uint8_t* w, size_t n, uint32_t& rate, size_t& offset, size_t& bytes) {
  auto u16 = [&](size_t o) { return (uint32_t)w[o] | (uint32_t)w[o + 1] << 8; };
  auto u32 = [&](size_t o) { return u16(o) | u16(o + 2) << 16; };
  if (n < 44 || memcmp(w, "RIFF", 4) != 0 || memcmp(w + 8, "WAVE", 4) != 0) return false;
  bool fmt = false;
  size_t o = 12;
  while (o + 8 <= n) {
    uint32_t len = u32(o + 4);
    if (memcmp(w + o, "fmt ", 4) == 0) {
      if (len < 16 || o + 8 + 16 > n) return false;
      if (u16(o + 8) != 1 || u16(o + 10) != 1 || u16(o + 22) != 16) return false;
      rate = u32(o + 12);
      fmt = true;
    } else if (memcmp(w + o, "data", 4) == 0) {
      if (!fmt || o + 8 + len > n || len < 2) return false;
      offset = o + 8;
      bytes = len & ~(size_t)1;
      return rate >= 8000 && rate <= 48000;
    }
    o += 8 + len + (len & 1);
  }
  return false;
}

// Scrolling text while audio plays: first visible line. First 15% of the time stays at the top.
inline int firstLine(uint32_t elapsed, uint32_t total, int lines, int visible) {
  int extra = lines - visible;
  if (extra <= 0 || total == 0) return 0;
  uint32_t start = total * 15 / 100;
  if (elapsed <= start) return 0;
  uint32_t on = elapsed - start, win = total - start;
  if (on >= win) return extra;
  int l = (int)((uint64_t)on * (extra + 1) / win);
  return l > extra ? extra : l;
}

// Word wrap by pixel width (width function supplied by the caller).
template <typename W>
inline std::vector<std::string> wrap(const std::string& text, int maxWidth, W&& width) {
  std::vector<std::string> out;
  std::string line, word;
  auto flush = [&]() {
    if (word.empty()) return;
    std::string trial = line.empty() ? word : line + " " + word;
    if (!line.empty() && width(trial) > maxWidth) {
      out.push_back(line);
      line = word;
    } else {
      line = trial;
    }
    word.clear();
  };
  for (char c : text) {
    if (c == ' ' || c == '\n') flush();
    else word += c;
  }
  flush();
  if (!line.empty()) out.push_back(line);
  return out;
}

// How often to ask /status: fast while waiting for a reply (first minute every 1.5 s, then 5 s),
// 5 s while the screen is on, 20 s otherwise.
inline uint32_t pollMs(bool waiting, uint32_t sinceCommandMs, bool screenOn) {
  if (waiting) return sinceCommandMs < 60000 ? 1500 : 5000;
  return screenOn ? 5000 : 20000;
}

// Screen power: full -> dimmed -> off after inactivity.
enum class Screen { Full, Dim, Off };
inline Screen screenState(uint32_t idleMs, uint32_t dimAfter = 15000, uint32_t offAfter = 45000) {
  if (idleMs >= offAfter) return Screen::Off;
  if (idleMs >= dimAfter) return Screen::Dim;
  return Screen::Full;
}

// Device configuration (from NVS, serial "CFG {json}" or secrets.h).
struct Config {
  std::string ssid, pass, host, token;
  std::string url;  // VPS mode: https://host[:port][/path]; empty = home mode (http://host:port)
  int port = 8788;
};
inline bool validUrl(const std::string& u) {
  const std::string pre = "https://";
  if (u.size() <= pre.size() || u.size() > 128 || u.compare(0, pre.size(), pre) != 0) return false;
  if (u.find_first_of(" ?#\"'\\") != std::string::npos) return false;
  std::string host = u.substr(pre.size(), u.find('/', pre.size()) - pre.size());
  return !host.empty() && host.find('@') == std::string::npos;
}
// url + "/status" without a double slash.
inline std::string joinUrl(std::string base, const std::string& path) {
  while (!base.empty() && base.back() == '/') base.pop_back();
  return base + path;
}
inline bool validConfig(const Config& c, std::string& why) {
  if (c.ssid.empty() || c.ssid.size() > 32) { why = "ssid"; return false; }
  if (c.pass.size() > 63) { why = "pass"; return false; }
  if (!c.url.empty()) {
    if (!validUrl(c.url)) { why = "url"; return false; }
  } else if (c.host.empty() || c.host.size() > 64 || c.host.find_first_of(" /:?#") != std::string::npos) {
    why = "host";
    return false;
  }
  if (c.port < 1 || c.port > 65535) { why = "port"; return false; }
  if (c.token.size() < 24 || c.token.size() > 128) { why = "token"; return false; }
  why.clear();
  return true;
}

// Alarm due: server time = RTC seconds + offset. Rings once per (id, time) pair; events older than
// 30 min (device was off) are skipped.
struct AlarmSeen { std::string id; uint32_t at = 0; };
inline bool alarmDue(uint32_t now, uint32_t at, const std::string& id, const AlarmSeen& last, uint32_t late = 1800) {
  if (now == 0 || at == 0 || now < at || now - at > late) return false;
  return !(last.id == id && last.at == at);
}

// Event beep pattern: attention = 2 beeps, done = 1.
inline int beepsFor(const std::string& kind) { return kind == "attention" ? 2 : 1; }

// "1:05" for 65 s.
inline std::string minSec(uint32_t s) {
  char b[16];
  snprintf(b, sizeof b, "%u:%02u", (unsigned)(s / 60), (unsigned)(s % 60));
  return b;
}

// Next page on the main screen: 0 = main, 1..n = alarms, then back to main.
inline int nextPage(int page, int alarms) { return (page + 1) % (alarms + 1); }

// ---------- Jingle Bells (James Lord Pierpont, 1857 - public domain), chorus ----------
struct Note { uint16_t hz; uint8_t eighths; };  // hz 0 = rest
inline std::vector<Note> jingleBells() {
  const uint16_t C = 523, D = 587, E = 659, F = 698, G = 784;
  return {
      {E, 2}, {E, 2}, {E, 4}, {E, 2}, {E, 2}, {E, 4}, {E, 2}, {G, 2}, {C, 3}, {D, 1}, {E, 8},
      {F, 2}, {F, 2}, {F, 3}, {F, 1}, {F, 2}, {E, 2}, {E, 2}, {E, 1}, {E, 1}, {E, 2}, {D, 2}, {D, 2}, {E, 2},
      {D, 4}, {G, 4},
      {E, 2}, {E, 2}, {E, 4}, {E, 2}, {E, 2}, {E, 4}, {E, 2}, {G, 2}, {C, 3}, {D, 1}, {E, 8},
      {F, 2}, {F, 2}, {F, 3}, {F, 1}, {F, 2}, {E, 2}, {E, 2}, {E, 1}, {E, 1}, {G, 2}, {G, 2}, {F, 2}, {D, 2},
      {C, 8},
  };
}
inline uint32_t songMs(const std::vector<Note>& song, uint32_t eighthMs) {
  uint32_t t = 0;
  for (auto& n : song) t += n.eighths * eighthMs;
  return t;
}
// Character bobbing to the beat: -3 / +3 px, switching every quarter note.
inline int bobOffset(uint32_t ms, uint32_t quarterMs) { return (ms / quarterMs) % 2 ? 3 : -3; }

}  // namespace logic
