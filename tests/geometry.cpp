#include <prisma/geometry.hpp>
#include <prisma/botany.hpp>
#include <cassert>
#include <iostream>
#include <map>
using namespace prisma;
using namespace prisma::geometry;

// Weld positions, not normals. Every edge must be traversed once each way.
static void solidMesh(const Mesh &m, int holes = 0) {
  std::map<std::array<float, 3>, int> index;
  std::map<std::pair<int, int>, int> edges;
  double volume = 0;
  for (auto f : m.faces) {
    auto a = m.points[f.a], b = m.points[f.b], c = m.points[f.c];
    V n = cross(b.p - a.p, c.p - a.p);
    assert(dot(n, a.n + b.n + c.n) > 0);
    volume += dot(n, a.p) / 6.;
    auto id = [&](Vertex v) {
      assert(std::abs(length(v.n) - 1) < 1.e-4f);
      return index.emplace(std::array{v.p.x, v.p.y, v.p.z}, int(index.size())).first->second;
    };
    int i = id(a), j = id(b), k = id(c);
    edges[{i, j}]++;
    edges[{j, k}]++;
    edges[{k, i}]++;
  }
  assert(volume > 0);
  for (auto [pair, count] : edges) {
    assert(count == 1 && edges.contains({pair.second, pair.first}));
  }
  assert(int(index.size()) - int(edges.size()) / 2 + int(m.faces.size()) == 2 - 2 * holes);
}
// Sweep the actual two tessellated gear boundaries in the clock benchmark.
// There is no containment (both centres are outside the other's tip circle).
static void gearClearance() {
  Mesh large = gear(32, 2.48f, 4, 7.5f, .05f, 12);
  Mesh small = gear(20, 2.48f, 4, 7.5f, .05f, 12);
  auto profile = [](const Mesh &wheel, float angle, float x) {
    std::vector<V> ring;
    // Each section starts with the four vertices of the top radial quad.
    for (size_t i = 1; i < wheel.points.size(); i += 16) {
      V p = wheel.points[i].p;
      ring.emplace_back(x + p.x * cosf(angle) + p.z * sinf(angle), 0,
                        p.z * cosf(angle) - p.x * sinf(angle));
    }
    return ring;
  };
  auto project = [](V p, V a, V b) {
    V ab = b - a;
    float u = std::clamp(dot(p - a, ab) / dot(ab, ab), 0.f, 1.f);
    return length(p - (a + ab * u));
  };
  auto orient = [](V a, V b, V c) { return cross(b - a, c - a).y; };
  float clearance = 100;
  for (int frame = 0; frame < 120; ++frame) {
    // One full pitch contains every engagement phase.
    const float phase = frame * (tau / 120.f);
    const auto a = profile(large, phase / 32, 0);
    const auto b = profile(small, (.5f * tau - phase) / 20, 52 * 1.24f);
    for (size_t i = 0; i < a.size(); ++i) {
      V u = a[i], v = a[(i + 1) % a.size()];
      if (std::max(u.x, v.x) < 36)
        continue;
      for (size_t j = 0; j < b.size(); ++j) {
        V s = b[j], t = b[(j + 1) % b.size()];
        if (std::min(s.x, t.x) > 43)
          continue;
        assert(orient(u, v, s) * orient(u, v, t) >= 0 ||
               orient(s, t, u) * orient(s, t, v) >= 0);
        clearance = std::min({clearance, project(u, s, t), project(v, s, t),
                              project(s, u, v), project(t, u, v)});
      }
    }
  }
  assert(clearance > .01f && clearance < .1f);
  std::cout << "Clock: 120 engagement phases, minimum rim gap " << clearance << " mm\n";
}
int main() {
  gearClearance();
  for (int detail = 1; detail <= 3; ++detail) {
    Mesh tree = spruce(550, 118, detail);
    assert(tree.faces.size() == 124 * 8 * (detail == 1 ? 12 : detail == 2 ? 42 : 102));
    for (const auto &f : tree.faces) {
      const auto &a = tree.points[f.a], &b = tree.points[f.b], &c = tree.points[f.c];
      assert(dot(cross(b.p - a.p, c.p - a.p), a.n + b.n + c.n) > 0);
    }
  }
  solidMesh(box({3, 4, 6}));
  solidMesh(box({4, 1, 6}, .4f, .2f));
  solidMesh(cylinder(3, 5, .1f));
  for (int teeth : {18, 20, 32, 48, 128})
    solidMesh(gear(teeth, 2.48f, 4, 7.5f, .05f, 12), 1);
  solidMesh(sphere(2));
  // Analytic primitives must not inherit the editable profile limit.
  solidMesh(torus(12, 2, 9, 513), 1);
  {
    const auto dense = sphere(49, 1024);
    assert(dense.points.size() == 511 * 1024 + 2);
    assert(dense.faces.size() == 2 * 511 * 1024);
    for (const auto &f : dense.faces) {
      const auto &a = dense.points[f.a], &b = dense.points[f.b], &c = dense.points[f.c];
      assert(dot(a.p, cross(b.p - a.p, c.p - a.p)) > 0);
    }
  }
  solidMesh(torus(4, 1), 1);
  solidMesh(sweep(std::array<V, 4>{{{0, 0, 0}, {0, 1, 0}, {1, 2, 0}, {2, 2, 1}}}, .1f));
  auto tray = drilledPlate(13, 7, 8.3f, 2, 2.9f);
  solidMesh(tray, 91);
  tray.build();
  solidMesh(mirror(tray, 2), 91);
  solidMesh(mirror(sphere(7), 1));
  for (int i = -6; i <= 6; i++)
    for (int j = -3; j <= 3; j++) {
      V p{i * 8.3f, 2, j * 8.3f};
      assert(tray.trace({p, {0, -1, 0}}).id == -1);
      assert(tray.trace({p + V(3.7f, 0, .1f), {0, -1, 0}}).id >= 0);
      assert(tray.trace({p - V(0, 2, 0), unit(V(1, 0, .03f))}).id >= 0);
    }
  auto invalid = [](auto make) {
    try {
      make();
      assert(false);
    } catch (const std::invalid_argument &) {
    }
  };
  invalid([] { checkProfile({}, false); });
  invalid([] { mirror(sphere(1), -1); });
  invalid([] { drilledPlate(1, 1, 9, 1, 1.e-20f); });
  invalid([] { drilledPlate(2, 1, 10, 2, 5); });
  invalid([] { box({1, -1, 1}); });
  invalid([] { cylinder(0, 3); });
  invalid([] { gear(14, 2, 3, 4); });
  invalid([] { gear(18, 2, 3, 18); });
  invalid([] { gear(24, 2, 3, 4, -.25f); });
  invalid([] { sphere(1, 2); });
  invalid([] { torus(1, 2); });
  invalid([] { sweep(std::array<V, 2>{}, 1); });
  invalid([] { extrude(std::array<V, 3>{}, 1); });
  invalid([] { lathe(std::array<Section, 2>{{{2, 10}, {2, 0}}}); });
  invalid([] { lathe(std::array<Section, 4>{{{2, 0}, {3, 4}, {3, 2}, {2, 6}}}); });
  // A coarse circle becomes round, corners and straight walls survive.
  auto round = curve(std::array<Section, 5>{{{0, -10}, {7.0711f, -7.0711f}, {10, 0}, {7.0711f, 7.0711f}, {0, 10}}});
  assert(round.size() > 20 && !round.front().radius && !round.back().radius);
  for (auto s : round)
    assert(abs(hypotf(s.radius, s.y) - 10) < .06f);
  std::array<Section, 4> can{{{0, 0}, {20, 0}, {20, 50}, {0, 50}}};
  assert(curve(can).size() == can.size());
  for (auto s : curve(std::array<Section, 5>{{{18, 0}, {20, 2}, {20, 98}, {18, 100}, {12, 101}}}))
    assert(s.radius < 20.02f && s.y >= 0 && s.y <= 101);
  std::array<Section, 5> cup{{{17, 0}, {19, 1}, {20, 4}, {18, 4}, {15, 2}}};
  assert(curve(cup, true).size() > 5);
  for (auto s : curve(cup, true))
    assert(s.y >= 0 && s.y <= 4);
  solidMesh(lathe(round, 64, false, true, sharpCorner));
  std::vector<V> zigzag;
  for (int i = 0; i < 512; i++)
    zigzag.push_back({float(i % 2), float(i), 0});
  assert(curve(zigzag).size() <= 512);
  solidMesh(sweep(curve(std::array<V, 3>{{{0, 0, 0}, {0, 9, 0}, {9, 9, 0}}}), 1));
  std::cout << "PASS geometry: winding, volume, welded incidence, Euler and bore rays\n";
}
