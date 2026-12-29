#pragma once
#include "portrait.hpp"

namespace prisma::portrait {
// A view-independent globe and pair of articulated lid patches. X runs left
// to right, Y up, Z toward the viewer. The orbit may be turned independently
// of the gaze. Distances use the same units as the supplied radius.
struct Orbit {
  V center;
  float radius, turnAngle;
  // The canthi meet at both ends; the upper lid covers most of a blink.
  static float margin(float u, bool upper, float blink) {
    float shape = 1 - u * u;
    return .045f * u + shape * mix(upper ? .39f : -.265f, -.155f, blink);
  }
  Root surface(float u, bool upper, float blink, float t) const {
    float a = u * 1.27f;
    float b = mix(margin(u, upper, blink), upper ? 1.55f : -1.55f, t);
    V n = turn({sinf(a), cosf(a) * sinf(b), cosf(a) * cosf(b)}, turnAngle);
    return {center + n * (radius * (1.031f + .044f * sinf(pi * t))), n};
  }
  void append(Mesh &mesh, float blink, V eyeTag, V lidTag) const {
    if (!(blink >= 0 && blink <= 1 && radius > 0) ||
        !std::isfinite(radius + dot(center, center) + turnAngle))
      throw std::invalid_argument("invalid orbit or blink");
    constexpr int cols = 96, latitudes = 64, rows = 28;
    int base = int(mesh.points.size());
    for (int y = 0; y <= latitudes; ++y) {
      float a = mix(.001f, pi - .001f, float(y) / latitudes);
      for (int x = 0; x < cols; ++x) {
        V n = turn({0, cosf(a), sinf(a)}, tau * x / cols);
        mesh.put({center + n * radius, n, n, eyeTag});
      }
    }
    mesh.rings(base, cols, latitudes + 1, Solid);
    for (bool upper : {false, true}) {
      for (int j = 0; j <= rows; ++j)
        for (int i = 0; i <= cols; ++i) {
          float u = float(i) * 2 / cols - 1, t = float(j) / rows;
          auto v = surface(u, upper, blink, t);
          int q = mesh.put({v.p, v.n, {u, t, float(upper)}, lidTag});
          if (j && i) {
            int a = q - cols - 2;
            if (upper)
              mesh.quad(a, a + 1, q, q - 1, Solid);
            else
              mesh.quad(a, q - 1, q, a + 1, Solid);
          }
        }
    }
  }
};
} // namespace prisma::portrait
