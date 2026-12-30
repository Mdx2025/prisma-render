// Closed mass ledger and the independent reconstructed surface, in mm and seconds.
#include <prisma/dynamics.hpp>
#include <iomanip>
#include <iostream>
#include <map>

using namespace prisma;
using dynamics::Pour;
using sculpt::check;

static double measure(const Mesh &m, float halfWidth) {
  // A signed tetrahedral sum means little unless each directed edge
  // occurs exactly once and has a partner in the opposite direction.
  std::map<std::pair<int, int>, int> edges;
  double v6 = 0;
  for (auto &vertex : m.points) {
    auto v = vertex.p;
    check(v.y >= 0 && abs(v.x) <= halfWidth && abs(v.z) <= halfWidth,
          "rendered skin penetrates the tank");
  }
  for (auto f : m.faces) {
    ++edges[{f.a, f.b}];
    ++edges[{f.b, f.c}];
    ++edges[{f.c, f.a}];
    v6 += dot(m.points[f.a].p, cross(m.points[f.b].p, m.points[f.c].p));
  }
  check(v6 > 0, "missing or inverted surface");
  for (auto [e, n] : edges)
    check(n == 1 && edges.at({e.second, e.first}) == 1, "open liquid surface");
  return v6 / 6;
}

int main() {
  constexpr int n = 3, layers = 96, period = 1, fps = 24;
  constexpr float pitch = 4, width = 60, floor = 0;
  constexpr double total = layers * n * n * pitch * pitch * pitch;
  auto init = [] { return Pour(n, pitch, floor, width, {-9, 72, 0}, {55, -390, 0}, layers, period); };
  auto pour = init();
  std::vector<std::vector<V>> saved;
  int wall = 0, bottom = 0;
  auto step = [](Pour &s) { s.advance({0, -9810, 0}, {}, .28f); };
  std::cout << std::setprecision(10);
  for (int i = 0; i < 120; ++i) {
    int outside = 0, walls = 0, base = 0;
    for (int t = 0; t < (i ? 120 / fps : 1); ++t) {
      if (i)
        step(pour);
      for (auto v : pour.particles()) {
        float r = max(abs(v.x), abs(v.z));
        outside += !(v.y >= pitch / 2 && r <= (width - pitch) / 2 && std::isfinite(v.y));
        walls += r >= (width - pitch) / 2 - .0001f;
        base += v.y <= pitch / 2 + .0001f;
      }
    }
    wall += walls;
    bottom += base;
    int expected = n * n * min(layers, 1 + i * (120 / fps) / period);
    double inside = pour.inFlightAndTank(), reserve = pour.reserve();
    check(int(pour.particles().size()) == expected && outside == 0, "lost or escaped particles");
    check(abs(inside + reserve - total) <= total * .02, "more than 2% nominal volume drift");
    if (i % 10 == 0)
      std::cerr << "volume check: " << i << " of 120\n";
    double raw = measure(pour.mesh(60, 1.65f), width / 2);
    double seen = measure(pour.mesh(60, 1.65f, true), width / 2);
    check(abs(seen-inside) <= .02 * inside, "corrected surface volume drift");
    saved.push_back(pour.particles());
    std::cout << "{\"frame\":" << i << ",\"particles\":" << expected
              << ",\"outside\":" << outside << ",\"wall_contacts\":" << walls
              << ",\"base_contacts\":" << base << ",\"particle_mm3\":" << inside
              << ",\"reserve_mm3\":" << reserve << ",\"mesh_mm3\":" << seen
              << ",\"unconstrained_mm3\":" << raw
              << "}\n";
  }
  check(wall > 0 && bottom > 0 && pour.reserve() == 0, "missing pour, floor or wall contacts");
  // Seek backwards by reconstructing from the same initial conditions.
  auto seek = init();
  for (const auto &frame : saved) {
    check(frame.size() == seek.particles().size(), "particle count changed on seek");
    for (size_t j = 0; j < frame.size(); ++j)
      check(length(frame[j] - seek.particles()[j]) == 0, "position changed on seek");
    for (int t = 0; t < 120 / fps; ++t)
      step(seek);
  }
  std::cerr << "Pour: 120 frames, exact replay including contacts, closed particle ledger\n";
}
