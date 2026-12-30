#pragma once
#include "transport.hpp"

// A nonreactive, temperature-driven plume. Temperature is an artist control
// (0 = ambient, 1 = source), not a chemical model or a temperature in K.
namespace prisma::dynamics {
class Plume {
  int nx, ny, nz;
  Transport dye, energy;
  std::vector<V> flow;
  int index(int x, int y, int z) const { return (z * ny + y) * nx + x; }
  static void check(bool ok) {
    if (!ok)
      throw std::invalid_argument("invalid plume configuration");
  }

public:
  Plume(int x, int y, int z) : nx(x), ny(y), nz(z), dye(x, y, z), energy(x, y, z),
                               flow(x * y * z) {}
  void source(int x, int y, int z, double density, double warmth) {
    check(warmth >= 0 && warmth <= 1);
    dye.add(x, y, z, density);
    energy.add(x, y, z, density * warmth);
  }
  double mass() const { return dye.total(); }
  double heat() const { return energy.total(); }
  V centroid() const { return dye.centroid(); }
  // Both quantities read the same velocity before either field is updated.
  // No pressure solve: rise is a prescribed buoyant drift in cells/second.
  template <class Wind>
  double advance(float dt, Wind wind, float rise, float cooling, bool open = true) {
    check(dt > 0 && dt <= 1 && rise >= 0 && rise <= 1000 && cooling >= 0 && cooling <= 100);
    for (int k = 0; k < nz; ++k)
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) {
          double density = dye.at(i, j, k);
          if (!density)
            continue;
          float temperature = float(energy.at(i, j, k) / density);
          V v = wind(i, j, k) + V(0, rise * sat(temperature), 0);
          check(dot(v, v) <= 1.e8f);
          flow[index(i, j, k)] = v;
        }
    auto field = [&](int x, int y, int z) { return flow[index(x, y, z)]; };
    double lost = dye.advect(dt, field, open);
    energy.advect(dt, field, open);
    energy.scale(exp(-double(dt) * cooling));
    return lost;
  }

  // Front-to-back Beer-Lambert compositing. Caller supplies an already
  // clipped ray segment in grid coordinates and linear background radiance.
  V radiance(V from, V to, int steps, V background, float extinction, float emission) const {
    return integrate(from, to, steps, background, extinction, emission, [](V p) { return p; });
  }
  template <class Detail>
  V integrate(V from, V to, int steps, V background, float extinction, float emission,
              Detail coordinate) const {
    check(steps > 0 && steps <= 8192 && extinction >= 0 && extinction <= 100 &&
          emission >= 0 && emission <= 100 && dot(from, from) < 1.e12f && dot(to, to) < 1.e12f);
    V delta = (to - from) / float(steps);
    float tauStep = extinction * length(delta), trans = 1;
    V light;
    for (int i = 0; i < steps && trans > 1.e-5f; ++i) {
      V q = coordinate(from + delta * (i + .5f));
      double density = dye.sample(q);
      if (density < 1.e-9)
        continue;
      float theta = sat(float(energy.sample(q) / density));
      float a = -expm1f(-tauStep * float(density));
      // Single directional key. Sample along its path to get self-shadow
      // rather than lighting all depths with the same screen-space fade.
      float shadow = 0;
      for (int k = 1; k <= 6; ++k)
        shadow += float(dye.sample(q + V(-1.4f, 1.8f, 1) * k));
      V smoke = V(.43f, .52f, .65f) * (.085f + .72f * expf(-2.4f * extinction * shadow));
      float hot = ease(.20f, .74f, theta) * ease(.005f, .22f, float(density));
      V glow = V(1, .03f + .69f * theta * sq(theta), .004f + .27f * p5(theta)) * (hot * emission);
      light += (smoke + glow) * (trans * a);
      trans *= 1 - a;
    }
    return light + background * trans;
  }
};
} // namespace prisma::dynamics
