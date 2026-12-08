// Cat character: ginger cat with a cream muzzle, drawn with primitives (no bitmaps).
// No Arduino dependency: the same code draws into an M5GFX sprite on the device and into a buffer
// on a computer. Logic (amplitude -> mouth, blinking) is tested with `pio test -e native`.
// Shared helpers (Klatka = frame, Stan = state, blinking, tail swing) are reused by dog.h.
#pragma once
#include <stdint.h>
#include <stdlib.h>

#include <math.h>

namespace kot {

enum class Stan { Spoczynek, Slucha, Mysli, Mowi };

struct Klatka {
  Stan stan = Stan::Spoczynek;
  uint32_t ms = 0;        // czas od początku stanu (animacja ogona, kropek, mrugania)
  uint8_t pyszczek = 0;   // 0 = zamknięty .. MAX_PYSZCZEK = szeroko otwarty (Mowi)
  uint8_t poziom = 0;     // głośność mikrofonu 0..4 (Slucha: fale dźwięku przy uchu)
};

static const uint8_t MAX_PYSZCZEK = 4;

// ---------- logika ----------

// Średnia wartość bezwzględna próbek w oknie (~50 ms). Szybsze niż RMS, do pyszczka wystarcza.
inline int amplituda(const int16_t* p, size_t n) {
  if (!p || n == 0) return 0;
  uint32_t s = 0;
  for (size_t i = 0; i < n; i++) s += (uint32_t)abs((int)p[i]);
  return (int)(s / n);
}

// Amplituda okna -> otwarcie pyszczka 0..4. Progi pod WAV z serwera (say + wzmocnij: średnio -8 dBFS RMS,
// szczyt -1 dBFS). Zmierzone 03.12 na 5,7 s mowy, okna 50 ms: przerwy ~50, kwantyle 20/30/50/70/90% =
// 2400/7400/10200/12200/14100 -> progi dzielą mowę mniej więcej na równe części. Cisza = zamknięty.
inline uint8_t otwarciePyszczka(int amp) {
  static const int progi[MAX_PYSZCZEK] = {1500, 6000, 9500, 12500};
  uint8_t o = 0;
  while (o < MAX_PYSZCZEK && amp >= progi[o]) o++;
  return o;
}

// Mikrofon StickS3 przy nagrywaniu -> ile fal przy uszach (1..3).
inline uint8_t poziomMikrofonu(int amp) { return amp >= 3000 ? 3 : amp >= 1000 ? 2 : 1; }

// Wygładzenie między klatkami: otwiera się od razu, zamyka najwyżej o 1 stopień na klatkę
// (pyszczek nie "trzaska" przy krótkich przerwach między głoskami).
inline uint8_t wygladzPyszczek(uint8_t poprzedni, uint8_t nowy) {
  if (nowy >= poprzedni) return nowy;
  return poprzedni - 1;
}

// Mruganie: co ~3,7 s oczy zamknięte na 150 ms; co trzecie mrugnięcie podwójne.
inline bool oczyZamkniete(uint32_t ms, uint32_t okres = 3700, uint32_t dl = 150) {
  uint32_t nr = ms / okres, faza = ms % okres;
  if (faza < dl) return true;
  if (nr % 3 == 2 && faza >= 2 * dl && faza < 3 * dl) return true;
  return false;
}

// Ile kropek "myślenia" (1..3), zmiana co 350 ms.
inline int kropkiMyslenia(uint32_t ms) { return 1 + (int)((ms / 350) % 3); }

// Wychylenie ogona -1..1 (sinus). Spoczynek wolno, myślenie szybciej.
inline float ogon(const Klatka& k) {
  if (k.stan == Stan::Spoczynek) return 0.35f;
  float okres = k.stan == Stan::Mysli ? 900.0f : 1600.0f;
  return sinf((float)(k.ms % (uint32_t)okres) / okres * 6.2831853f);
}

// Podpis klatki: zmienia się tylko, gdy obraz się zmienia (pilot nie przerysowuje bez potrzeby).
inline uint32_t podpis(const Klatka& k) {
  uint32_t p = (uint32_t)k.stan * 1000000u + (oczyZamkniete(k.ms) ? 1 : 0) + k.pyszczek * 2u + k.poziom * 20u;
  if (k.stan == Stan::Mysli) p += kropkiMyslenia(k.ms) * 100u + (uint32_t)((ogon(k) + 1.0f) * 8.0f) * 1000u;
  if (k.stan != Stan::Spoczynek && k.stan != Stan::Mysli) p += (uint32_t)((ogon(k) + 1.0f) * 6.0f) * 1000u;
  return p;
}

// ---------- kolory (RGB565) ----------
constexpr uint16_t rgb(uint8_t r, uint8_t g, uint8_t b) {
  return (uint16_t)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3));
}
static const uint16_t FUTRO = rgb(240, 150, 60);
static const uint16_t PASKI = rgb(190, 95, 30);
static const uint16_t KREM = rgb(255, 230, 190);
static const uint16_t UCHO_W = rgb(250, 160, 170);
static const uint16_t OKO = rgb(120, 220, 90);
static const uint16_t ZRENICA = rgb(10, 20, 10);
static const uint16_t BIALY = rgb(255, 255, 255);
static const uint16_t NOS = rgb(240, 100, 130);
static const uint16_t PASZCZA = rgb(110, 20, 30);
static const uint16_t JEZYK = rgb(250, 120, 140);
static const uint16_t WASY = rgb(200, 200, 200);
static const uint16_t FALA = rgb(120, 200, 255);
static const uint16_t KROPKA = rgb(230, 230, 230);

// ---------- rysowanie ----------
// G = cokolwiek z metodami M5GFX: fillRect, fillCircle, fillEllipse, fillTriangle, drawLine.
// Projekt w siatce 64x64, skalowany do (w, h) z zachowaniem proporcji, wyśrodkowany.
template <typename G>
void rysuj(G& g, int w, int h, const Klatka& k) {
  const float f = (w < h ? w : h) / 64.0f;
  const float ox = (w - 64.0f * f) / 2, oy = (h - 64.0f * f) / 2;
  auto X = [&](float v) { return (int)lroundf(ox + v * f); };
  auto Y = [&](float v) { return (int)lroundf(oy + v * f); };
  auto R = [&](float v) { int r = (int)lroundf(v * f); return r < 1 ? 1 : r; };
  auto linia = [&](float x0, float y0, float x1, float y1, uint16_t c) { g.drawLine(X(x0), Y(y0), X(x1), Y(y1), c); };
  auto gruba = [&](float x0, float y0, float x1, float y1, uint16_t c) {
    linia(x0, y0, x1, y1, c);
    if (f >= 0.8f) linia(x0, y0 + 0.9f, x1, y1 + 0.9f, c);
  };

  const bool slucha = k.stan == Stan::Slucha;
  const bool mysli = k.stan == Stan::Mysli;
  const float cx = 30, cy = 38;  // środek głowy (z prawej zostaje miejsce na ogon i kropki)

  // Ogon zza głowy: łańcuch kółek, koniec się kołysze.
  {
    float wych = ogon(k);
    for (int i = 0; i <= 9; i++) {
      float t = i / 9.0f;
      float x = 46 + 10 * t + wych * 7 * t * t;
      float y = 60 - 26 * t + fabsf(wych) * 3 * t * t;
      g.fillCircle(X(x), Y(y), R(3.2f - 0.6f * t), i >= 8 ? PASKI : FUTRO);
    }
  }

  // Uszy: przy słuchaniu wyższe i postawione pionowo.
  const float uT = slucha ? -3 : 0;      // przesunięcie czubka w górę
  const float uX = slucha ? 3 : 0;       // czubek bliżej środka (pionowo)
  g.fillTriangle(X(cx - 21), Y(cy - 6), X(cx - 15 + uX), Y(cy - 29 + uT), X(cx - 4), Y(cy - 15), FUTRO);
  g.fillTriangle(X(cx + 21), Y(cy - 6), X(cx + 15 - uX), Y(cy - 29 + uT), X(cx + 4), Y(cy - 15), FUTRO);
  g.fillTriangle(X(cx - 17), Y(cy - 9), X(cx - 14 + uX), Y(cy - 24 + uT), X(cx - 8), Y(cy - 14), UCHO_W);
  g.fillTriangle(X(cx + 17), Y(cy - 9), X(cx + 14 - uX), Y(cy - 24 + uT), X(cx + 8), Y(cy - 14), UCHO_W);

  // Głowa.
  g.fillEllipse(X(cx), Y(cy), R(23), R(19), FUTRO);
  // Paski na czole.
  gruba(cx, cy - 18, cx, cy - 12, PASKI);
  gruba(cx - 6, cy - 17, cx - 5, cy - 12, PASKI);
  gruba(cx + 6, cy - 17, cx + 5, cy - 12, PASKI);
  // Paski na policzkach.
  gruba(cx - 23, cy + 1, cx - 17, cy + 2, PASKI);
  gruba(cx + 23, cy + 1, cx + 17, cy + 2, PASKI);

  // Pyszczek (kremowy).
  g.fillEllipse(X(cx), Y(cy + 9), R(11), R(8), KREM);

  // Oczy.
  const float ex = 9, ey = cy - 3;
  bool zamkniete = oczyZamkniete(k.ms);
  if (zamkniete) {
    for (int s = -1; s <= 1; s += 2) {
      float x = cx + s * ex;
      gruba(x - 5, ey, x - 2, ey + 1.5f, ZRENICA);
      gruba(x - 2, ey + 1.5f, x + 2, ey + 1.5f, ZRENICA);
      gruba(x + 2, ey + 1.5f, x + 5, ey, ZRENICA);
    }
  } else {
    // myśli: patrzy w górę w prawo (na kropki); słucha: szerokie źrenice
    float px = mysli ? 2.2f : 0, py = mysli ? -2.5f : 0;
    float zr = slucha ? 2.8f : 1.7f;
    for (int s = -1; s <= 1; s += 2) {
      float x = cx + s * ex;
      g.fillEllipse(X(x), Y(ey), R(5.5f), R(6.5f), OKO);
      g.fillEllipse(X(x + px), Y(ey + py), R(zr), R(4.8f), ZRENICA);
      g.fillCircle(X(x + px + 1.6f), Y(ey + py - 2.2f), R(1.1f), BIALY);
    }
  }

  // Nos.
  g.fillTriangle(X(cx - 3.5f), Y(cy + 4), X(cx + 3.5f), Y(cy + 4), X(cx), Y(cy + 7.5f), NOS);

  // Usta.
  uint8_t o = k.stan == Stan::Mowi ? k.pyszczek : 0;
  if (o == 0) {
    linia(cx, cy + 7.5f, cx, cy + 9, ZRENICA);
    gruba(cx, cy + 9, cx - 4, cy + 11, ZRENICA);
    gruba(cx, cy + 9, cx + 4, cy + 11, ZRENICA);
  } else {
    float ry = 1.3f + 1.5f * o, rx = 2.6f + 0.9f * o;
    float my = cy + 9 + ry;
    linia(cx, cy + 7.5f, cx, cy + 9, ZRENICA);
    g.fillEllipse(X(cx), Y(my), R(rx), R(ry), PASZCZA);
    if (o >= 2) g.fillEllipse(X(cx), Y(my + ry * 0.55f), R(rx * 0.65f), R(ry * 0.4f), JEZYK);
  }

  // Wąsy.
  for (int s = -1; s <= 1; s += 2) {
    linia(cx + s * 12, cy + 7, cx + s * 27, cy + 3, WASY);
    linia(cx + s * 12, cy + 9, cx + s * 28, cy + 9, WASY);
    linia(cx + s * 12, cy + 11, cx + s * 26, cy + 15, WASY);
  }

  // Słucha: fale dźwięku przy uszach (tyle łuków, ile głośności, zawsze co najmniej 1).
  if (slucha) {
    int ile = k.poziom < 1 ? 1 : (k.poziom > 3 ? 3 : k.poziom);
    for (int i = 0; i < ile; i++) {
      float d = 4.0f * i;
      for (int s = -1; s <= 1; s += 2) {
        float x = cx + s * (25 + d);
        linia(x, cy - 24 - d * 0.4f, x + s * 2.5f, cy - 19, FALA);
        linia(x + s * 2.5f, cy - 19, x, cy - 14 + d * 0.4f, FALA);
      }
    }
  }

  // Myśli: kropki nad prawym uchem.
  if (mysli) {
    int n = kropkiMyslenia(k.ms);
    for (int i = 0; i < n; i++) g.fillCircle(X(50 + i * 5.5f), Y(6 - i * 1.0f), R(1.6f + 0.4f * i), KROPKA);
  }
}

}  // namespace kot
