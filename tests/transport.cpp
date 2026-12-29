// Absolute optical controls: neither the hardware nor the CPU image defines truth.
#include "../studio/photo.hpp"
#include <cassert>
#include <iostream>

using namespace workbench;

int main() {
  const Ray axis{{0, 0, -2}, {0, 0, 1}};
  Haze h;
  h.box = {{-1, -1, -1}, {1, 1, 1}};
  h.puffs.push_back({V(0), 1, .75f});
  assert(std::abs(h.optical(axis, 1, 3) - 1) < 1e-6f);
  assert(std::abs(h.transmit(axis, 4) - expf(-1)) < 1e-6f);
  assert(std::abs(h.event(axis, 1, 3, .5f) - 2) < 3e-6f);
  // Off-axis chords, a clip, overlap and an independent uniform medium.
  assert(h.transmit({{1, 0, -2}, axis.d}, 4) == 1);
  assert(h.transmit({{.5f, 0, -2}, axis.d}, .75f) == 1);
  h.density = .1f;
  h.puffs.push_back({V(0), .5f, .375f});
  assert(std::abs(h.optical(axis, 1, 3) - 1.45f) < 1e-6f);
  for (int j = 0; j < 20; ++j) {
    Ray r{{0, .05f * j, -2}, axis.d};
    float goal = h.optical(r, 1, 3);
    for (int i = 1; i < 32; ++i) {
      const float depth = i * goal / 32;
      float t = h.event(r, 1, 3, depth);
      assert(t >= 1 && t <= 3 && std::abs(h.optical(r, 1, t) - depth) < 4e-6f);
    }
  }
  // A matched mixture: 50% uniform reflected hemisphere, 50% guided
  // cone. Quadrature over equal solid angles must integrate to one.
  GuideCone cone{{0, 1, 0}, .125f};
  double total = 0;
  constexpr int n = 16384;
  for (int i = 0; i < n; ++i) {
    float u = (i + .5f) / n;
    total += cone.density({sqrtf(1 - u * u), u, 0}, 1 / tau) * tau / n;
    V d = cone.sample(u, .3f);
    assert(std::abs(d.y - (1 - cone.spread * u)) < 2e-6f);
  }
  assert(std::abs(total - 1) < 1e-6);
  std::cout << "PASS analytic volume chords, inverse optical depth and caustic mixture PDF\n";
}
