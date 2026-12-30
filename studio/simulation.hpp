#pragma once
#include <prisma/dynamics.hpp>
#include <prisma/field.hpp>
#include <prisma/pressure.hpp>
#include <string>
#include <map>
#include <variant>
#include <tuple>

namespace workbench {
// Bounded checkpoints keyed by the entire local simulation specification
// except for time. Never depend on object identity or render request order.
struct Checkpoints {
  using State = std::variant<prisma::dynamics::Cloth, prisma::dynamics::Liquid, prisma::dynamics::Pour,
                             prisma::dynamics::MagneticSurface, prisma::dynamics::Membrane>;
  struct Entry {
    int tick;
    State state;
  };
  std::map<std::string, Entry> entries;
  template <class T, class Init, class Advance>
  T &get(const std::string &key, int ticks, Init init, Advance advance) {
    auto it = entries.find(key);
    if (it == entries.end() || ticks < it->second.tick) {
      if (it == entries.end() && entries.size() >= 8)
        entries.erase(entries.begin());
      it = entries.insert_or_assign(key, Entry{0, init()}).first;
    }
    auto &e = it->second;
    auto &data = std::get<T>(e.state);
    for (; e.tick < ticks; e.tick++)
      advance(data);
    return data;
  }
};
template <class Reader>
prisma::Mesh simulation(const std::string &kind, int resolution, Reader &r, Checkpoints *cache) {
  using namespace prisma;
  using namespace prisma::dynamics;
  if (kind == "sculpt") {
    float blend = r.number();
    std::vector<sculpt::Brush> brushes(r.count());
    for (auto &b : brushes)
      b = {r.vec(), r.vec(), bool(r.count(1))};
    return sculpt::sculpt(brushes, blend, resolution);
  }
  int ticks = r.count();
  check(!r.input.eof(), "incomplete simulation");
  std::string key =
      kind + " " + std::to_string(resolution) + r.input.str().substr(size_t(r.input.tellg()));
  Checkpoints local;
  auto &store = cache ? *cache : local;
  if (kind == "ferrofluid") {
    float width = r.number(), pitch = r.number(), field = r.number(), damping = r.number();
    V center = r.vec();
    float radius = r.number();
    auto &surface = store.get<MagneticSurface>(
        key, ticks, [&] { return MagneticSurface(resolution, width, pitch, field, damping, center, radius); },
        [](MagneticSurface &s) { s.advance(); });
    return surface.mesh(r.input.eof() ? 1 : r.count(4));
  }
  float floor = r.number();
  V acceleration = r.vec();
  std::vector<Ball> obstacles(r.count());
  for (auto &b : obstacles) {
    b = {r.vec(), r.number()};
    check(b.radius > 0, "invalid obstacle");
  }
  constexpr float dt = 1.f / 120;
  if (kind == "membrane") {
    float radius = r.number(), pressure = r.number(), stiffness = r.number(), inflate = r.number();
    V velocity = r.vec();
    auto &body = store.get<Membrane>(
        key, ticks, [&] { return Membrane(resolution, radius, pressure, stiffness, inflate, velocity); },
        [&](Membrane &m) { m.advance(dt, acceleration, floor, obstacles); });
    return body.mesh();
  }
  if (kind == "cloth") {
    int rows = r.count(512), pattern = r.count(2);
    float width = r.number(), drop = r.number(), flare = r.number();
    V wind;
    float drag = 0, thickness = 0;
    if (!r.input.eof()) {
      wind = r.vec();
      drag = r.number();
      if (!r.input.eof())
        thickness = r.number();
    }
    auto &sheet = store.get<Cloth>(
        key, ticks, [&] { return Cloth(resolution, rows, width, drop, pattern, flare); },
        [&](Cloth &c) { c.advance(dt, acceleration, floor, obstacles, wind, drag, thickness); });
    return sheet.mesh();
  }
  int n = r.count(48);
  float pitch = r.number(), width = r.number();
  check(width >= n * pitch, "tank too narrow");
  V initial = r.vec();
  float viscosity = r.input.eof() ? 0 : r.number();
  float surface = r.input.eof() ? 1.26f : r.number();
  if (kind == "pour") {
    V nozzle = r.vec();
    int layers = r.count(), interval = r.count(72000);
    bool matchVolume = r.count(1);
    auto &pour = store.get<Pour>(
        key, ticks, [&] { return Pour(n, pitch, floor, width, nozzle, initial, layers, interval); },
        [&](Pour &p) { p.advance(acceleration, obstacles, viscosity); });
    return pour.mesh(resolution, surface, matchVolume);
  }
  bool thermal = !r.input.eof();
  std::array<float, 7> heat{};
  if (thermal)
    for (auto &x : heat)
      x = r.number();
  auto &body = store.get<Liquid>(
      key, ticks, [&] {
        Liquid l(n, pitch, initial);
        if (thermal)
          std::apply([&](auto... args) { l.thermal(args...); }, heat);
        return l;
      },
      [&](Liquid &l) { l.advance(dt, acceleration, floor, .5f * (width - pitch), obstacles, viscosity); });
  return body.mesh(resolution, surface);
}
} // namespace workbench
