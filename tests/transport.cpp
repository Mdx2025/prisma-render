// Absolute optical controls: neither the hardware nor the CPU image defines truth.
#include "../studio/photo.hpp"
#include <cassert>
#include <cmath>
#include <iostream>

using namespace workbench;

// A symmetric air/soap/air layer also has a scalar finesse form. Evaluate
// that in double precision instead of duplicating the production complex
// amplitudes. This checks three channels, not a full-spectrum colour match.
void checkSoap() {
  double worst = 0;
  for (double cosine : {1., .9, .65, .4, .15}) {
    constexpr double ior = 1.335;
    const double c = std::sqrt(1 - (1 - cosine * cosine) / (ior * ior));
    for (int thickness : {1, 16, 50, 80, 120, 210, 340, 470, 650, 930}) {
      const auto reflected = openpbr::eval_thin_film(float(cosine), 1, float(ior), 1,
                                                      float(thickness), false, {});
      auto compare = [&](double nm, float value) {
        const double sinPhase = std::sin(2 * std::acos(-1.) * thickness * ior * c / nm);
        auto power = [&](double a, double b) {
          const double r = (a - b) / (a + b);
          const double x = 2 * r * sinPhase / (1 - r * r);
          return x * x / (1 + x * x);
        };
        const double expected = .5 * (power(cosine, ior * c) + power(ior * cosine, c));
        assert(std::isfinite(value) && value >= 0 && value <= 1);
        worst = std::max(worst, std::abs(value - expected));
      };
      compare(610, reflected.x);
      compare(540, reflected.y);
      compare(460, reflected.z);
    }
  }
  assert(worst < 2.e-5);
  std::cout << "PASS soap film: 10 thicknesses × 5 angles × 3 wavelengths, max error " << worst
            << '\n';
}

int main() {
  checkSoap();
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
