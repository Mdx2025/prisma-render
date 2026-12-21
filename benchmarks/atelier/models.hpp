#pragma once
#include <prisma/mesh.hpp>

namespace atelier {
using namespace prisma;
enum Part { Bottle, Cavity, LiquidTop, Collar, Cap, Band, Dark, Rose, Light, LensBall };

// A contour goes from the underside up to the shoulder. The last two
// entries are the radial and vertical components of its shading normal.
struct Section {
  float y, x, z, corner, radial, vertical;
};

inline void shell(Mesh &m, Part id, const std::vector<Section> &profile, int quarter = 24,
                  int flutes = 0, float relief = 0) {
  int start = int(m.points.size()), n = 4 * quarter;
  for (const auto &row : profile) {
    for (int i = 0; i < n; ++i) {
      int side = i / quarter;
      bool circle = row.x == row.corner && row.z == row.corner;
      float fraction = float(i % quarter) / (circle ? quarter : quarter - 1);
      float a = (side + fraction) * pi * .5f;
      float c = cosf(a), s = sinf(a);
      float x = (side == 1 || side == 2 ? -1 : 1) * (row.x - row.corner);
      float z = (side >= 2 ? -1 : 1) * (row.z - row.corner);
      float radius = row.corner, slope = 0;
      if (flutes) {
        radius += relief * cosf(a * flutes);
        slope = -relief * flutes * sinf(a * flutes) / radius;
      }
      V p{x + radius * c, row.y, z + radius * s};
      V normal = unit({row.radial * (c + slope * s), row.vertical, row.radial * (s - slope * c)});
      m.put({p, normal, p, V(float(id))});
    }
  }
  Kind kind = id <= LiquidTop ? Crystal : Solid;
  int last = start + (int(profile.size()) - 1) * n;
  for (int j = start; j < last; j += n)
    for (int i = 0; i < n; ++i) {
      int k = (i + 1) % n;
      m.quad(j + i, j + i + n, j + k + n, j + k, kind);
    }
  auto cap = [&](int base, int sign) {
    V p{0, m.points[base].p.y, 0};
    int center = m.put({p, V(0, sign, 0), p, V(float(id))});
    for (int i = 0; i < n; ++i)
      m.face(center, base + i, base + (i + n - sign) % n, kind);
  };
  if (id != LiquidTop)
    cap(start, -1);
  cap(last, 1);
}

inline void cylinder(Mesh &m, Part id, float y, float height, float r, float edge, int ribs = 0) {
  std::vector<Section> rows;
  for (int end : {0, 1})
    for (int j = 0; j <= 5; ++j) {
      float a = (end - 1 + j / 5.f) * pi * .5f;
      float radius = r - edge * (1 - cosf(a));
      float level = y + end * height + edge * (1 - 2 * end + sinf(a));
      rows.push_back({level, radius, radius, radius, cosf(a), sinf(a)});
    }
  shell(m, id, rows, ribs ? 2 * ribs : 32, ribs, .0013f);
}

inline std::vector<Section> bottleProfile(float inset, float base, float shoulder) {
  std::vector<Section> rows;
  for (int end : {0, 1}) {
    float bevel = end ? .165f : .082f;
    for (int i = 0; i <= 9; ++i) {
      float a = (end - 1 + i / 9.f) * pi * .5f;
      float d = inset + bevel * (1 - cosf(a));
      rows.push_back({(end ? shoulder - bevel : base + bevel) + bevel * sinf(a), 1.05f - d,
                      .56f - d, .31f - d, cosf(a), sinf(a)});
    }
  }
  return rows;
}

inline Mesh perfume() {
  Mesh m;
  shell(m, Bottle, bottleProfile(0, 0, 2.14f));
  shell(m, Cavity, bottleProfile(.092f, .235f, 2.035f));
  // A separate, upward-facing interface with a small meniscus at the wall.
  shell(m, LiquidTop,
        {{1.835f, .958f, .468f, .218f, -.8f, .6f},
         {1.817f, .949f, .459f, .209f, -.25f, 1},
         {1.815f, .936f, .446f, .196f, 0, 1}});
  cylinder(m, Collar, 2.14f, .115f, .296f, .012f);
  cylinder(m, Dark, 2.255f, .03f, .274f, .003f);
  cylinder(m, Band, 2.285f, .067f, .425f, .009f);
  cylinder(m, Cap, 2.352f, .586f, .422f, .022f, 76);
  cylinder(m, Band, 2.938f, .031f, .416f, .008f);
  cylinder(m, Dark, 2.969f, .016f, .388f, .006f);
  return m;
}

inline Mesh rings() {
  Mesh m;
  constexpr int around = 192, sides = 56;
  for (auto id : {Rose, Dark, Light}) {
    int start = int(m.points.size());
    int t = int(id) - int(Rose);
    float tilt = .38f + t * .2f;
    auto rotate = Basis::euler(tilt, .21f, rad(-19));
    V center{-.17f * t, 1.48f + .77f * t, 0};
    for (int i = 0; i < around; ++i)
      for (int j = 0; j < sides; ++j) {
        float a = tau * i / around, b = tau * j / sides;
        V dir{cosf(a), 0, sinf(a)};
        V normal = dir * cosf(b) + V(0, sinf(b), 0);
        V p = dir * 1.03f + normal * .223f;
        m.put({center + rotate(p), rotate(normal), p, V(float(id))});
      }
    for (int i = 0; i < around; ++i)
      for (int j = 0; j < sides; ++j) {
        int a = start + i * sides, b = start + (i + 1) % around * sides;
        int k = (j + 1) % sides;
        m.quad(a + j, a + k, b + k, b + j, Solid);
      }
  }
  return m;
}

inline Mesh sphere() {
  Mesh m;
  std::vector<Section> rows;
  for (int j = 1; j < 128; ++j) {
    float a = pi * (j / 128.f - .5f), r = 1.29f * cosf(a);
    rows.push_back({1.48f + 1.29f * sinf(a), r, r, r, cosf(a), sinf(a)});
  }
  shell(m, LensBall, rows, 48);
  return m;
}
} // namespace atelier
