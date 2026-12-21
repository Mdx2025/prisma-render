#pragma once
#include <prisma/studio.hpp>

namespace trefoil {
using namespace prisma;
inline V curve(float t) {
  return {sinf(t) + 2 * sinf(2 * t), cosf(t) - 2 * cosf(2 * t), -sinf(3 * t)};
}

inline Mesh knot() {
  constexpr int rings = 256, sides = 48;
  constexpr float radius = .56f;
  Mesh mesh;
  for (int i = 0; i < rings; ++i) {
    float t = tau * i / rings;
    V center = curve(t);
    V tangent = unit(curve(t + .001f) - curve(t - .001f));
    // This curve never points along Z, so the frame closes without a twist.
    V u = unit(cross(tangent, {0, 0, 1})), v = cross(tangent, u);
    for (int j = 0; j < sides; ++j) {
      float a = tau * j / sides;
      V normal = u * cosf(a) + v * sinf(a);
      V p = center + normal * radius;
      mesh.put({p, normal, p});
    }
  }
  for (int i = 0; i < rings; ++i) {
    int row = i * sides, next = (i + 1) % rings * sides;
    for (int j = 0; j < sides; ++j) {
      int k = (j + 1) % sides;
      mesh.quad(row + j, row + k, next + k, next + j, Solid);
    }
  }
  return mesh;
}

inline Finish glaze(const Vertex &v, Kind) {
  Finish mat;
  mat.base = mix(V(.012f, .036f, .19f), V(.02f, .52f, .62f), ease(-2.4f, 2.5f, v.local.y));
  mat.rough = .19f;
  return mat;
}

inline void light(Studio &studio) {
  studio.ambient = {.12f, .12f, .22f};
  studio.lights.emplace_back(V(-5, 6, 5), V(), V(1), 5, 2, 85, 1.3f, -.4f);
  studio.lights.emplace_back(V(5, 1, 1), V(), V(.65f, .87f, 1), 1, 6, 23, 2, .3f);
  studio.lights.emplace_back(V(-2, 2, -5), V(), V(1, .55f, .22f), 5, 1, 72, 3, .5f);
  studio.lights.emplace_back(V(1, -5, 1), V(), V(.28f, .55f, 1), 4, 1, 18, 2, -.2f);
}

inline Basis pose(int i, int frames) { return Basis::euler(rad(-8), tau * i / frames, rad(12)); }
inline constexpr V background{.004f, .007f, .018f};
inline constexpr float span = 8;
} // namespace trefoil
