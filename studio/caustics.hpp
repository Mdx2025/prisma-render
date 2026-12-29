#pragma once
#include "light.hpp"
#include <prisma/photoreal.hpp>

namespace workbench {
// Directional proposals only. Never splat photon energy into the image.
// At a floor hit we can sample half the paths toward known refracted light;
// the BSDF keeps full support, and MIS sees the actual mixture density.
struct GuideCone {
  V axis;
  float spread = 0; // 1 - cosine of the half angle
  float density(V d, float other) const {
    if (spread <= 0)
      return other;
    return .5f * (other + (dot(d, axis) >= 1 - spread ? 1 / (tau * spread) : 0));
  }
  V sample(float u, float v) const {
    float c = 1 - spread * u, r = sqrtf(max(0.f, 1 - c * c)), a = tau * v;
    V x = perp(axis);
    return unit(axis * c + x * (r * cosf(a)) + cross(axis, x) * (r * sinf(a)));
  }
};

class FloorGuide {
  static constexpr int size = 128;

  int index(V p) const {
    float x = (p.x - corner.x) * scale, z = (p.z - corner.z) * scale;
    return x >= 0 && z >= 0 && x < size && z < size ? int(z) * size + int(x) : -1;
  }

public:
  V corner;
  float scale = 0;
  std::vector<GuideCone> cells;
  GuideCone lookup(V p) const {
    const int i = index(p);
    return i < 0 || cells.empty() ? GuideCone{} : cells[i];
  }

  template <class Shot> void train(const Shot &s, int photons) {
    if (s.boxes.empty() || !s.radius)
      throw std::invalid_argument("caustics needs a panel and a floor");
    const auto &scene = s.scene;
    Box glass;
    if (s.world->instanced()) {
      const auto boxes = s.world->boxes(scene.objects.size());
      for (size_t i = 0; i < boxes.size(); ++i)
        if (scene.palette[scene.objects[i].ink].ior > 1 && boxes[i].lo.x <= boxes[i].hi.x)
          glass.add(boxes[i]);
    } else {
      const auto &mesh = s.world == &scene.world ? scene.mesh : s.relief;
      for (const auto &v : mesh.points)
        if (scene.palette[scene.objects[int(v.attr.x)].ink].ior > 1)
          glass.add(v.p);
    }
    if (!(glass.lo.x < glass.hi.x))
      throw std::invalid_argument("caustics needs a glass object");
    V center = (glass.lo + glass.hi) * .5f;
    float r = length(glass.hi - glass.lo) * .5f;
    corner = center - V(3 * r);
    scale = size / (6 * r);
    cells.resize(size * size);
    // The pilot approximates smooth interfaces to locate caustics. The
    // camera pass still evaluates rough glass, spectra and media normally.
    Stream rng{0x51e64d7bu};
    for (int i = 0; i < photons; ++i) {
      const auto &box = s.boxes[i % s.boxes.size()];
      const float u = rng.next(), v = rng.next();
      const V o = box.sample(u, v), toward = center - o;
      const float d2 = dot(toward, toward);
      if (!(d2 > 0) || !(photo::luma(box.rgb) > 0))
        continue;
      GuideCone cone{unit(toward), max(.0001f, 1 - sqrtf(max(0.f, 1 - r * r / d2)))};
      const float a = rng.next(), b = rng.next();
      Ray ray{o, cone.sample(a, b)};
      if (dot(ray.d, box.normal) <= 0)
        continue;
      float from = 1;
      for (int bounce = 0; bounce < std::min(12, s.bounces); ++bounce) {
        float ground = s.plane(ray);
        auto hit = scene.trace(*s.world, ray, ground, hash32(uint32_t(i * 13 + bounce)));
        if (hit.id < 0) {
          if (bounce && ground < 1e14f && ray.d.y < 0) {
            V p = ray.at(ground);
            int k = index(p);
            if (k >= 0 && abs(p.y) < .001f) {
              cells[k].axis += -ray.d;
              cells[k].spread += 1;
            }
          }
          break;
        }
        const auto &obj = scene.objects[s.world->object(hit)];
        const float ior = scene.palette[obj.ink].ior;
        if (ior <= 1)
          break;
        V g = s.world->geometricNormal(hit), n = s.world->sample(hit).n;
        const bool front = dot(ray.d, g) < 0;
        if (!front)
          g = -g;
        if (dot(n, g) < 0)
          n = -n;
        if (dot(n, ray.d) >= 0)
          n = g;
        float to = front ? ior : 1;
        auto split = dielectric(ray.d, n, from, to);
        if (dot(split.transmitted, g) > 0)
          split = dielectric(ray.d, g, from, to);
        V p = ray.at(hit.t);
        if (rng.next() < split.reflection) {
          V d = reflect(ray.d, n);
          ray = {p + g * s.world->away(p), dot(d, g) > 0 ? d : reflect(ray.d, g)};
        } else {
          from = to;
          ray = {p - g * s.world->away(p), split.transmitted};
        }
      }
    }
    for (auto &cell : cells) {
      if (cell.spread < 2 || length(cell.axis) < .6f * cell.spread) {
        cell = {};
        continue;
      }
      // Widen uncertain cones. Small, discontinuous photon counts affect
      // variance, not the flux estimator or the visibility of the caustic.
      cell.spread = std::clamp(3 * (1 - length(cell.axis) / cell.spread), .006f, .6f);
      cell.axis = unit(cell.axis);
    }
  }
};
} // namespace workbench
