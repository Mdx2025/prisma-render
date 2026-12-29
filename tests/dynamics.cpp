#include <prisma/dynamics.hpp>
#include <prisma/field.hpp>
#include <prisma/pressure.hpp>
#include <prisma/hull.hpp>
#include <cassert>
#include <map>
#include <iostream>
using namespace prisma;

static void closed(const Mesh &mesh) {
  assert(!mesh.faces.empty());
  std::map<std::pair<int, int>, int> edges;
  float volume = 0;
  for (auto f : mesh.faces) {
    for (auto e : {std::pair{f.a, f.b}, std::pair{f.b, f.c}, std::pair{f.c, f.a}})
      edges[e]++;
    volume += dot(mesh.points[f.a].p, cross(mesh.points[f.b].p, mesh.points[f.c].p)) / 6;
  }
  assert(volume > 0);
  for (auto [e, n] : edges) {
    auto reverse = std::pair{e.second, e.first};
    assert(n == 1 && edges.at(reverse) == 1);
  }
  for (auto &v : mesh.points)
    assert(abs(length(v.n) - 1) < 1e-4f);
}

template <class F> static void rejects(F f) {
  bool ok = false;
  try {
    f();
  } catch (const std::invalid_argument &) {
    ok = true;
  }
  assert(ok);
}

static void silhouettes() {
  sculpt::Silhouette ring{{"111111", "110011", "100001", "100001", "110011", "111111"}};
  auto depths = ring.inflate();
  sculpt::Silhouette wide{{std::string(405, '1'), std::string(405, '1')}};
  assert(wide.inflate().size() == 810);
  sculpt::Silhouette square{{"1111", "1111", "1111", "1111"}};
  closed(sculpt::visualHull({42, 35, 40}, square, square, 40, false, ring));
  rejects([&] { sculpt::visualHull({42, 35, 40}, square, {}, 40, false, ring); });
  assert(depths.size() == 36 && depths[0] > 0 && depths[15] == 0);
  for (int i = 0; i < 36; ++i)
    assert(depths[i] == depths[35 - i] && depths[i] <= 1);
  closed(sculpt::visualHull({50, 55, 18}, ring, {}, 36, true));
  closed(sculpt::visualHull({50, 55, 18}, ring, {}, 36));
  rejects([&] { sculpt::visualHull({50, 55, 18}, ring, ring, 36, true); });
  rejects([] { sculpt::Silhouette{{"01", "111"}}.inflate(); });
  rejects([] { sculpt::Silhouette{{"00", "00"}}.inflate(); });
  // An ambiguous face requires the tetrahedral fallback. Reuse of edge
  // slots must never join different layers or create uncapped seams.
  sculpt::Grid lattice({V(-4), V(4)}, 16, 1);
  lattice.sample([](V v) {
    if (max({abs(v.x), abs(v.y), abs(v.z)}) >= 3)
      return 1.f;
    return sinf(3 * v.x) * sinf(3 * v.y) + .03f;
  });
  closed(lattice.surface());
}

int main() {
  using namespace dynamics;
  silhouettes();
  // An unconstrained translation must scale with the actual tick.
  for (float first : {1.f / 60, 1.f / 120, 1.f / 240}) {
    Membrane flying(1, 10, 1, .8f, 0, V(120, 0, 0));
    float x = 0, speed = 120;
    for (float dt : {first, 1.f / 90, first}) {
      flying.advance(dt, V(), -100, {});
      speed *= powf(.982f, 120 * dt);
      x += speed * dt;
      auto pose = flying.mesh();
      float center = 0;
      for (const auto &v : pose.points)
        center += v.p.x;
      assert(abs(center / pose.points.size() - x) < .0001f);
    }
  }
  Membrane balloon(3, 30, 1.15f, .35f, .7f);
  assert(abs(balloon.volumeRatio() - .125f) < 1e-5f);
  for (int i = 0; i < 120; ++i)
    balloon.advance(1.f / 120, V(), -55, {});
  closed(balloon.mesh());
  assert(abs(balloon.volumeRatio() - 1.15f) < .002f);
  for (int i = 0; i < 120; ++i)
    balloon.advance(1.f / 120, V(0,-950,0), -55, {});
  closed(balloon.mesh());
  assert(abs(balloon.volumeRatio() - 1.15f) < .025f);
  for (auto &v : balloon.mesh().points)
    assert(v.p.y >= -55);
  Cloth folded(8, 8, 70, 70, 0, 1);
  folded.p.back() = folded.p.front();
  folded.separate(.5f);
  assert(length(folded.p.front() - folded.p.back()) >= .499f);
  std::cout << "closed membrane, volume ratio after landing: " << balloon.volumeRatio() << '\n';
  MagneticSurface pool(64, 100, 12, 1.5f, .16f, {}, 30);
  MagneticSurface control(64, 100, 12, 0, .16f, {}, 30);
  for (int t = 0; t < 180; ++t) {
    pool.advance();
    control.advance();
  }
  double mean = 0;
  float peak = 0;
  auto film = pool.mesh();
  assert(film.faces.size() == 63 * 63 * 2);
  auto detailed = pool.mesh(2);
  assert(detailed.faces.size() == film.faces.size() * 4);
  for (int y = 0; y < 64; ++y)
    for (int x = 0; x < 64; ++x)
      assert(detailed.points[2 * y * 127 + 2 * x].p.y == film.points[y * 64 + x].p.y);
  rejects([&] { pool.mesh(0); });
  for (auto &v : film.points) {
    mean += v.p.y;
    peak = max(peak, v.p.y);
    assert(v.n.y > 0);
  }
  assert(abs(mean / film.points.size()) < 1.e-4 && peak > .5f);
  for (auto &v : control.mesh().points)
    assert(v.p.y == 0);
  rejects([] { MagneticSurface bad(16, 100, 1, 1, .1f, {}, 20); });
  Cloth sail(14, 12, 90, 70, 1, 1);
  for (int i = 0; i < 20; ++i)
    sail.advance(1.f / 120, {0, -9810, 0}, -100, {}, {0, 0, 400}, .25f);
  assert(sail.p.back().z > 5);
  rejects([&] { sail.advance(.01f, {}, -100, {}, {}, 2); });
  auto shell = sculpt::sculpt({{{}, V(20)}, {{}, V(10), true}}, 1, 36);
  closed(shell);
  auto joined = sculpt::sculpt({{{}, V(20, 16, 22)}, {{24, 0, 0}, V(15)}}, 4, 42);
  closed(joined);
  Cloth sheet(18, 16, 90, 90, 0, 1);
  Cloth skirt(28, 16, 42, 50, 2, 1.7);
  auto fixed = skirt.p;
  for (int i = 0; i < 25; i++) {
    sheet.advance(1.f / 120, V(0, -9810, 0), -32, {{{0, -30, 0}, 21}});
    skirt.advance(1.f / 120, V(800, -9810, 0), -80, {});
  }
  for (auto p : sheet.p)
    assert(p.y >= -32 && length(p - V(0, -30, 0)) >= 20.999f);
  for (int i = 0; i < 28; i++)
    assert(length(skirt.p[i] - fixed[i]) == 0);
  assert(length(skirt.p.back() - fixed.back()) > .2f);
  assert(sheet.mesh().faces.size() == 17 * 15 * 2 && skirt.mesh().faces.size() == 28 * 15 * 2);
  Liquid block(5, 5, V(0));
  rejects([&] { block.thermal(18, 31, -1, 39, 96, 6, 10); });
  block.thermal(18, 31, 12, 40, 85, 6, 10);
  auto original = block.p;
  auto heat = [&]() { block.advance(1.f / 120, {0, -9810, 0}, -12.5f, 42, {}, .85f); };
  heat();
  for (size_t i = 0; i < original.size(); ++i)
    assert(block.fraction(i) == 0 && length(block.p[i] - original[i]) == 0);
  for (int i = 1; i < 18; ++i)
    heat();
  assert(block.fraction(0) > .95f && block.fraction(20) < .5f);
  for (int i = 0; i < 90; ++i)
    heat();
  assert(block.fraction(20) == 1 && block.p[20].y < original[20].y);
  std::cout << "PASS anchored solid, latent heat, bottom-first melting and viscous collapse\n";
  Liquid water(5, 5, {0, -40, 0});
  closed(water.mesh(40));
  auto syrup = water;
  rejects([&] { syrup.advance(.01f, {}, -10, 50, {}, -1); });
  for (int i = 0; i < 18; ++i)
    syrup.advance(1.f / 120, V(0, -9810, 0), -48, 45, {}, .95f);
  rejects([&] { water.advance(0, V(), -10, 5, {}); });
  rejects([&] { water.advance(.01f, V(), -10, -5, {}); });
  for (int i = 0; i < 18; i++)
    water.advance(1.f / 120, V(0, -9810, 0), -48, 45, {});
  for (auto p : water.p)
    assert(p.y >= -45.5f && abs(p.x) <= 45 && abs(p.z) <= 45);
  assert(water.p.size() == 125);
  assert(length(water.p[0] - syrup.p[0]) > .001f);
  auto surface = water.mesh(48);
  std::cout << "sculpt, cloth, liquid: " << surface.faces.size() << " fluid faces\n";
}
