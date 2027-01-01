#pragma once
#include <prisma/textile.hpp>
#include <prisma/slosh.hpp>
#include <optional>

namespace campaign {
using namespace prisma;
using namespace prisma::dynamics;

struct Stage {
  float height = 164.4f, radius = 53.4f, mass = .35f, releaseHeight = 55.6f;
  float drift = 2, twist = .026f, preRoll = 1.1f, spread = 1;
  float slingAngle = 0;
  V axis{.235f, .91f, -.36f}, velocity, omega;
  int quality = 2;
  SuspensionSettings settings;
  textile::Weave weave = textile::fabric("silk");
  textile::Breeze breeze;
  float fill = .72f, viscosity = 0, innerRadius = 45, innerHeight = 120;
  enum LiquidType { Dry, Cinematic, Physical } liquid = Cinematic;
  int across = 8;
  Stage() {
    settings.gravity = 220;
    settings.slack = 29;
    settings.mode = Coupling::Vertical;
    settings.friction = 0;
    breeze.amplitude = 67.2f;
  }
  RigidBody atRest() const {
    V up = unit(axis), right = unit(V(up.y, -up.x, 0));
    RigidBody b;
    b.pose = {{-drift, releaseHeight, 0}, rotated({right, up, cross(right, up)}, V(0, 0, twist))};
    b.center = {0, height * .42f, 0};
    float x = mass * (3 * sq(radius) + sq(height)) / 12;
    b.inertia = {x, .5f * mass * sq(radius), x};
    b.mass = mass;
    b.velocity = velocity;
    b.omega = omega;
    return b;
  }
};

struct StageState {
  Stage config;
  Suspension rig;
  Meniscus meniscus;
  std::optional<Vessel> particles;
  int tick;
  float startY;
  int support = 0;
  StageState(Stage s)
      : config(s), rig(textile::sling(s.atRest(), s.settings, s.weave, s.radius, s.height,
                                      s.quality, s.spread, s.slingAngle)),
        tick(-int(roundf(s.preRoll / s.settings.dt))), startY(rig.body.pose.origin.y) {
    if (s.liquid == Stage::Physical)
      particles.emplace(s.innerRadius, s.innerHeight, s.fill, s.across);
  }
  template <class Project> void advance(float seconds, const Project &project) {
    auto &s = config;
    float dt = s.settings.dt;
    int target = int(roundf(seconds / dt));
    check(target >= tick, "simulation cannot run backwards");
    if (target == tick && !rig.touching.empty())
      return;
    auto &body = rig.body;
    int cols = rig.cloth.columns, half = rig.cloth.rows / 2;
    while (tick < target) {
      float t = ++tick * dt;
      if (s.settings.mode != Coupling::Free) {
        float phase = smooth(.15f, 2.4f, t);
        auto base = s.atRest();
        body.pose.basis = rotated(base.pose.basis, V(0, 0, -s.twist * phase));
        body.pose.origin.x = -s.drift * (1 - phase);
        if (s.settings.mode == Coupling::Kinematic) {
          V old = body.velocity;
          float next = startY - s.releaseHeight * smooth(0, 1.5f, t);
          body.velocity.y = (next - body.pose.origin.y) / dt;
          body.pose.origin.y = next;
          rig.acceleration = (body.velocity - old) / dt;
        }
      }
      auto wind = [&](int i, V p, V n, V) {
        return s.breeze(t, (i % cols) / float(cols - 1), (i / cols - half) / float(half), p, n) *
               s.weave.sail;
      };
      auto pin = [&](int i, V a) {
        if (!s.settings.elastic)
          return a;
        float sweep = ease(-.7f, 2.56f, t), u = (i % cols) / float(cols - 1);
        float side = (i / cols - half) / float(half);
        return a + V((sweep - .5f) * .161f + .019f * side, 0, .026f * sinf(pi * sweep - u)) *
                       (s.radius * sat(s.breeze.amplitude / 67.2f) * s.breeze.falloff(a));
      };
      // Do not spin a held vessel before release. Preserve launch velocity
      // until the first live tick.
      V kinematic = rig.acceleration;
      rig.step(t > 0, project, wind, pin);
      if (s.settings.mode == Coupling::Kinematic)
        rig.acceleration = kinematic;
      if (s.liquid == Stage::Cinematic)
        meniscus.advance(dt, body.pose.inverseVector(rig.acceleration), s.viscosity);
      if (particles) {
        auto vessel = body;
        if (t <= 0 || s.settings.mode != Coupling::Free)
          vessel.omega = {};
        particles->advance(dt, vessel, {0, -s.settings.gravity, 0}, rig.acceleration, s.viscosity);
      }
    }
    float tolerance = .001f * s.radius;
    rig.measure(project, tolerance);
    support = 0;
    for (V p : rig.cloth.p) {
      V q = body.pose.local(p);
      V d = project(q, s.settings.clearance + tolerance);
      if (s.settings.mode == Coupling::Free) {
        // A tumbling rigid load can be supported on its shoulder or side.
        if (body.pose.basis(d).y < -.6f * length(d))
          ++support;
      } else if (d.y < 0 && q.y < s.height * .35f && -d.y > .85f * length(d) &&
                 sq(q.x) + sq(q.z) < sq(s.radius * .86f))
        ++support;
    }
  }
};
} // namespace campaign
