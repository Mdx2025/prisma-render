// Processor-independent, deterministic validation inputs. No performance claims.
#include "../studio/develop.hpp"
#include <bit>
#include <cstdint>
#include <cstdio>
#include <stdexcept>
using namespace workbench;

#ifdef PRISMA_HAS_FILTER8
static uint32_t state = 862901;
static float pick() {
  state = state * 1664525u + 1013904223u;
  return float(state >> 8) * 0x1p-24f;
}
static V reference(const Develop &d, const std::vector<V> &in, int x, int y, int step) {
  const int i = y * d.w + x;
  const auto &a = d.guides[i];
  float total = 1;
  V sum = in[i];
  for (int v = -2; v <= 2; ++v) {
    for (int u = -2; u <= 2; ++u) {
      const int j = (y + v * step) * d.w + x + u * step;
      const auto &b = d.guides[j];
      if (i == j || a.object != b.object)
        continue;
      const float normal = sat(dot(a.normal, b.normal));
      const float z = abs(a.distance - b.distance) / (.005f + .018f * a.distance * step);
      const float sigma =
          (a.variance + b.variance) * 3.f / step + sq(.002f + .014f * photo::luma(in[i]));
      V delta = in[i] - in[j];
      const float weight = expf(-.55f * (u * u + v * v) - 12 * (1 - normal) - sq(z) -
                                dot(delta, delta) / (3 * sigma));
      total += weight;
      sum += in[j] * weight;
    }
  }
  return sum / total;
}
int main() {
  int patterns = 0;
  size_t channels = 0, surrounding = 0;
  for (int step : {1, 2, 4}) {
    const int pad = 2 * step;
    for (int n : {1,  7,   8,   9,   15,  16,  17,  31,  32,   63,   88,   95,  96,
                  97, 103, 104, 111, 191, 192, 193, 641, 1904, 1916, 1919, 1920}) {
      for (int extra : {1, 2, 5, 17}) {
        const int w = n + 2 * pad, h = extra + 2 * pad;
        Develop d(w, h);
        std::vector<V> in(w * h), out(w * h, {-1, -2, -3});
        for (int i = 0; i < w * h; ++i) {
          auto &g = d.guides[i];
          g.normal = {.2f * pick(), .2f * pick(), .85f + .15f * pick()};
          g.object = (i / 67) % 4 == 0 ? -1 : int(pick() * 2);
          g.distance = g.object < 0 ? 1e20f : .95f + .1f * pick();
          g.variance = (i % 5 == 0) ? 0 : .07f * pick();
          in[i] = (i % 13) ? V{pick(), pick(), pick()} : V{0, 0, 0};
        }
        for (int y = pad; y < h - pad; ++y) {
          for (int x = pad; w - pad - x >= 8;) {
            const int count = std::min(Develop::block, (w - pad - x) / 8 * 8);
            d.stripe(in, out, x, y, count, step);
            x += count;
          }
        }
        for (int y = 0; y < h; ++y)
          for (int x = 0; x < w; ++x) {
            const bool active = (x >= pad && x < pad + (n / 8) * 8 && y >= pad && y < h - pad);
            const V value = active ? reference(d, in, x, y, step) : V{-1, -2, -3};
            for (int i = 0; i < 3; ++i) {
              if (std::bit_cast<uint32_t>(value[i]) != std::bit_cast<uint32_t>(out[y * w + x][i]))
                throw std::runtime_error("changed floating point result or overwritten sentinel");
            }
            if (active)
              channels += 3;
            else
              surrounding += 3;
          }
        ++patterns;
      }
    }
  }
  std::printf("PASS %d stripe configurations, %zu bitwise channel comparisons, %zu unchanged guard "
              "channels\n",
              patterns, channels, surrounding);
}

#else
int main() { std::puts("SKIP: no AVX2 filter in this build"); }
#endif
