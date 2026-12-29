#pragma once
#include "geometry.hpp"

namespace prisma::geometry {
// One reusable mesh of closed, tapered branchlets. Y is measured from
// the foot of the trunk. The crown and bark can be assigned separate inks.
// Increasing detail adds small growth without moving the primary branches.
inline Mesh spruce(float height, int seed, int detailLevel) {
  detail::require(height >= 50 && height <= 100000 && seed >= 0 && seed < 65536 &&
                  detailLevel >= 1 && detailLevel <= 3);
  Mesh m;
  size_t count = 0;
  auto grow = [&](V a, V b, float width, float flat) {
    const V d = unit(b - a), u = perp(d), v = cross(d, u);
    const V centre = a * .62f + b * .38f;
    int base = m.put({a, -d});
    m.put({b, d});
    m.put({centre + u * width, u});
    m.put({centre + v * (flat * width), v});
    m.put({centre - u * width, -u});
    m.put({centre - v * (flat * width), -v});
    for (int k = 0; k < 4; ++k) {
      const int i = base + 2 + k, j = base + 2 + (k + 1) % 4;
      m.face(base, j, i, Solid);
      m.face(base + 1, i, j, Solid);
    }
    count += 8;
  };
  const V up{0, 1, 0};
  for (int i = 0; i < 124; ++i) {
    uint32_t state = hash32(uint32_t(i) + 124u * uint32_t(seed));
    auto draw = [&]() {
      state = hash32(state + 0x9e3779b9u);
      return float(state >> 8) / 16777216.f;
    };
    const float t = (i + .85f * draw()) / 124.f;
    const float angle = i * 2.3999632f + .6f * draw();
    const V radial{cosf(angle), 0, sinf(angle)}, side = cross(up, radial);
    const float reach = height * (.014f + (.122f + .078f * draw()) * powf(1 - t, .71f));
    const V root = up * (height * (.14f + .85f * t));
    const V tip = root + (radial + up * (.48f * t + .24f * draw() - .26f)) * reach;
    const V elbow = (root + tip) * .5f - up * (reach * .105f);
    const float fat = detailLevel == 1 ? .112f : .058f;
    grow(root, elbow, reach * fat, .55f);
    grow(elbow, tip, reach * fat, .6f);
    for (int j = 0; j < 10; ++j) {
      const float q = .08f + j * .088f;
      const float sign = j % 2 == 0 ? -1.f : 1.f;
      const V anchor =
          q < .5f ? root + (elbow - root) * (2 * q) : elbow + (tip - elbow) * (2 * q - 1);
      const V spray =
          (side * sign + radial * (.41f + draw() * .55f) + up * (.32f + draw() * .65f)) *
          (reach * (.24f - .16f * q));
      const V end = anchor + spray;
      grow(anchor, end, reach * (detailLevel < 3 ? .082f : .052f), .57f);
      if (detailLevel > 1) {
        // A separate hash keeps the coarse silhouette stable across LODs.
        uint32_t foliage = hash32(state ^ 0xa35e5249u);
        for (int k = 0; k < (detailLevel == 2 ? 3 : 9); ++k) {
          foliage = hash32(foliage + 179u);
          const float s = float(foliage >> 8) / 16777216.f;
          const V p = anchor + spray * (.15f + .74f * s);
          const V shoot =
              up * (.4f + .7f * s) + side * (.35f * sign) + radial * (k % 2 ? -.33f : .75f);
          grow(p, p + shoot * (reach * (.125f + .05f * s)), reach * .039f, .49f);
        }
      }
    }
  }
  return detail::finish(std::move(m), count);
}
} // namespace prisma::geometry
