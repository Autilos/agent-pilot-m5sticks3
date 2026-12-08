// Preview of the characters on a computer: the same src/cat.h and src/dog.h as on the device, drawn into an
// RGB565 buffer -> PPM (scaled up). Usage: tools/characters_png.sh [output dir]
#include <stdio.h>
#include <string>
#include <vector>

#include "../src/dog.h"

struct Canvas {
  int w, h;
  std::vector<uint16_t> px;
  Canvas(int w_, int h_, uint16_t tlo = 0) : w(w_), h(h_), px(w_ * h_, tlo) {}
  void drawPixel(int x, int y, uint16_t c) { if (x >= 0 && y >= 0 && x < w && y < h) px[y * w + x] = c; }
  void fillRect(int x, int y, int ww, int hh, uint16_t c) {
    for (int j = y; j < y + hh; j++) for (int i = x; i < x + ww; i++) drawPixel(i, j, c);
  }
  void fillCircle(int x, int y, int r, uint16_t c) {
    for (int j = -r; j <= r; j++) for (int i = -r; i <= r; i++) if (i * i + j * j <= r * r + r) drawPixel(x + i, y + j, c);
  }
  void fillEllipse(int x, int y, int rx, int ry, uint16_t c) {
    for (int j = -ry; j <= ry; j++)
      for (int i = -rx; i <= rx; i++)
        if ((double)i * i / ((double)rx * rx) + (double)j * j / ((double)ry * ry) <= 1.0 + 1.0 / (rx + ry)) drawPixel(x + i, y + j, c);
  }
  void fillTriangle(int x0, int y0, int x1, int y1, int x2, int y2, uint16_t c) {
    int mnx = std::min({x0, x1, x2}), mxx = std::max({x0, x1, x2}), mny = std::min({y0, y1, y2}), mxy = std::max({y0, y1, y2});
    auto e = [](int ax, int ay, int bx, int by, int px_, int py_) { return (bx - ax) * (py_ - ay) - (by - ay) * (px_ - ax); };
    for (int y = mny; y <= mxy; y++)
      for (int x = mnx; x <= mxx; x++) {
        int a = e(x0, y0, x1, y1, x, y), b = e(x1, y1, x2, y2, x, y), d = e(x2, y2, x0, y0, x, y);
        if ((a >= 0 && b >= 0 && d >= 0) || (a <= 0 && b <= 0 && d <= 0)) drawPixel(x, y, c);
      }
  }
  void drawLine(int x0, int y0, int x1, int y1, uint16_t c) {
    int dx = abs(x1 - x0), sx = x0 < x1 ? 1 : -1, dy = -abs(y1 - y0), sy = y0 < y1 ? 1 : -1, err = dx + dy;
    for (;;) {
      drawPixel(x0, y0, c);
      if (x0 == x1 && y0 == y1) break;
      int e2 = 2 * err;
      if (e2 >= dy) { err += dy; x0 += sx; }
      if (e2 <= dx) { err += dx; y0 += sy; }
    }
  }
};

static void save(const Canvas& p, int scale, const std::string& file) {
  FILE* f = fopen(file.c_str(), "wb");
  fprintf(f, "P6\n%d %d\n255\n", p.w * scale, p.h * scale);
  for (int y = 0; y < p.h * scale; y++)
    for (int x = 0; x < p.w * scale; x++) {
      uint16_t c = p.px[(y / scale) * p.w + x / scale];
      unsigned char rgb[3] = {(unsigned char)(((c >> 11) & 31) * 255 / 31), (unsigned char)(((c >> 5) & 63) * 255 / 63),
                              (unsigned char)((c & 31) * 255 / 31)};
      fwrite(rgb, 1, 3, f);
    }
  fclose(f);
}

int main(int argc, char** argv) {
  std::string dir = argc > 1 ? argv[1] : ".";
  using kot::Klatka;
  using kot::Stan;
  auto K = [](Stan s, uint32_t ms, uint8_t m, uint8_t lvl) { Klatka k; k.stan = s; k.ms = ms; k.pyszczek = m; k.poziom = lvl; return k; };
  struct P { const char* name; Klatka k; };
  std::vector<P> frames = {{"1_idle", K(Stan::Spoczynek, 1000, 0, 0)}, {"2_listening", K(Stan::Slucha, 400, 0, 3)},
                           {"3_thinking", K(Stan::Mysli, 800, 0, 0)}, {"4_talking", K(Stan::Mowi, 1000, 3, 0)}};
  for (auto& p : frames) {
    for (int who = 0; who < 2; who++) {
      Canvas c(60, 60, 0);
      if (who) dog::draw(c, 60, 60, p.k);
      else kot::rysuj(c, 60, 60, p.k);
      save(c, 6, dir + "/" + (who ? "dog_" : "cat_") + p.name + ".ppm");
    }
  }
  return 0;
}
