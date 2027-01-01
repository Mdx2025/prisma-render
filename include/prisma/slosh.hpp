#pragma once
#include "contact.hpp"
#include "dynamics.hpp"

namespace prisma::dynamics {
// Fast optical model. Two independent damped modes in the frame of the
// container. No displacement of geometry and no back-reaction on the vessel.
struct Meniscus {
  V wave, echo, speed, echoSpeed;
  void advance(float dt, V localAcceleration, float viscosity) {
    check(dt > 0 && dt <= .05f && viscosity >= 0 && viscosity <= 1, "invalid slosh parameters");
    float loss = 1 + 4 * viscosity;
    speed += (localAcceleration * .34f - wave * 86 - speed * (5.1f * loss)) * dt;
    echoSpeed += (localAcceleration * .21f - echo * 214 - echoSpeed * (6.8f * loss)) * dt;
    wave += speed * dt;
    echo += echoSpeed * dt;
  }
  float offset(float azimuth) const {
    return dot(wave, V(sinf(azimuth), -sinf(1.62f * azimuth), cosf(azimuth))) +
           dot(echo, V(sinf(2 * azimuth), -cosf(3 * azimuth), cosf(2 * azimuth)));
  }
};

// Particle mode. Store local particle coordinates; centrifugal, Coriolis
// and Euler terms keep the fluid from moving as a rigid child of its parent.
class Vessel {
  V priorOmega;

public:
  float radius, height, pitch;
  Liquid liquid;
  Vessel(float radius, float height, float fill, int across)
      : radius(radius), height(height), pitch(2 * radius / across), liquid(Liquid::empty(pitch)) {
    check(across >= 4 && across <= 32 && height >= pitch && fill > 0 && fill <= 1,
          "invalid vessel or fill");
    int layers = std::clamp(int(roundf(height * fill / pitch)), 1, int(height / pitch));
    for (int j = 0; j < layers; j++)
      for (int i = 0; i < across; i++)
        for (int k = 0; k < across; k++) {
          V p((i + .5f) * pitch - radius, (j + .5f) * pitch, (k + .5f) * pitch - radius);
          if (sq(p.x) + sq(p.z) <= sq(radius - .5f * pitch))
            liquid.seed(p);
        }
    check(!liquid.p.empty(), "empty vessel");
  }
  V confine(V p) const {
    p.y = std::clamp(p.y, .5f * pitch, height - .5f * pitch);
    float scale = min(1.f, (radius - .5f * pitch) / max(eps, sqrtf(sq(p.x) + sq(p.z))));
    return {p.x * scale, p.y, p.z * scale};
  }
  // Reconstruct the liquid envelope on a stable grid, not a cloud of
  // visible particles. Clip density to the glass cavity before meshing.
  Mesh surface(int resolution = 44) const {
    check(resolution >= 12 && resolution <= 160, "invalid liquid mesh resolution");
    Box bounds;
    float kernel = 2.12f * pitch;
    for (V point : liquid.p) {
      bounds.add(point - V(kernel));
      bounds.add(point + V(kernel));
    }
    // Snap the origin to avoid sliding sampling phases during a tilt.
    float step = min(.5f * pitch, max({2 * radius, height}) / resolution);
    auto snap = [&](float v) { return floorf(v / step) * step; };
    bounds.lo = {snap(bounds.lo.x), snap(bounds.lo.y), snap(bounds.lo.z)};
    V extent = bounds.hi - bounds.lo;
    float longest = max({extent.x, extent.y, extent.z});
    int cells = std::clamp(int(ceilf(longest / step)), 16, 192);
    if (cells < 192)
      bounds.hi = bounds.lo + V(cells * max(step, longest / cells));
    sculpt::Grid grid(bounds, cells, .79f);
    for (V point : liquid.p)
      grid.splat(point, kernel);
    grid.intersect(
        [&](V p) { return max({sqrtf(p.x * p.x + p.z * p.z) - radius, -p.y, p.y - height}); });
    return grid.surface();
  }
  void advance(float dt, const RigidBody &load, V gravity, V acceleration, float viscosity) {
    check(dt > 0 && dt <= .05f, "invalid vessel time step");
    V omega = load.pose.inverseVector(load.omega), alpha = (omega - priorOmega) / dt;
    V apparent = load.pose.inverseVector(gravity - acceleration);
    auto force = [&](V p, V v) {
      V r = p - load.center;
      return apparent - cross(alpha, r) - cross(omega, cross(omega, r)) - cross(omega, v) * 2;
    };
    // Bound the artificial anti-clumping pressure by the available settling
    // displacement. A fixed correction can pump a slow-motion vessel at rest.
    float pressure = min(.005f, .25f * length(gravity) * dt * dt / pitch);
    liquid.advanceIn(dt, force, [this](V p) { return confine(p); }, viscosity, 0, pressure);
    priorOmega = omega;
  }
};
} // namespace prisma::dynamics
