// Public API tests intentionally use a different pattern, object and scale than the film.
#include <prisma/finishes.hpp>
#include <prisma/slosh.hpp>
#include <prisma/textile.hpp>
#include <prisma/geometry.hpp>
#include <cassert>
#include <iostream>
using namespace prisma;
using namespace prisma::dynamics;

static void colliders() {
  RevolvedContact shoulder({{0, 15}, {15, 15}, {23, 8}, {27, 8}});
  assert(length(shoulder({12, 25, 0}, 1)) == 0); // no invisible cylindrical neck
  assert(length(shoulder({3, -.3f, 1}, 1) - V(0, -.7f, 0)) < 1.e-4f);
  V push = shoulder({12, 18, 0}, 1);
  assert(push.x > 0 && push.y > 0);
  assert(length(shoulder({12 + push.x, 18 + push.y, 0}, .999f)) == 0);
  Mesh m = geometry::cylinder(10, 20, 0, 32);
  m.build();
  MeshContact voxel(m, 40);
  assert(length(voxel({15, 0, 0}, 1)) == 0);
  assert(abs(voxel({9, 0, 0}, 1).x - 2) < voxel.spacing());
  assert(abs(voxel({0, -8, 0}, 1).y + 3) < voxel.spacing());
  MeshContact padded(m, 40, 5);
  assert(abs(padded({14, 0, 0}, 5).x - 1) < padded.spacing());
  Pose p{{23, 14, -9}, rotated({}, V(0, 1, -1))};
  assert(length(p.local(p.world({2, -3, 4})) - V(2, -3, 4)) < 1.e-4f);
  RigidBody load;
  load.center = {0, 12, 0};
  const V com = load.com();
  for (int i = 0; i < 800; i++)
    load.move({}, {.003f, -.005f, .001f});
  assert(length(com - load.com()) < .001f &&
         abs(dot(load.pose.basis.x, load.pose.basis.z)) < 1e-5f);
}

static Suspension touch(Coupling mode, float friction) {
  // Isolate an off-centre seat: one free node, no links, no external forces.
  Cloth c(6, 3, 100, 60, 0, 1);
  c.links.clear();
  std::fill(c.fixed.begin(), c.fixed.end(), true);
  c.fixed[0] = false;
  c.p[0] = c.prev[0] = {7, .7f, 0};
  c.prev[0].x -= .8f;
  RigidBody b;
  b.inertia = {30, 30, 30};
  b.center = {0, 8, 0};
  SuspensionSettings s;
  s.mode = mode;
  s.airLoss = 0;
  s.passes = 1;
  s.gravity = s.contactDamping = 0;
  s.clothMass = .18f;
  s.friction = friction;
  s.clearance = 0;
  Suspension rig(std::move(c), b, s);
  RevolvedContact cylinder({{0, 15}, {20, 15}});
  rig.step(true, cylinder, [](int, V, V, V) { return V(); }, [](int, V p) { return p; });
  return rig;
}
static void coupling() {
  auto live = touch(Coupling::Free, .5f);
  const auto &b = live.body;
  assert(b.velocity.x > 0 && b.velocity.y > 0 && b.omega.z > 0);
  assert(live.stats.reaction.y > 0 && live.cloth.p[0].y < .7f);
  V deltaNode = live.cloth.p[0] - V(7.8f, .7f, 0);
  V impulse = deltaNode * (.01f / live.settings.dt) + b.velocity * b.mass;
  assert(length(impulse) < .0005f); // equal and opposite
  auto smooth = touch(Coupling::Free, 0);
  assert(abs(smooth.body.velocity.x) < .0001f && smooth.body.omega.z > 0);
  auto guided = touch(Coupling::Vertical, .5f);
  assert(guided.body.velocity.y > 0 && length(guided.body.omega) == 0 &&
         guided.body.velocity.x == 0);
  auto held = touch(Coupling::Kinematic, 1);
  assert(length(held.body.velocity) == 0 && held.cloth.p[0].y < .001f);
  auto surface = live.surface(2);
  assert(surface.points.size() == 11 * 5 && surface.faces.size() == 10 * 4 * 2);
}
static void liquids() {
  Meniscus m;
  m.advance(1.f / 180, {1800, 0, 0}, .25f);
  float crest = m.offset(pi * .5f);
  assert(crest > 0 && m.offset(-pi * .5f) < 0);
  for (int i = 0; i < 720; i++)
    m.advance(1.f / 180, {}, .25f);
  assert(abs(m.offset(pi * .5f)) < crest * .01f);
  RigidBody body;
  body.center = {0, 25, 0};
  // A quiescent vessel must not manufacture a splash in slow motion.
  Vessel settled(42, 119, .51f, 9);
  float top = 0;
  for (V p : settled.liquid.p)
    top = max(top, p.y);
  for (int i = 0; i < 198; ++i)
    settled.advance(1.f / 180, body, {0, -220, 0}, {}, .24f);
  for (V p : settled.liquid.p)
    assert(p.y < top + settled.pitch);
  // One layer in a tall, almost empty cavity should not disappear
  // merely because the coarse grid covers the full container height.
  Vessel thin(4, 400, .0001f, 6);
  assert(!thin.surface().faces.empty());
  Vessel still(20, 50, .5f, 6), moving = still;
  const auto n = still.liquid.p.size();
  for (int tick = 0; tick < 30; tick++) {
    body.omega = {0, 0, .7f};
    moving.advance(1.f / 180, body, {0, -1000, 0}, {1000, 0, 0}, .1f);
    body.omega = {};
    still.advance(1.f / 180, body, {0, -1000, 0}, {}, .1f);
  }
  assert(moving.liquid.p.size() == n && n > 15);
  float dx = 0;
  for (size_t i = 0; i < n; i++) {
    V p = moving.liquid.p[i];
    dx += p.x - still.liquid.p[i].x;
    assert(length(moving.confine(p) - p) < 1.e-4f);
  }
  assert(dx / n < -.5f);
  auto liquid = moving.surface();
  assert(!liquid.faces.empty());
  for (auto v : liquid.points) {
    assert(v.p.y >= -.01f && v.p.y <= moving.height + .01f);
    assert(v.p.x * v.p.x + v.p.z * v.p.z <= sq(moving.radius + .1f));
  }
}
static void surfaces() {
  for (auto name : {"silk", "organza", "velvet", "satin", "cotton", "gauze", "lycra", "leather"}) {
    auto w = textile::fabric(name);
    auto view = [&](float strain) {
      return textile::shade(w, V(.6f), {0, 0, 1}, {0, 0, 1}, {0, 0, 1}, {.5f, .1f, strain}, .3f);
    };
    assert(view(0).transmission.x < view(.04f).transmission.x);
  }
  textile::Breeze wind;
  wind.amplitude = 100;
  wind.radius = 5;
  auto force = [&](V p) { return length(wind(.2f, .3f, .6f, p, {1, 0, 0})); };
  assert(force({}) > 10 && force({30, 0, 0}) < .01f);
  finish::Glass glass;
  auto sample = [&](float pixel) {
    return glass.sample({0, 12, 50}, {0, 0, 1}, {0, 0, 1}, 100, 50, pixel);
  };
  assert(sample(.01f).rib > .7f && sample(2).rib == .5f);
  auto old = sample(.01f).transmittance;
  glass.wall *= 2;
  assert(sample(.01f).transmittance.z < old.z);
  finish::Label label;
  label.artwork.set(2, 1, {255, 0, 0, 255, 0, 0, 255, 0});
  auto print = label.artwork.sample(.5f, .5f, 2);
  assert(abs(print.alpha - .5f) < .01f && print.rgb.z == 0 && print.rgb.x > .49f);
  float coverage = 0;
  label.angle = pi * .5f;
  V p = turn({0, label.center, 5}, label.angle);
  assert(abs(label.uv(p, 5).x - .5f) < 1e-4f);
  label.apply({}, p, 5, {1, 0, 0}, {1, 0, 0}, {1, 0, 0}, 1, coverage);
  assert(coverage == 1);
}
static void optics() {
  for (auto type : {"fixed", "orbital", "hero_reveal", "impact", "low_angle", "dolly_in",
                    "rack_focus", "tracking", "speed_ramp"}) {
    cine::Shot shot{type};
    auto lens = shot.view(.42f, 120, {0, 7, 0}, {2, 15, 0});
    for (V uv : {V(.31f, -.27f, 0), V(-.5f, .5f, 0)}) {
      auto ray = lens.ray(uv.x, uv.y);
      auto p = lens.project(ray.at(115));
      assert(p.z > 0 && length(V(p.x, p.y, 0) - uv) < 1.e-5f);
    }
  }
  cine::LightRig key;
  auto a = key.key(.15f, 0);
  assert(length(a - key.key(.83f, 0)) > .5f);
  key.movement = "sweep";
  assert(length(a - key.key(.15f, 0)) > .05f);
  key.movement = "fixed";
  assert(length(key.key(.1f, 0) - key.key(.9f, 1)) == 0);
}
int main() {
  colliders();
  coupling();
  liquids();
  surfaces();
  optics();
  std::cout << "PASS: solid contact, reaction and torque, attached liquid, fabric, glass, type and "
               "lenses\n";
}
