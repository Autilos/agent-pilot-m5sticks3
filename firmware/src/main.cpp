// Agent Pilot: voice remote for AI coding agents (Claude Code, Codex, Orca, Claude API) on M5StickS3.
//
// Buttons (A = big front button, B = side button):
//   B hold        record a command for the agent (release = send). The reply is read aloud.
//   A hold        dictaphone: voice note saved on the computer (if notes are on). Never sent to the agent.
//   A click       play the waiting reply / dismiss a Claude Code event / next page (main -> alarms -> main)
//   B click       refresh now; on an alarm page: delete (second B click = confirm)
//   While an alarm rings: A = stop, B = snooze.
// Voice commands like "wake me up at 7" / "remind me in 10 minutes to ..." set alarms (server side);
// the device rings on time by itself using the clock from /status. Optional: "play Jingle Bells" plays the
// melody while the character dances.
//
// Configuration (Wi-Fi, server address, token) lives in NVS. It is written over USB serial by the setup
// tool (`python3 -m agentpilot device`) or the browser installer: one line `CFG {"ssid":..,"pass":..,
// "host":..,"port":..,"token":..}` (VPS mode: "url":"https://..." instead of host/port). A PlatformIO
// build may also bake defaults in include/secrets.h.
// Features (character, alarms, notes, voice) come from the server's /status, so changing them needs
// no re-flash.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <ESPmDNS.h>
#include <HTTPClient.h>
#include <M5Unified.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>

#include <atomic>
#include <vector>

#include "ca_letsencrypt.h"
#include "cat.h"
#include "dog.h"
#include "logic.h"

#if __has_include("secrets.h")
#include "secrets.h"
#endif
#ifndef PILOT_WIFI_SSID
#define PILOT_WIFI_SSID ""
#define PILOT_WIFI_PASS ""
#define PILOT_HOST ""
#define PILOT_PORT 8788
#define PILOT_TOKEN ""
#endif
#ifndef PILOT_URL
#define PILOT_URL ""
#endif

// TLS handshake (mbedTLS) in VPS mode needs more than the default 8 KB loop stack.
SET_LOOP_TASK_STACK_SIZE(16 * 1024);

#define LOG(...) Serial.printf(__VA_ARGS__)

// ---------- settings ----------
static const uint32_t RATE = 16000;
static const uint32_t MAX_COMMAND_S = 12;
static const uint32_t MAX_NOTE_S = 120;
static const size_t CHUNK = 800;  // 50 ms
static const uint32_t TIMEOUT_STATUS_MS = 6000;
static const uint32_t TIMEOUT_VOICE_MS = 65000;
static const uint32_t AUTOPLAY_WINDOW_MS = 5UL * 60 * 1000;
static const uint32_t WAIT_WINDOW_MS = 15UL * 60 * 1000;
static const size_t MAX_AUDIO = 2 * 1024 * 1024;
static const uint8_t BRIGHT_FULL = 60, BRIGHT_DIM = 8;
static const uint8_t VOL_TONES = 78, VOL_RING = 150;
static const uint32_t FRAME_MS = 55;

static const uint16_t C_BG = TFT_BLACK;
static const uint16_t C_BAR = 0x18E3;
static const uint16_t C_ACCENT = 0xFC60;  // orange
static const uint16_t C_OK = 0x07E0;
static const uint16_t C_GREY = 0xAD55;
static const uint16_t C_ERR = 0xF800;
static const uint16_t C_ALARM = 0xFFE0;
static const uint16_t C_EVENT = 0x5DDF;   // light blue

static const int CHAR_X = 2, CHAR_Y = 22, CHAR_SIZE = 60;

// ---------- texts (ASCII only: built-in fonts have no diacritics) ----------
struct Texts {
  const char *ready, *hint, *recording, *sending, *thinking, *listen, *note, *noteHint, *saved, *noWifi,
      *noServer, *setup1, *setup2, *ringStop, *deleteQ, *tooShort, *notesOff, *error, *alarm, *reminder, *dismiss;
};
static const Texts EN = {"Ready", "B hold = talk  A hold = note", "Listening -> ", "Sending...", "Thinking...",
                         "A = listen", "Note...", "Talk, release A = save", "Saved", "No Wi-Fi", "No server",
                         "Setup needed", "Run: python3 -m agentpilot device (USB) or the browser installer",
                         "A = stop  B = snooze", "Delete? B = yes, A = no", "Too short", "Notes are off",
                         "Error", "Alarm", "Reminder", "A = OK"};
static const Texts PL = {"Gotowy", "B trzymaj = mow  A trzymaj = notatka", "Slucham -> ", "Wysylam...",
                         "Mysle...", "A = posluchaj", "Notatka...", "Mow, pusc A = zapisz", "Zapisano",
                         "Brak Wi-Fi", "Brak serwera", "Potrzebna konfiguracja",
                         "Uruchom: python3 -m agentpilot device (USB) albo instalator w przegladarce",
                         "A = stop  B = drzemka", "Usunac? B = tak, A = nie", "Za krotko", "Notatki wylaczone",
                         "Blad", "Budzik", "Przypomnienie", "A = OK"};
static const Texts* tx = &EN;

// ---------- state ----------
struct Reply { String id, label, text; size_t bytes = 0; bool err = false; };
struct Event { String id, kind, title, text; };
struct Alarm { String id; char type = 'b'; uint32_t at = 0; String text; };

static logic::Config conf;
static bool configured = false;
static Preferences nvs;
static IPAddress serverIp;
static bool ipKnown = false;
static WiFiClient plainClient;
static WiFiClientSecure tlsClient;

static String agentName = "Agent";
static char character = 'c';  // c = cat, d = dog, n = none
static bool fAlarms = false, fNotes = false, fVoice = true;
static Reply reply;
static Event event;
static std::vector<Alarm> alarms;
static int waitingJobs = 0;
static String announcedReply, announcedEvent;
static int32_t clockOffset = 0;  // server epoch - millis()/1000
static bool clockOk = false;
static int32_t tzOffset = 0;
static logic::AlarmSeen lastRung;
static String lastError;

static uint32_t lastPollMs = 0, lastActivityMs = 0, lastCommandMs = 0;
static bool commandPending = false;  // sent a command, reply not played yet
static int page = 0;                 // 0 = main, 1..n = alarm pages
static bool confirmDelete = false;
static logic::Screen screen = logic::Screen::Full;
static String flashTitle, flashText;
static uint32_t flashUntil = 0;

static LGFX_Sprite charSprite(&M5.Display);
static SemaphoreHandle_t displayMutex = nullptr;
struct DisplayLock {
  DisplayLock() { if (displayMutex) xSemaphoreTake(displayMutex, portMAX_DELAY); }
  ~DisplayLock() { if (displayMutex) xSemaphoreGive(displayMutex); }
};

static uint32_t nowEpoch() { return clockOk ? (uint32_t)(millis() / 1000 + clockOffset) : 0; }
static int textX() { return character == 'n' ? 4 : 68; }

// ---------- configuration ----------
static void loadConfig() {
  nvs.begin("pilot", false);
  conf.ssid = nvs.getString("ssid", PILOT_WIFI_SSID).c_str();
  conf.pass = nvs.getString("pass", PILOT_WIFI_PASS).c_str();
  conf.host = nvs.getString("host", PILOT_HOST).c_str();
  conf.port = nvs.getInt("port", PILOT_PORT);
  conf.token = nvs.getString("token", PILOT_TOKEN).c_str();
  conf.url = nvs.getString("url", PILOT_URL).c_str();
  std::string why;
  configured = logic::validConfig(conf, why);
  LOG("[cfg] %s (ssid=%s host=%s port=%d url=%s token=%s)\n", configured ? "ok" : ("missing " + why).c_str(),
      conf.ssid.c_str(), conf.host.c_str(), conf.port, conf.url.empty() ? "-" : conf.url.c_str(),
      conf.token.empty() ? "no" : "yes");
}

// Diagnostics over USB (defined further down): STATE, POLL, PLAY, SONG, BEEP.
static void printState();
static void poll();
static void playReply();
static void playSong();
static void beep(int n);
static void drawMain();

static void handleSerialLine(const String& line) {
  if (line == "STATE") { printState(); return; }
  if (line == "POLL") { poll(); drawMain(); printState(); return; }
  if (line == "PLAY") {
    if (reply.id.length()) playReply();
    else Serial.println("PLAY nothing waiting");
    return;
  }
  if (line == "SONG") { playSong(); Serial.println("SONG done"); return; }
  if (line == "BEEP") { beep(2); Serial.println("BEEP done"); return; }
  if (line == "CFG?") {
    Serial.printf("CFG ssid=%s host=%s port=%d url=%s token=%s\n", conf.ssid.c_str(), conf.host.c_str(), conf.port,
                  conf.url.empty() ? "-" : conf.url.c_str(), conf.token.empty() ? "no" : "set");
    return;
  }
  if (line == "INFO") {
    Serial.printf("INFO agent-pilot ip=%s rssi=%d heap=%u psram=%u bat=%d%%\n", WiFi.localIP().toString().c_str(),
                  WiFi.RSSI(), (unsigned)ESP.getFreeHeap(), (unsigned)ESP.getFreePsram(),
                  (int)M5.Power.getBatteryLevel());
    return;
  }
  if (line == "RESET-CFG") {
    nvs.clear();
    Serial.println("CFG OK cleared");
    delay(200);
    ESP.restart();
  }
  if (!line.startsWith("CFG ")) return;
  JsonDocument j;
  if (deserializeJson(j, line.substring(4))) {
    Serial.println("CFG ERR json");
    return;
  }
  logic::Config c;
  c.ssid = (const char*)(j["ssid"] | "");
  c.pass = (const char*)(j["pass"] | "");
  c.host = (const char*)(j["host"] | "");
  c.port = j["port"] | 8788;
  c.token = (const char*)(j["token"] | "");
  c.url = (const char*)(j["url"] | "");
  std::string why;
  if (!logic::validConfig(c, why)) {
    Serial.printf("CFG ERR %s\n", why.c_str());
    return;
  }
  nvs.putString("ssid", c.ssid.c_str());
  nvs.putString("pass", c.pass.c_str());
  nvs.putString("host", c.host.c_str());
  nvs.putInt("port", c.port);
  nvs.putString("token", c.token.c_str());
  nvs.putString("url", c.url.c_str());
  Serial.println("CFG OK");
  Serial.flush();
  delay(300);
  ESP.restart();
}

static void serialCommands() {
  static String buf;
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (buf.length()) handleSerialLine(buf);
      buf = "";
    } else if (buf.length() < 600) {
      buf += ch;
    }
  }
}

// ---------- sound ----------
static uint8_t volume(uint8_t want) { return M5.Power.getVBUSVoltage() > 4000 ? want : std::min<uint8_t>(want, 95); }

static void beep(int n = 2) {
  for (int i = 0; i < n; i++) {
    M5.Speaker.tone(i % 2 ? 2900 : 2200, 180);
    delay(250);
  }
}

static void beepReply() {
  const int tones[] = {1800, 2400, 3000};
  for (int t : tones) {
    M5.Speaker.tone(t, 160);
    delay(210);
  }
}

// ---------- screen ----------
static void setScreen(logic::Screen s) {
  if (s == screen) return;
  if (screen == logic::Screen::Off) M5.Display.wakeup();
  if (s == logic::Screen::Full) M5.Display.setBrightness(BRIGHT_FULL);
  else if (s == logic::Screen::Dim) M5.Display.setBrightness(BRIGHT_DIM);
  else { M5.Display.setBrightness(0); M5.Display.sleep(); }
  screen = s;
}

static void wake() {
  lastActivityMs = millis();
  setScreen(logic::Screen::Full);
}

// dy shifts the character up/down (dancing); the sprite has a 4 px margin so the old frame is erased.
static void drawCharacter(const kot::Klatka& k, int dy = 0) {
  if (character == 'n') return;
  if (!charSprite.getBuffer()) {
    charSprite.setColorDepth(16);
    if (!charSprite.createSprite(CHAR_SIZE, CHAR_SIZE + 8)) return;
  }
  charSprite.fillSprite(C_BG);
  {
    // draw into the middle of the taller sprite, shifted by dy
    auto* clip = &charSprite;
    clip->setClipRect(0, 4 + dy, CHAR_SIZE, CHAR_SIZE);
    struct Shifted {
      LGFX_Sprite* s; int oy;
      void fillRect(int x, int y, int w, int h, uint16_t c) { s->fillRect(x, y + oy, w, h, c); }
      void fillCircle(int x, int y, int r, uint16_t c) { s->fillCircle(x, y + oy, r, c); }
      void fillEllipse(int x, int y, int rx, int ry, uint16_t c) { s->fillEllipse(x, y + oy, rx, ry, c); }
      void fillTriangle(int a, int b, int c2, int d, int e, int f, uint16_t c) { s->fillTriangle(a, b + oy, c2, d + oy, e, f + oy, c); }
      void drawLine(int a, int b, int c2, int d, uint16_t c) { s->drawLine(a, b + oy, c2, d + oy, c); }
    } g{clip, 4 + dy};
    if (character == 'd') dog::draw(g, CHAR_SIZE, CHAR_SIZE, k);
    else kot::rysuj(g, CHAR_SIZE, CHAR_SIZE, k);
    clip->clearClipRect();
  }
  DisplayLock l;
  charSprite.pushSprite(CHAR_X, CHAR_Y - 4);
}

// Thinking animation in its own task while loop() waits on the network.
static std::atomic<bool> thinking{false};
static SemaphoreHandle_t thinkingDone = nullptr;
static void thinkingTask(void*) {
  uint32_t t0 = millis(), sig = 0;
  while (thinking.load()) {
    kot::Klatka k;
    k.stan = kot::Stan::Mysli;
    k.ms = millis() - t0;
    uint32_t p = kot::podpis(k);
    if (p != sig) { sig = p; drawCharacter(k); }
    vTaskDelay(pdMS_TO_TICKS(FRAME_MS));
  }
  xSemaphoreGive(thinkingDone);
  vTaskDelete(nullptr);
}
static void thinkStart() {
  if (character == 'n' || thinking.load()) return;
  if (!thinkingDone) thinkingDone = xSemaphoreCreateBinary();
  thinking.store(true);
  if (xTaskCreatePinnedToCore(thinkingTask, "think", 4096, nullptr, 1, nullptr, 1) != pdPASS) thinking.store(false);
}
static void thinkStop() {
  if (!thinking.load()) return;
  thinking.store(false);
  xSemaphoreTake(thinkingDone, pdMS_TO_TICKS(1000));
}

static void topBar(const String& left, uint16_t color) {
  auto& d = M5.Display;
  DisplayLock l;
  d.fillRect(0, 0, d.width(), 18, C_BAR);
  d.setFont(&fonts::Font2);
  d.setTextDatum(top_left);
  d.setTextColor(color, C_BAR);
  d.drawString(left, 4, 1);
  String right;
  uint32_t e = nowEpoch();
  if (e) {
    uint32_t loc = e + tzOffset;
    char b[8];
    snprintf(b, sizeof b, "%02u:%02u", (unsigned)(loc / 3600 % 24), (unsigned)(loc / 60 % 60));
    right = b;
  }
  int bat = M5.Power.getBatteryLevel();
  if (bat >= 0) right += " " + String(bat) + "%";
  d.setTextDatum(top_right);
  d.setTextColor(C_GREY, C_BAR);
  d.drawString(right, d.width() - 3, 1);
  d.setTextDatum(top_left);
}

static void bottomHint(const char* s) {
  auto& d = M5.Display;
  DisplayLock l;
  d.setFont(&fonts::Font0);
  d.setTextColor(C_GREY, C_BG);
  d.setTextDatum(bottom_left);
  d.drawString(s, 3, d.height() - 2);
  d.setTextDatum(top_left);
}

static int drawWrapped(const String& text, int x, int y, int w, int maxLines, int lineH, uint16_t color) {
  auto& d = M5.Display;
  DisplayLock l;
  d.setTextColor(color, C_BG);
  auto lines = logic::wrap(std::string(text.c_str()), w, [&](const std::string& s) { return d.textWidth(s.c_str()); });
  int n = 0;
  for (auto& s : lines) {
    if (n >= maxLines) break;
    d.drawString(s.c_str(), x, y + n * lineH);
    n++;
  }
  return n;
}

static String alarmLabel(const Alarm& a) {
  uint32_t loc = a.at + tzOffset;
  char b[8];
  snprintf(b, sizeof b, "%02u:%02u", (unsigned)(loc / 3600 % 24), (unsigned)(loc / 60 % 60));
  return String(a.type == 'b' ? tx->alarm : tx->reminder) + " " + b;
}

static void drawMain() {
  auto& d = M5.Display;
  {
    DisplayLock l;
    d.fillScreen(C_BG);
  }
  const int x = textX(), w = d.width() - x - 4;
  if (!configured) {
    topBar("Agent Pilot", C_ACCENT);
    d.setFont(&fonts::Font2);
    drawWrapped(tx->setup1, 4, 24, d.width() - 8, 1, 16, C_ACCENT);
    drawWrapped(tx->setup2, 4, 44, d.width() - 8, 5, 16, TFT_WHITE);
    return;
  }
  if (page > 0 && page <= (int)alarms.size()) {
    const Alarm& a = alarms[page - 1];
    topBar(String(page) + "/" + String(alarms.size()), C_ALARM);
    kot::Klatka k;
    drawCharacter(k);
    d.setFont(&fonts::Font2);
    drawWrapped(alarmLabel(a), x, 26, w, 1, 16, C_ALARM);
    drawWrapped(a.text, x, 46, w, 3, 16, TFT_WHITE);
    bottomHint(confirmDelete ? tx->deleteQ : "A = next  B = delete");
    return;
  }
  topBar(agentName, lastError.length() ? C_ERR : C_OK);
  kot::Klatka k;
  k.stan = commandPending && !reply.id.length() ? kot::Stan::Mysli : kot::Stan::Spoczynek;
  drawCharacter(k);
  d.setFont(&fonts::Font2);
  int y = 24;
  if (flashUntil > millis()) {
    y += 16 * drawWrapped(flashTitle, x, y, w, 1, 16, C_ACCENT);
    drawWrapped(flashText, x, y, w, 5, 16, TFT_WHITE);
    bottomHint(tx->hint);
    return;
  }
  if (event.id.length()) {
    y += 16 * drawWrapped(event.title, x, y, w, 2, 16, C_EVENT);
    drawWrapped(event.text, x, y, w, 4, 16, TFT_WHITE);
    bottomHint(tx->dismiss);
    return;
  }
  if (reply.id.length()) {
    y += 16 * drawWrapped(reply.label + ":", x, y, w, 1, 16, reply.err ? C_ERR : C_OK);
    drawWrapped(reply.text, x, y, w, 5, 16, TFT_WHITE);
    bottomHint(reply.bytes ? tx->listen : tx->dismiss);
    return;
  }
  if (lastError.length()) {
    drawWrapped(lastError, x, y, w, 2, 16, C_ERR);
    y += 36;
  } else {
    drawWrapped(commandPending || waitingJobs ? tx->thinking : tx->ready, x, y, w, 1, 16, C_GREY);
    y += 20;
  }
  if (fAlarms && !alarms.empty()) drawWrapped(alarmLabel(alarms[0]), x, y, w, 1, 16, C_ALARM);
  bottomHint(tx->hint);
}

static void flash(const String& title, const String& text, uint32_t ms) {
  flashTitle = title;
  flashText = text;
  flashUntil = millis() + ms;
  wake();
  drawMain();
}

// ---------- network ----------
static bool wifiUp(uint32_t waitMs = 10000) {
  if (!configured) return false;
  if (WiFi.status() == WL_CONNECTED) return true;
  if (WiFi.getMode() == WIFI_OFF || WiFi.status() == WL_DISCONNECTED || WiFi.status() == WL_IDLE_STATUS ||
      WiFi.status() == WL_NO_SSID_AVAIL || WiFi.status() == WL_CONNECT_FAILED) {
    WiFi.mode(WIFI_STA);
    WiFi.begin(conf.ssid.c_str(), conf.pass.c_str());
  }
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < waitMs) delay(50);
  if (WiFi.status() == WL_CONNECTED) {
    WiFi.setSleep(true);  // modem sleep
    MDNS.begin("agent-pilot");
    return true;
  }
  return false;
}

static bool vpsMode() { return !conf.url.empty(); }

static bool resolveServer() {
  if (vpsMode()) return true;  // the TLS client resolves the name itself
  if (ipKnown) return true;
  String h = conf.host.c_str();
  if (serverIp.fromString(h)) { ipKnown = true; return true; }
  if (h.endsWith(".local")) {
    IPAddress ip = MDNS.queryHost(h.substring(0, h.length() - 6), 3000);
    if (ip != IPAddress(0, 0, 0, 0)) { serverIp = ip; ipKnown = true; return true; }
    return false;
  }
  if (WiFi.hostByName(h.c_str(), serverIp) == 1) { ipKnown = true; return true; }
  return false;
}

// Home: http://IP:port/path. VPS: https://url/path, certificate checked against the Let's Encrypt roots.
static bool beginHttp(HTTPClient& http, const String& path) {
  if (vpsMode()) {
    tlsClient.setCACert(CA_LETSENCRYPT);
    tlsClient.setHandshakeTimeout(15);
    http.setConnectTimeout(10000);
    return http.begin(tlsClient, String(logic::joinUrl(conf.url, path.c_str()).c_str()));
  }
  http.setConnectTimeout(5000);
  return http.begin(plainClient, "http://" + serverIp.toString() + ":" + String(conf.port) + path);
}

// Returns the HTTP code or < 0: -100 no Wi-Fi, -101 server not found, other negatives from HTTPClient.
static int request(const char* method, const String& path, const uint8_t* body, size_t len, const char* ctype,
                   uint32_t timeoutMs, String& out) {
  if (!wifiUp()) return -100;
  if (!resolveServer()) return -101;
  HTTPClient http;
  http.setTimeout(timeoutMs);
  if (!beginHttp(http, path)) return -102;
  http.addHeader("X-Pilot-Token", conf.token.c_str());
  int code;
  if (strcmp(method, "GET") == 0) {
    code = http.GET();
  } else {
    http.addHeader("Content-Type", ctype);
    code = http.sendRequest(method, const_cast<uint8_t*>(body), len);
  }
  if (code > 0) out = http.getString();
  http.end();
  if (code < 0) ipKnown = false;  // computer may have a new address
  return code;
}

static int postJson(JsonDocument& j, String& out) {
  String body;
  serializeJson(j, body);
  return request("POST", "/action", (const uint8_t*)body.c_str(), body.length(), "application/json", 15000, out);
}

static String errorText(int code, const String& body) {
  if (code == -100) return tx->noWifi;
  if (code < 0) return tx->noServer;
  JsonDocument j;
  if (!deserializeJson(j, body) && j["err"].is<const char*>()) return String((const char*)j["err"]);
  return String(tx->error) + " " + String(code);
}

static void readAlarms(JsonVariantConst s) {
  if (s["ts"].is<uint32_t>()) {
    clockOffset = (int32_t)((uint32_t)s["ts"] - millis() / 1000);
    clockOk = true;
  }
  if (s["tz"].is<int>()) tzOffset = s["tz"];
  if (!s["bz"].is<JsonArrayConst>()) { if (!s["bz"].isNull()) alarms.clear(); return; }
  alarms.clear();
  for (JsonVariantConst a : s["bz"].as<JsonArrayConst>()) {
    Alarm x;
    x.id = (const char*)(a["id"] | "");
    x.type = String((const char*)(a["r"] | "b"))[0];
    x.at = a["k"] | 0;
    x.text = (const char*)(a["o"] | "");
    if (x.id.length()) alarms.push_back(x);
  }
}

static void poll() {
  lastPollMs = millis();
  String out;
  int code = request("GET", "/status", nullptr, 0, "", TIMEOUT_STATUS_MS, out);
  if (code != 200) {
    lastError = errorText(code, out);
    LOG("[status] %d %s\n", code, lastError.c_str());
    return;
  }
  JsonDocument s;
  if (deserializeJson(s, out)) { lastError = tx->error; return; }
  lastError = "";
  agentName = (const char*)(s["agent"] | "Agent");
  tx = String((const char*)(s["lang"] | "en")) == "pl" ? &PL : &EN;
  JsonVariantConst f = s["f"];
  String c = (const char*)(f["c"] | "cat");
  char nc = c == "dog" ? 'd' : c == "none" ? 'n' : 'c';
  if (nc != character) {
    charSprite.deleteSprite();
    LOG("[char] %c\n", nc);
  }
  character = nc;
  fAlarms = f["a"] | false;
  fNotes = f["n"] | false;
  fVoice = f["v"] | true;
  JsonVariantConst r = s["r"];
  waitingJobs = r["wait"] | 0;
  reply = Reply();
  if (r["id"].is<const char*>()) {
    reply.id = (const char*)r["id"];
    reply.label = (const char*)(r["b"] | "");
    reply.text = (const char*)(r["t"] | "");
    reply.bytes = r["bt"] | 0;
    reply.err = r["err"] | false;
  }
  event = Event();
  JsonVariantConst e = s["ev"];
  if (e["id"].is<const char*>()) {
    event.id = (const char*)e["id"];
    event.kind = (const char*)(e["k"] | "done");
    event.title = (const char*)(e["t"] | "");
    event.text = (const char*)(e["x"] | "");
  }
  readAlarms(s.as<JsonVariantConst>());
  if (page > (int)alarms.size()) page = 0;
}

static void printState() {
  Serial.printf("STATE cfg=%d wifi=%d ip=%s agent=%s char=%c alarms_on=%d notes_on=%d voice_on=%d err=%s\n",
                configured, WiFi.status() == WL_CONNECTED, WiFi.localIP().toString().c_str(), agentName.c_str(),
                character, fAlarms, fNotes, fVoice, lastError.length() ? lastError.c_str() : "-");
  Serial.printf("STATE reply=%s bytes=%u wait=%d event=%s kind=%s alarms=%u clock=%d now=%u\n",
                reply.id.length() ? reply.id.c_str() : "-", (unsigned)reply.bytes, waitingJobs,
                event.id.length() ? event.id.c_str() : "-", event.kind.length() ? event.kind.c_str() : "-",
                (unsigned)alarms.size(), clockOk, (unsigned)nowEpoch());
  for (auto& a : alarms) Serial.printf("STATE alarm %s type=%c at=%u\n", a.id.c_str(), a.type, (unsigned)a.at);
}

// ---------- playback ----------
static bool playWithCharacter(const String& title, const String& text, const int16_t* pcm, size_t samples,
                              uint32_t rate) {
  auto& d = M5.Display;
  {
    DisplayLock l;
    d.fillScreen(C_BG);
  }
  topBar(title, C_OK);
  const int x = textX(), w = d.width() - x - 4;
  d.setFont(&fonts::Font2);
  auto lines = logic::wrap(std::string(text.c_str()), w, [&](const std::string& s) { return d.textWidth(s.c_str()); });
  const int visible = (d.height() - 22 - 14) / 16;
  auto drawLines = [&](int first) {
    DisplayLock l;
    d.fillRect(x, 22, d.width() - x, visible * 16, C_BG);
    d.setTextColor(TFT_WHITE, C_BG);
    for (int i = 0; i < visible && first + i < (int)lines.size(); i++) d.drawString(lines[first + i].c_str(), x, 22 + i * 16);
  };
  drawLines(0);
  bottomHint("A / B = stop");
  M5.Speaker.setVolume(volume(255));
  M5.Speaker.playRaw(pcm, samples, rate, false, 1, -1, true);
  const uint32_t total = (uint32_t)((uint64_t)samples * 1000 / rate);
  const size_t win = rate / 20;
  uint32_t start = millis(), lastFrame = 0;
  int shown = 0;
  kot::Klatka k;
  k.stan = kot::Stan::Mowi;
  bool stopped = false;
  while (M5.Speaker.isPlaying() && millis() - start < total + 3000) {
    uint32_t el = millis() - start;
    int f = logic::firstLine(el, total, lines.size(), visible);
    if (f != shown) { drawLines(f); shown = f; }
    if (el - lastFrame >= FRAME_MS) {
      lastFrame = el;
      size_t pos = (size_t)((uint64_t)el * rate / 1000);
      int amp = pos < samples ? kot::amplituda(pcm + pos, std::min(win, samples - pos)) : 0;
      k.pyszczek = kot::wygladzPyszczek(k.pyszczek, kot::otwarciePyszczka(amp));
      k.ms = el;
      drawCharacter(k);
    }
    M5.update();
    if (M5.BtnA.wasClicked() || M5.BtnB.wasClicked()) { stopped = true; break; }
    delay(10);
  }
  M5.Speaker.stop();
  M5.Speaker.setVolume(volume(VOL_TONES));
  return stopped;
}

// Downloads /audio?id= into PSRAM and plays it. Returns false when there was nothing to play.
static bool playAudio(const String& id, size_t bytesHint, const String& title, const String& text) {
  if (!wifiUp() || !resolveServer()) return false;
  size_t max = bytesHint ? std::min(bytesHint + 1024, MAX_AUDIO) : MAX_AUDIO;
  uint8_t* buf = (uint8_t*)ps_malloc(max);
  if (!buf) return false;
  thinkStart();
  size_t got = 0;
  int code = -1;
  // Up to 3 tries: on a weak signal the stream sometimes ends early (seen on a real StickS3 at -73 dBm:
  // 12.9 kB of 43 kB, then the reply was lost). A short read is retried, never played half.
  WiFi.setSleep(false);  // modem sleep between beacons slows and stalls a long download
  for (int attempt = 0; attempt < 3; attempt++) {
    if (attempt) {
      LOG("[audio] %s: short read %u B (HTTP %d), retry %d\n", id.c_str(), (unsigned)got, code, attempt);
      delay(300);
    }
    got = 0;
    int len = -1;
    HTTPClient http;
    http.setTimeout(15000);
    if (!beginHttp(http, "/audio?id=" + id)) { code = -102; continue; }
    http.addHeader("X-Pilot-Token", conf.token.c_str());
    code = http.GET();
    if (code == 200) {
      len = http.getSize();
      WiFiClient* s = http.getStreamPtr();
      uint32_t last = millis();
      int closedChecks = 0;
      while (len > 0 && got < (size_t)len && got < max && millis() - last < 10000) {
        size_t av = s->available();
        if (av) {
          int r = s->readBytes(buf + got, std::min(av, std::min((size_t)len, max) - got));
          if (r > 0) { got += r; last = millis(); }
          closedChecks = 0;
        } else if (!s->connected() && ++closedChecks > 40) {  // 200 ms grace: data may still be arriving
          break;
        } else {
          delay(5);
        }
      }
    }
    http.end();
    if (code == 404 || code == 401) break;  // no such clip / bad token: retrying will not help
    if (code == 200 && len > 0 && got == (size_t)len) break;
  }
  WiFi.setSleep(true);
  thinkStop();
  uint32_t rate;
  size_t off, bytes;
  if (code != 200 || !logic::parseWav(buf, got, rate, off, bytes)) {
    LOG("[audio] %s: HTTP %d, %u B\n", id.c_str(), code, (unsigned)got);
    free(buf);
    return false;
  }
  LOG("[audio] %s: playing %u B at %u Hz\n", id.c_str(), (unsigned)bytes, (unsigned)rate);
  playWithCharacter(title, text, (const int16_t*)(buf + off), bytes / 2, rate);
  free(buf);
  return true;
}

static void markPlayed(const String& id) {
  JsonDocument j;
  j["a"] = "played";
  j["id"] = id;
  String out;
  postJson(j, out);
}

static void playReply() {
  if (!reply.id.length()) return;
  Reply r = reply;
  if (r.bytes && !playAudio(r.id, r.bytes, r.label, r.text)) {
    // Keep the reply on the server: A plays it again (it used to be marked as played and lost).
    flash(tx->error, tx->listen, 4000);
    return;
  }
  markPlayed(r.id);
  commandPending = false;
  reply = Reply();
  announcedReply = r.id;
  poll();
  drawMain();
}

static void dismissEvent() {
  JsonDocument j;
  j["a"] = "seen";
  j["id"] = event.id;
  String out;
  postJson(j, out);
  event = Event();
  drawMain();
}

// ---------- recording ----------
// Records while `held()` is true (or until maxS). Returns sample count; buffer has a 44-byte WAV header.
template <typename H>
static size_t record(uint8_t*& buf, uint32_t maxS, const String& title, const char* hint, H&& held) {
  size_t maxSamples = RATE * maxS;
  buf = (uint8_t*)ps_malloc(44 + maxSamples * 2);
  while (!buf && maxS > 30) {
    maxS -= 30;
    maxSamples = RATE * maxS;
    buf = (uint8_t*)ps_malloc(44 + maxSamples * 2);
  }
  if (!buf) return 0;
  int16_t* s = (int16_t*)(buf + 44);
  auto& d = M5.Display;
  wake();
  {
    DisplayLock l;
    d.fillScreen(C_BG);
  }
  topBar(title, C_ERR);
  d.setFont(&fonts::Font2);
  drawWrapped(hint, textX(), 26, d.width() - textX() - 4, 3, 16, TFT_WHITE);
  M5.Speaker.end();
  M5.Mic.begin();
  size_t pos = 0;
  uint32_t start = millis(), lastFrame = 0;
  while (pos + CHUNK <= maxSamples) {
    if (M5.Mic.record(s + pos, CHUNK, RATE)) pos += CHUNK;
    M5.update();
    if (!held()) break;
    if (millis() - lastFrame >= FRAME_MS) {
      lastFrame = millis();
      kot::Klatka k;
      k.stan = kot::Stan::Slucha;
      k.ms = lastFrame - start;
      k.poziom = kot::poziomMikrofonu(pos >= RATE / 20 ? kot::amplituda(s + pos - RATE / 20, RATE / 20) : 0);
      drawCharacter(k);
      DisplayLock l;
      d.fillRect(4, 100, (d.width() - 8) * pos / maxSamples, 6, C_ERR);
      d.setFont(&fonts::Font0);
      d.setTextColor(C_GREY, C_BG);
      d.drawString((logic::minSec((millis() - start) / 1000) + " / " + logic::minSec(maxS)).c_str(), 4, 112);
      d.setFont(&fonts::Font2);
    }
  }
  while (M5.Mic.isRecording()) delay(1);
  M5.Mic.end();
  M5.Speaker.begin();
  M5.Speaker.setVolume(volume(VOL_TONES));
  logic::wavHeader(buf, pos, RATE);
  return pos;
}

static void handleSpeak(JsonVariantConst sp) {
  if (!sp["id"].is<const char*>()) return;
  String id = (const char*)sp["id"];
  size_t bt = sp["bt"] | 0;
  if (bt) playAudio(id, bt, tx->alarm, (const char*)(sp["t"] | ""));
}

// "play Jingle Bells": melody from the speaker, the character dances (bobs to the beat, mouth on every note).
static void playSong() {
  auto song = logic::jingleBells();
  LOG("[song] Jingle Bells, %u notes\n", (unsigned)song.size());
  const uint32_t eighth = 150, quarter = 2 * eighth;
  auto& d = M5.Display;
  wake();
  {
    DisplayLock l;
    d.fillScreen(C_BG);
  }
  topBar("Jingle Bells", C_OK);
  d.setFont(&fonts::Font2);
  drawWrapped("Jingle bells, jingle bells, jingle all the way!", textX(), 30, d.width() - textX() - 4, 4, 16,
              TFT_WHITE);
  bottomHint("A / B = stop");
  M5.Speaker.setVolume(volume(120));
  const uint32_t t0 = millis();
  kot::Klatka k;
  k.stan = kot::Stan::Mowi;
  for (auto& n : song) {
    const uint32_t len = n.eighths * eighth, start = millis();
    if (n.hz) M5.Speaker.tone(n.hz, len * 9 / 10);
    while (millis() - start < len) {
      uint32_t el = millis() - t0;
      k.ms = el;
      k.pyszczek = (millis() - start) < len * 6 / 10 && n.hz ? 3 : 0;
      drawCharacter(k, logic::bobOffset(el, quarter));
      M5.update();
      if (M5.BtnA.wasClicked() || M5.BtnB.wasClicked()) {
        M5.Speaker.stop();
        M5.Speaker.setVolume(volume(VOL_TONES));
        drawMain();
        return;
      }
      delay(FRAME_MS / 2);
    }
  }
  M5.Speaker.setVolume(volume(VOL_TONES));
  drawMain();
}

static void recordCommand() {
  uint8_t* buf = nullptr;
  size_t n = record(buf, MAX_COMMAND_S, String(tx->recording) + agentName, "", [] { return M5.BtnB.isPressed(); });
  if (!buf) { flash(tx->error, "PSRAM", 3000); return; }
  if (n < RATE / 2) { free(buf); flash(tx->tooShort, tx->hint, 3000); return; }
  {
    DisplayLock l;
    M5.Display.fillScreen(C_BG);
  }
  topBar(tx->sending, C_ACCENT);
  thinkStart();
  String out;
  int code = request("POST", "/voice", buf, 44 + n * 2, "audio/wav", TIMEOUT_VOICE_MS, out);
  thinkStop();
  free(buf);
  if (code != 200) { flash(tx->error, errorText(code, out), 6000); return; }
  JsonDocument j;
  deserializeJson(j, out);
  if (j["song"].is<const char*>()) {  // "play Jingle Bells" (recognised on the server, no agent)
    playSong();
    return;
  }
  if (!j["speak"].isNull()) {  // alarm command: confirmation clip
    readAlarms(j.as<JsonVariantConst>());
    beep(1);
    handleSpeak(j["speak"]);
    flash((const char*)(j["info"] | ""), (const char*)(j["said"] | ""), 6000);
    return;
  }
  if (j["wait"] | false) {
    commandPending = true;
    lastCommandMs = millis();
  }
  beep(1);
  flash((const char*)(j["info"] | ""), String("\"") + (const char*)(j["said"] | "") + "\"", 8000);
}

static void recordNote() {
  if (!fNotes) { flash(tx->notesOff, "", 3000); return; }
  uint8_t* buf = nullptr;
  size_t n = record(buf, MAX_NOTE_S, tx->note, tx->noteHint, [] { return M5.BtnA.isPressed(); });
  if (!buf) { flash(tx->error, "PSRAM", 3000); return; }
  if (n < RATE / 2) { free(buf); flash(tx->tooShort, "", 3000); return; }
  {
    DisplayLock l;
    M5.Display.fillScreen(C_BG);
  }
  topBar(tx->sending, C_ACCENT);
  thinkStart();
  String out;
  int code = request("POST", "/note", buf, 44 + n * 2, "audio/wav", TIMEOUT_VOICE_MS, out);
  thinkStop();
  free(buf);
  JsonDocument j;
  deserializeJson(j, out);
  if (code == 200 && !j["speak"].isNull()) {  // "remind me ..." said into the dictaphone
    readAlarms(j.as<JsonVariantConst>());
    handleSpeak(j["speak"]);
  }
  if (code == 200 || code == 202) {
    beep(1);
    flash((const char*)(j["info"] | tx->saved), (const char*)(j["said"] | ""), 5000);
  } else {
    flash(tx->error, errorText(code, out), 6000);
  }
}

// ---------- alarms ----------
static void alarmAction(const String& id, const char* what) {
  JsonDocument j;
  j["a"] = "alarm";
  j["id"] = id;
  j["do"] = what;
  String out;
  if (postJson(j, out) == 200) {
    JsonDocument r;
    if (!deserializeJson(r, out)) readAlarms(r.as<JsonVariantConst>());
  }
}

static void ring(const Alarm& a) {
  lastRung = {std::string(a.id.c_str()), a.at};
  wake();
  LOG("[alarm] ringing %s\n", a.id.c_str());
  // Short rising melody, then the spoken text (with weather) from the server, then beeps until a button.
  M5.Speaker.setVolume(volume(VOL_RING));
  const int mel[] = {1568, 1760, 2093, 2349};
  for (int t : mel) { M5.Speaker.tone(t, 150); delay(180); }
  JsonDocument j;
  j["a"] = "alarm";
  j["id"] = a.id;
  j["do"] = "ring";
  String out;
  String text = a.text.length() ? a.text : String(a.type == 'b' ? tx->alarm : tx->reminder);
  if (postJson(j, out) == 200) {
    JsonDocument r;
    if (!deserializeJson(r, out)) {
      text = (const char*)(r["t"] | text.c_str());
      if (r["speak"]["id"].is<const char*>())
        playAudio((const char*)r["speak"]["id"], r["speak"]["bt"] | 0, alarmLabel(a), text);
    }
  }
  auto& d = M5.Display;
  {
    DisplayLock l;
    d.fillScreen(C_BG);
  }
  topBar(alarmLabel(a), C_ALARM);
  kot::Klatka k;
  drawCharacter(k);
  d.setFont(&fonts::Font2);
  drawWrapped(text, textX(), 26, d.width() - textX() - 4, 5, 16, TFT_WHITE);
  bottomHint(tx->ringStop);
  M5.Speaker.setVolume(volume(VOL_RING));
  const uint32_t limit = a.type == 'b' ? 10UL * 60 * 1000 : 60UL * 1000;
  uint32_t t0 = millis();
  const char* what = "stop";
  bool answered = false;
  while (millis() - t0 < limit) {
    M5.update();
    if (M5.BtnA.wasPressed()) { answered = true; break; }
    if (M5.BtnB.wasPressed()) { what = "snooze"; answered = true; break; }
    if ((millis() - t0) % 1500 < 20) M5.Speaker.tone(2600, 120);
    delay(10);
  }
  M5.Speaker.setVolume(volume(VOL_TONES));
  alarmAction(a.id, answered ? what : "stop");
  drawMain();
}

static void checkAlarms() {
  if (!fAlarms) return;
  uint32_t now = nowEpoch();
  for (auto& a : alarms) {
    if (logic::alarmDue(now, a.at, std::string(a.id.c_str()), lastRung)) {
      Alarm copy = a;
      ring(copy);
      return;
    }
  }
}

// ---------- setup / loop ----------
void setup() {
  Serial.begin(115200);
  auto cfg = M5.config();
  cfg.fallback_board = m5::board_t::board_M5StickS3;
  cfg.internal_mic = true;
  cfg.internal_spk = true;
  M5.begin(cfg);
  {
    auto sc = M5.Speaker.config();
    sc.magnification = 8;
    M5.Speaker.config(sc);
  }
  setCpuFrequencyMhz(80);
  M5.Display.setRotation(1);
  M5.Display.setBrightness(BRIGHT_FULL);
  M5.Speaker.setVolume(volume(VOL_TONES));
  M5.BtnA.setHoldThresh(500);
  M5.BtnB.setHoldThresh(500);
  displayMutex = xSemaphoreCreateMutex();
  loadConfig();
  lastActivityMs = millis();
  drawMain();
  if (configured) {
    poll();
    drawMain();
  }
  LOG("[start] agent-pilot ready\n");
}

void loop() {
  serialCommands();
  M5.update();
  const uint32_t now = millis();
  const bool pressed = M5.BtnA.wasPressed() || M5.BtnB.wasPressed();

  // A press on a dark screen only wakes it (except holding A for the dictaphone).
  if (pressed && screen == logic::Screen::Off) {
    wake();
    drawMain();
    while (M5.BtnA.isPressed() || M5.BtnB.isPressed()) {
      M5.update();
      if (M5.BtnA.wasHold()) { recordNote(); return; }
      if (M5.BtnB.wasHold()) { recordCommand(); return; }
      delay(10);
    }
    M5.update();
    return;
  }
  if (pressed) wake();

  if (configured) {
    if (M5.BtnB.wasHold()) {
      recordCommand();
    } else if (M5.BtnA.wasHold()) {
      recordNote();
    } else if (M5.BtnA.wasClicked()) {
      if (page > 0) {
        if (confirmDelete) { confirmDelete = false; }
        else { page = logic::nextPage(page, fAlarms ? alarms.size() : 0); }
        drawMain();
      } else if (reply.id.length()) {
        playReply();
      } else if (event.id.length()) {
        dismissEvent();
      } else {
        flashUntil = 0;
        page = logic::nextPage(page, fAlarms ? alarms.size() : 0);
        drawMain();
      }
    } else if (M5.BtnB.wasClicked()) {
      if (page > 0 && page <= (int)alarms.size()) {
        if (confirmDelete) {
          confirmDelete = false;
          alarmAction(alarms[page - 1].id, "delete");
          page = 0;
        } else {
          confirmDelete = true;
        }
        drawMain();
      } else {
        flashUntil = 0;
        poll();
        drawMain();
      }
    }

    // Poll the server.
    const bool waiting = commandPending && now - lastCommandMs < WAIT_WINDOW_MS;
    if (millis() - lastPollMs > logic::pollMs(waiting || waitingJobs > 0, now - lastCommandMs,
                                              screen != logic::Screen::Off)) {
      String oldReply = reply.id, oldEvent = event.id, oldErr = lastError;
      size_t oldAlarms = alarms.size();
      poll();
      bool changed = reply.id != oldReply || event.id != oldEvent || lastError != oldErr || alarms.size() != oldAlarms;
      if (reply.id.length() && reply.id != announcedReply) {
        announcedReply = reply.id;
        LOG("[reply] %s ready (%u B)\n", reply.id.c_str(), (unsigned)reply.bytes);
        wake();
        beepReply();
        drawMain();
        if (fVoice && reply.bytes && commandPending && millis() - lastCommandMs < AUTOPLAY_WINDOW_MS) playReply();
      } else if (event.id.length() && event.id != announcedEvent) {
        announcedEvent = event.id;
        LOG("[event] %s: %d beep(s)\n", event.kind.c_str(), logic::beepsFor(std::string(event.kind.c_str())));
        wake();
        drawMain();
        beep(logic::beepsFor(std::string(event.kind.c_str())));
      } else if (changed && page == 0 && screen != logic::Screen::Off) {
        drawMain();
      }
    }
    checkAlarms();
    if (flashUntil && millis() > flashUntil) {
      flashUntil = 0;
      drawMain();
    }
  }

  // Idle character animation (blinking) on the main page.
  if (page == 0 && screen != logic::Screen::Off && character != 'n' && configured && !flashUntil &&
      !event.id.length() && !reply.id.length()) {
    static uint32_t sig = 0;
    kot::Klatka k;
    k.stan = commandPending ? kot::Stan::Mysli : kot::Stan::Spoczynek;
    k.ms = millis();
    uint32_t p = kot::podpis(k);
    if (p != sig) { sig = p; drawCharacter(k); }
  }
  setScreen(logic::screenState(millis() - lastActivityMs));
  delay(screen == logic::Screen::Off ? 40 : 15);
}
