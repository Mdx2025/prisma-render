#pragma once
#include "sculpt.hpp"

namespace prisma::dynamics {
// Reduced surface model, not a volumetric Maxwell solver. The damped
// Swift-Hohenberg instability selects a wavelength; a localized field drives
// the instability and the mean height is constrained at every step.
class MagneticSurface {
  int n;
  float width, pitch, strength, damping;
  std::vector<float> envelope, perturbation, height, speed, pressure, kick;
  int at(int x, int z) const { return std::clamp(z, 0, n - 1) * n + std::clamp(x, 0, n - 1); }
  float lap(const std::vector<float> &v, int x, int z) const {
    return v[at(x - 1, z)] + v[at(x + 1, z)] + v[at(x, z - 1)] + v[at(x, z + 1)] - 4 * v[at(x, z)];
  }

public:
  MagneticSurface(int resolution, float span, float wavelength, float field, float drag, V center,
                  float radius)
      : n(resolution), width(span), pitch(wavelength), strength(field), damping(drag) {
    sculpt::check(n >= 16 && n <= 512 && width >= 1 && width <= 10000 &&
                      pitch >= 4 * width / (n - 1) && pitch <= width && strength >= 0 &&
                      strength <= 2 && damping >= .01f && damping <= 1 && radius >= .1f &&
                      radius <= width * 2 && dot(center, center) < 1.e10f,
                  "invalid magnetic surface");
    for (int z = 0; z < n; ++z)
      for (int x = 0; x < n; ++x) {
        const V p = V(x, 0, z) * (width / (n - 1)) - V(width / 2, 0, width / 2);
        envelope.push_back(bell(length(p - center) / radius));
        // Seed three wave vectors 120 degrees apart, plus weak disorder.
        // The field, restoring forces and damping then evolve these freely.
        float a = tau * p.x / pitch, b = tau * p.z / pitch;
        perturbation.push_back(.008f + .013f * (cosf(a) + 2 * cosf(.5f * a) * cosf(.8660254f * b)) +
                               .005f * (u01(hash32(at(x, z))) - .5f));
      }
    height.resize(n * n);
    speed.resize(n * n);
    pressure.resize(n * n);
    kick.resize(n * n);
  }
  void advance() {
    const float k2 = sq(tau * width / ((n - 1) * pitch));
    // Apply (L + k^2)^2 as two five-point passes, with no-flux edges.
    for (int z = 0; z < n; ++z)
      for (int x = 0; x < n; ++x) {
        int i = z * n + x;
        pressure[i] = lap(height, x, z) + k2 * height[i];
      }
    double mean = 0;
    for (int z = 0; z < n; ++z)
      for (int x = 0; x < n; ++x) {
        int i = z * n + x;
        float h = height[i], b = strength * envelope[i];
        float restoring = lap(pressure, x, z) + k2 * pressure[i];
        // Small fixed inhomogeneities seed the onset without frame noise.
        float drive = b * perturbation[i];
        kick[i] = drive + (b - .5f) * h + h * h * (.62f - h) - restoring;
        mean += kick[i];
      }
    for (int i = 0; i < n * n; ++i) {
      speed[i] = (1 - damping) * speed[i] + .14f * (kick[i] - float(mean / kick.size()));
      height[i] += .14f * speed[i];
      sculpt::check(abs(height[i]) < 8, "unstable magnetic surface");
    }
  }
  // Optional tensor cubic reconstruction. The simulation advances its
  // original grid; shading detail does not affect time integration.
  Mesh mesh(int refine = 1) const {
    sculpt::check(refine >= 1 && refine <= 4, "invalid field refinement");
    int side = (n - 1) * refine + 1;
    auto cubic = [](float a, float b, float c, float d, float u) {
      float ab = (c - a) * .5f, cd = (d - b) * .5f;
      return b + u * (ab + u * (3 * (c - b) - 2 * ab - cd + u * (2 * (b - c) + ab + cd)));
    };
    auto sample = [&](int x, int z) {
      const int i = x / refine, j = z / refine;
      if (refine == 1)
        return height[at(i, j)];
      auto row = [&](int k) {
        return cubic(height[at(i - 1, k)], height[at(i, k)], height[at(i + 1, k)],
                     height[at(i + 2, k)], float(x % refine) / refine);
      };
      return cubic(row(j - 1), row(j), row(j + 1), row(j + 2), float(z % refine) / refine);
    };
    Mesh m;
    m.points.reserve(side * side);
    m.faces.reserve(2 * (side - 1) * (side - 1));
    for (int z = 0; z < side; ++z)
      for (int x = 0; x < side; ++x) {
        int i = z * side + x;
        m.put(V{width * (float(x) / (side - 1) - .5f), sample(x, z) * .43f * pitch,
                width * (float(z) / (side - 1) - .5f)});
        if (x && z)
          m.quad(i - side - 1, i - 1, i, i - side, Solid);
      }
    sculpt::normals(m);
    return m;
  }
};
} // namespace prisma::dynamics
