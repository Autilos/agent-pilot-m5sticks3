#include <unity.h>

#include "dog.h"
#include "logic.h"

using namespace logic;

void setUp() {}
void tearDown() {}

void test_wav_roundtrip() {
  uint8_t buf[44 + 32];
  wavHeader(buf, 16, 16000);
  uint32_t rate = 0;
  size_t off = 0, bytes = 0;
  TEST_ASSERT_TRUE(parseWav(buf, sizeof buf, rate, off, bytes));
  TEST_ASSERT_EQUAL_UINT32(16000, rate);
  TEST_ASSERT_EQUAL(44, (int)off);
  TEST_ASSERT_EQUAL(32, (int)bytes);
  TEST_ASSERT_FALSE(parseWav(buf, 40, rate, off, bytes));
}

void test_config_validation() {
  Config c;
  std::string why;
  TEST_ASSERT_FALSE(validConfig(c, why));
  TEST_ASSERT_EQUAL_STRING("ssid", why.c_str());
  c.ssid = "Home";
  c.host = "mac.local";
  c.token = "short";
  TEST_ASSERT_FALSE(validConfig(c, why));
  TEST_ASSERT_EQUAL_STRING("token", why.c_str());
  c.token = std::string(32, 'x');
  TEST_ASSERT_TRUE(validConfig(c, why));
  c.host = "http://mac.local";
  TEST_ASSERT_FALSE(validConfig(c, why));
  c.host = "192.168.1.5";
  c.port = 70000;
  TEST_ASSERT_FALSE(validConfig(c, why));
}

void test_vps_url_config() {
  Config c;
  std::string why;
  c.ssid = "Phone";
  c.token = std::string(32, 'x');
  c.url = "https://pilot-1-2-3-4.sslip.io";
  TEST_ASSERT_TRUE(validConfig(c, why));  // no host needed in VPS mode
  c.url = "https://example.com:8443/pilot/";
  TEST_ASSERT_TRUE(validConfig(c, why));
  const char* bad[] = {"http://example.com", "https://", "https://a b", "https://x.com/?t=1", "https://u@x.com"};
  for (const char* b : bad) {
    c.url = b;
    TEST_ASSERT_FALSE(validConfig(c, why));
    TEST_ASSERT_EQUAL_STRING("url", why.c_str());
  }
  c.url = "https://x.com/" + std::string(120, 'a');
  TEST_ASSERT_FALSE(validConfig(c, why));
  TEST_ASSERT_EQUAL_STRING("https://x.com/pilot/status", joinUrl("https://x.com/pilot/", "/status").c_str());
  TEST_ASSERT_EQUAL_STRING("https://x.com/status", joinUrl("https://x.com", "/status").c_str());
}

void test_alarm_due_once() {
  AlarmSeen last;
  TEST_ASSERT_FALSE(alarmDue(0, 100, "a", last));        // clock unknown
  TEST_ASSERT_FALSE(alarmDue(99, 100, "a", last));       // not yet
  TEST_ASSERT_TRUE(alarmDue(100, 100, "a", last));
  last = {"a", 100};
  TEST_ASSERT_FALSE(alarmDue(130, 100, "a", last));      // already rung
  TEST_ASSERT_TRUE(alarmDue(700, 640, "a", last));       // snoozed: new time rings again
  TEST_ASSERT_FALSE(alarmDue(100 + 1801, 100, "b", last));  // too late (device was off)
}

void test_poll_and_screen() {
  TEST_ASSERT_EQUAL_UINT32(1500, pollMs(true, 10000, true));
  TEST_ASSERT_EQUAL_UINT32(5000, pollMs(true, 90000, false));
  TEST_ASSERT_EQUAL_UINT32(20000, pollMs(false, 0, false));
  TEST_ASSERT_TRUE(screenState(0) == Screen::Full);
  TEST_ASSERT_TRUE(screenState(20000) == Screen::Dim);
  TEST_ASSERT_TRUE(screenState(50000) == Screen::Off);
}

void test_wrap_and_pages() {
  auto w = [](const std::string& s) { return (int)s.size() * 6; };
  auto lines = wrap("one two three four", 50, w);
  TEST_ASSERT_EQUAL(3, (int)lines.size());  // 8 chars per line
  TEST_ASSERT_EQUAL_STRING("one two", lines[0].c_str());
  TEST_ASSERT_EQUAL_STRING("four", lines[2].c_str());
  TEST_ASSERT_EQUAL(1, nextPage(0, 2));
  TEST_ASSERT_EQUAL(0, nextPage(2, 2));
  TEST_ASSERT_EQUAL(0, nextPage(0, 0));
  TEST_ASSERT_EQUAL(2, beepsFor("attention"));
  TEST_ASSERT_EQUAL(1, beepsFor("done"));
  TEST_ASSERT_EQUAL_STRING("1:05", minSec(65).c_str());
  TEST_ASSERT_EQUAL(0, firstLine(100, 10000, 3, 5));
  TEST_ASSERT_EQUAL(2, firstLine(10000, 10000, 7, 5));
}

// Counting canvas: the dog drawing must stay inside its box in every state.
struct Canvas {
  int w, h, out = 0, calls = 0;
  void chk(int x, int y) { calls++; if (x < -6 || y < -6 || x > w + 6 || y > h + 6) out++; }  // waves may be clipped a little
  void fillRect(int x, int y, int, int, uint16_t) { chk(x, y); }
  void fillCircle(int x, int y, int, uint16_t) { chk(x, y); }
  void fillEllipse(int x, int y, int, int, uint16_t) { chk(x, y); }
  void fillTriangle(int x0, int y0, int x1, int y1, int x2, int y2, uint16_t) { chk(x0, y0); chk(x1, y1); chk(x2, y2); }
  void drawLine(int x0, int y0, int x1, int y1, uint16_t) { chk(x0, y0); chk(x1, y1); }
};

void test_characters_draw_inside_box() {
  for (int st = 0; st < 4; st++) {
    for (uint32_t ms = 0; ms < 4000; ms += 370) {
      Canvas c{60, 60};
      kot::Klatka k;
      k.stan = (kot::Stan)st;
      k.ms = ms;
      k.pyszczek = (uint8_t)(ms / 370 % 5);
      k.poziom = 3;
      dog::draw(c, 60, 60, k);
      TEST_ASSERT_TRUE(c.calls > 20);
      TEST_ASSERT_EQUAL(0, c.out);
      Canvas cat{60, 60};
      kot::rysuj(cat, 60, 60, k);
      TEST_ASSERT_EQUAL(0, cat.out);
    }
  }
}

void test_jingle_bells() {
  auto song = jingleBells();
  TEST_ASSERT_EQUAL(51, (int)song.size());  // 11 + 15 + 11 + 14 notes
  // 4 lines x 4 bars x 8 eighths = 128 eighths
  TEST_ASSERT_EQUAL_UINT32(128 * 150, songMs(song, 150));
  TEST_ASSERT_EQUAL_UINT16(523, song.back().hz);  // ends on C
  TEST_ASSERT_EQUAL(-3, bobOffset(0, 300));
  TEST_ASSERT_EQUAL(3, bobOffset(300, 300));
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_wav_roundtrip);
  RUN_TEST(test_config_validation);
  RUN_TEST(test_vps_url_config);
  RUN_TEST(test_alarm_due_once);
  RUN_TEST(test_poll_and_screen);
  RUN_TEST(test_wrap_and_pages);
  RUN_TEST(test_characters_draw_inside_box);
  RUN_TEST(test_jingle_bells);
  return UNITY_END();
}
