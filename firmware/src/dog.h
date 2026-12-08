// Dog character: brown dog with floppy ears and a white muzzle, same style and states as the cat
// (cat.h): primitives on a 64x64 grid, idle / listening / thinking / talking, blinking, wagging tail.
// No Arduino dependency (drawable into any M5GFX-like canvas).
#pragma once
#include "cat.h"

namespace dog {

using kot::Klatka;
using kot::Stan;
using kot::rgb;

static const uint16_t FUR = rgb(170, 110, 60);
static const uint16_t EAR = rgb(110, 65, 35);
static const uint16_t MUZZLE = rgb(250, 240, 225);
static const uint16_t EYE = rgb(70, 40, 20);
static const uint16_t PUPIL = rgb(10, 10, 10);
static const uint16_t WHITE = rgb(255, 255, 255);
static const uint16_t NOSE = rgb(30, 25, 25);
static const uint16_t MOUTH = rgb(110, 20, 30);
static const uint16_t TONGUE = rgb(250, 120, 140);
static const uint16_t WAVE = rgb(120, 200, 255);
static const uint16_t DOT = rgb(230, 230, 230);
static const uint16_t SPOT = rgb(140, 85, 45);

template <typename G>
void draw(G& g, int w, int h, const Klatka& k) {
  const float f = (w < h ? w : h) / 64.0f;
  const float ox = (w - 64.0f * f) / 2, oy = (h - 64.0f * f) / 2;
  auto X = [&](float v) { return (int)lroundf(ox + v * f); };
  auto Y = [&](float v) { return (int)lroundf(oy + v * f); };
  auto R = [&](float v) { int r = (int)lroundf(v * f); return r < 1 ? 1 : r; };
  auto line = [&](float x0, float y0, float x1, float y1, uint16_t c) { g.drawLine(X(x0), Y(y0), X(x1), Y(y1), c); };
  auto thick = [&](float x0, float y0, float x1, float y1, uint16_t c) {
    line(x0, y0, x1, y1, c);
    if (f >= 0.8f) line(x0, y0 + 0.9f, x1, y1 + 0.9f, c);
  };

  const bool listening = k.stan == Stan::Slucha;
  const bool thinking = k.stan == Stan::Mysli;
  const float cx = 30, cy = 37;

  // Tail behind the head: a short chain of circles that wags (faster than the cat's).
  {
    float sw = kot::ogon(k);
    for (int i = 0; i <= 7; i++) {
      float t = i / 7.0f;
      float x = 46 + 8 * t + sw * 6 * t * t;
      float y = 58 - 20 * t;
      g.fillCircle(X(x), Y(y), R(3.0f - 0.8f * t), FUR);
    }
  }

  // Floppy ears: hang down at the sides; when listening they lift up and outwards.
  const float lift = listening ? -9 : 0;
  for (int s = -1; s <= 1; s += 2) {
    g.fillEllipse(X(cx + s * 20), Y(cy - 2 + lift * 0.6f), R(6.5f), R(listening ? 10 : 13), EAR);
  }

  // Head.
  g.fillEllipse(X(cx), Y(cy), R(20), R(19), FUR);
  // Patch over the right eye.
  g.fillEllipse(X(cx + 8), Y(cy - 5), R(7), R(6.5f), SPOT);
  // Muzzle.
  g.fillEllipse(X(cx), Y(cy + 9), R(12), R(8.5f), MUZZLE);

  // Eyes.
  const float ex = 8, ey = cy - 4;
  if (kot::oczyZamkniete(k.ms)) {
    for (int s = -1; s <= 1; s += 2) {
      float x = cx + s * ex;
      thick(x - 4, ey, x, ey + 1.5f, PUPIL);
      thick(x, ey + 1.5f, x + 4, ey, PUPIL);
    }
  } else {
    float px = thinking ? 1.8f : 0, py = thinking ? -2.2f : 0;
    float pr = listening ? 3.4f : 2.8f;
    for (int s = -1; s <= 1; s += 2) {
      float x = cx + s * ex;
      g.fillCircle(X(x), Y(ey), R(4.6f), WHITE);
      g.fillCircle(X(x + px), Y(ey + py), R(pr), EYE);
      g.fillCircle(X(x + px), Y(ey + py), R(pr * 0.55f), PUPIL);
      g.fillCircle(X(x + px + 1.3f), Y(ey + py - 1.6f), R(1.0f), WHITE);
    }
  }

  // Big nose.
  g.fillEllipse(X(cx), Y(cy + 4.5f), R(4.2f), R(3.0f), NOSE);
  g.fillCircle(X(cx - 1.4f), Y(cy + 3.6f), R(0.8f), WHITE);

  // Mouth: closed = small "w"; talking = open mouth with a tongue.
  uint8_t o = k.stan == Stan::Mowi ? k.pyszczek : 0;
  line(cx, cy + 7.5f, cx, cy + 9.5f, PUPIL);
  if (o == 0) {
    thick(cx, cy + 9.5f, cx - 4, cy + 11.5f, PUPIL);
    thick(cx, cy + 9.5f, cx + 4, cy + 11.5f, PUPIL);
    if (k.stan == Stan::Spoczynek) g.fillEllipse(X(cx + 1.5f), Y(cy + 14), R(2.2f), R(2.6f), TONGUE);  // happy pant
  } else {
    float ry = 1.4f + 1.5f * o, rx = 3.0f + 0.9f * o;
    float my = cy + 9.5f + ry;
    g.fillEllipse(X(cx), Y(my), R(rx), R(ry), MOUTH);
    g.fillEllipse(X(cx), Y(my + ry * 0.5f), R(rx * 0.7f), R(ry * 0.5f), TONGUE);
  }

  // Listening: sound waves next to the lifted ears.
  if (listening) {
    int n = k.poziom < 1 ? 1 : (k.poziom > 3 ? 3 : k.poziom);
    for (int i = 0; i < n; i++) {
      float d = 4.0f * i;
      for (int s = -1; s <= 1; s += 2) {
        float x = cx + s * (25 + d);
        line(x, cy - 22 - d * 0.4f, x + s * 2.5f, cy - 17, WAVE);
        line(x + s * 2.5f, cy - 17, x, cy - 12 + d * 0.4f, WAVE);
      }
    }
  }

  // Thinking: dots above the right ear.
  if (thinking) {
    int n = kot::kropkiMyslenia(k.ms);
    for (int i = 0; i < n; i++) g.fillCircle(X(50 + i * 5.5f), Y(6 - i * 1.0f), R(1.6f + 0.4f * i), DOT);
  }
}

}  // namespace dog
