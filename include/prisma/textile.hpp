#pragma once
#include "suspension.hpp"
#include <string_view>

namespace prisma::textile {
using namespace dynamics;

// Relative, artist-tuned factors, not measured textile constants.
// Mechanical and shading controls deliberately travel together.
struct Weave {
  float weight, stretch, bend, damping, sail;
  float opacity, sheen, gloss, fibre, opening;
};
inline Weave fabric(std::string_view name) {
  if (name == "silk")
    return {1, 1, 1, .013f, 1, 1, 1, .095f, .12f, .075f};
  if (name == "organza")
    return {.65f, .98f, 1.35f, .012f, 1.3f, .48f, 1.3f, .06f, .09f, .14f};
  if (name == "velvet")
    return {1.9f, .94f, 1.7f, .028f, .48f, 8, 1.6f, .18f, .32f, .025f};
  if (name == "satin")
    return {1.22f, .98f, .86f, .016f, .9f, 3, 1.7f, .055f, .065f, .045f};
  if (name == "cotton")
    return {1.55f, .96f, 2.15f, .026f, .52f, 5, .22f, .23f, .34f, .085f};
  if (name == "gauze")
    return {.47f, .82f, .45f, .009f, 1.45f, .32f, .45f, .14f, .38f, .24f};
  if (name == "lycra")
    return {1.38f, .41f, .7f, .026f, .7f, 3.8f, .83f, .12f, .1f, .38f};
  if (name == "leather")
    return {2.8f, 1, 3.8f, .039f, .27f, 16, .7f, .09f, .24f, .01f};
  throw std::invalid_argument("unknown fabric");
}

struct FabricLight {
  V transmission, radiance;
};
// Linear unit colours. Use the projected surface normal for a two-sided
// weave. Lighting is additive, transmission is multiplicative across folds.
inline FabricLight shade(Weave w, V tint, V n, V eye, V key, V uvStrain, float fibre,
                         float occlusion = 0, float densityScale = 1) {
  if (dot(n, eye) < 0)
    n = -n;
  float cosi = sat(dot(n, eye)), edge = bell(min(uvStrain.x, 1 - uvStrain.x) * 215);
  float taut = ease(.001f, .032f, uvStrain.z);
  float density = w.opacity * (.244f + .39f * edge) / (.08f + cosi) * (1 - w.opening * taut);
  density *= densityScale * (1 + w.fibre * fibre) *
             (1 + .05f * sinf(uvStrain.x * 115 + .4f * sinf(uvStrain.y * 110)));
  V optical = V(1.1f) - tint * .9f;
  optical = optical * optical * 2.32f;
  V trans = vexp(optical * (-min(20.f, density)));
  float glow = sat(dot(n, key)), rim = sq(1 - cosi);
  float sheen = bell((dot(n, unit(eye + key)) - 1) / w.gloss) * w.sheen * (1 + .22f * taut);
  float lit = .08f + .51f * glow + .72f * sheen + .52f * rim;
  V light = tint * lit + V(.255f, .341f, .267f) * sheen;
  light = light * (V(1) - trans) +
          V(.165f, .125f, .082f) * (.31f * sheen + .19f * edge + .69f * rim * (.55f + .45f * glow));
  return {trans * (1 - .21f * occlusion), light * (1 - .55f * occlusion)};
}

struct Breeze {
  float amplitude = 0, frequency = 1, decay = .64f;
  V center;
  float radius = 0; // zero for the whole sheet
  float falloff(V position) const {
    return radius > 0 ? bell(length(position - center) / radius) : 1.f;
  }
  V operator()(float t, float u, float v, V position, V normal) const {
    float phase = max(-.7f, t) * frequency;
    float a = 1.57f * phase + 2.4f * abs(v) - 2.5f * u, b = 1.26f * phase + 2.8f * u + 1.4f * v;
    float air = amplitude * (.55f + .45f * abs(v)) * (1 - decay * ease(.78f, 2.93f, t));
    air *= falloff(position);
    V pressure(sinf(a) + .38f * cosf(b), -.1f * cosf(a), 1.14f * sinf(b) + .22f * cosf(a));
    return (pressure * .50f + normal * (.94f * dot(pressure, normal))) * air;
  }
};

// Open U-pattern, symmetric support rows with free hems. A pattern can
// instead be supplied directly as a Cloth to Suspension.
inline Suspension sling(RigidBody body, SuspensionSettings s, Weave w, float radius, float height,
                        int quality = 2, float spread = 1, float angle = 0) {
  check(radius > 0 && height > 0 && quality >= 1 && quality <= 4 && spread > 0 &&
            std::isfinite(angle),
        "invalid sling dimensions");
  int cols = 24 * quality + 1, half = 44 * quality, rows = 2 * half + 1;
  Cloth sheet(cols, rows, 2 * radius, height * 4, 0, 1);
  sheet.links.clear();
  float seat = 7.f * quality;
  for (int j = -half; j <= half; j++)
    for (int i = 0; i < cols; i++) {
      float u = 2.f * i / (cols - 1) - 1, a = abs(j), side = j < 0 ? -1 : 1;
      float f = max(0.f, (a - seat) / (half - seat)), h = 2.287f * height * f;
      float fold = .225f * sinf(10.5f * u + .6f + side) + .116f * sinf(18 * u + side * 1.4f) +
                   .052f * cosf(23 * u + .4f);
      float wrap = ease(0, 1, a / seat);
      float width = .884f - .154f * wrap + .206f * ease(0, 1.44f * radius, h);
      float reach = sqrtf(sq(1.043f) - sq(.73f * u));
      float z = side * radius *
                (min(1.f, a / seat) * reach + f * (side > 0 ? 1.22f : .67f) +
                 .206f * u * u * ease(0, 1.05f * radius, h) + fold * ease(0, .81f * radius, h));
      V p = body.pose.world({u * width * radius, h - s.clearance + .034f * radius * wrap, z});
      p.x += radius * (u * (.56f + side * .206f) * sinf(pi * f) +
                       f * (u * (side > 0 ? 2.98f : 4.19f) * spread - 1.14f + side * .206f));
      int n = (j + half) * cols + i;
      sheet.p[n] = sheet.prev[n] = p;
      sheet.fixed[n] = abs(j) == half;
      auto stitch = [&](int b, float k) {
        sheet.links.push_back({n, b, length(p - sheet.p[b]), min(1.f, k)});
      };
      if (i)
        stitch(n - 1, .92f * w.stretch);
      if (j > -half)
        stitch(n - cols, w.stretch);
      if (i && j > -half)
        stitch(n - cols - 1, .38f * w.stretch);
      if (i < cols - 1 && j > -half)
        stitch(n - cols + 1, .38f * w.stretch);
      if (i >= 2)
        stitch(n - 2, .24f * w.bend);
      if (j >= 2 - half)
        stitch(n - 2 * cols, .25f * w.bend);
      if (j >= 4 * quality - half && (a > 11 * quality || j < 0))
        stitch(n - 4 * quality * cols, .14f * w.bend);
    }
  s.clothMass *= w.weight;
  s.airLoss = w.damping;
  Suspension rig(std::move(sheet), body, s);
  for (int j : {0, rows - 1})
    for (int i = 0; i < cols; i++) {
      float u = 2.f * i / (cols - 1) - 1, side = j ? 1 : -1;
      V &a = rig.anchor[j * cols + i];
      a.x -= u * (side > 0 ? .39f : .435f) * radius;
      a.z += .034f * radius * sinf(u * 10 + side * 1.7f);
    }
  // Rotate the actual cut pattern and both support rails, not the object,
  // its artwork or the camera. A rigid rotation preserves all rest lengths.
  if (angle != 0) {
    auto around = [&](V p) { return body.pose.world(turn(body.pose.local(p), angle)); };
    for (size_t i = 0; i < rig.cloth.p.size(); ++i) {
      rig.cloth.p[i] = rig.cloth.prev[i] = around(rig.cloth.p[i]);
      rig.anchor[i] = around(rig.anchor[i]);
    }
  }
  return rig;
}
} // namespace prisma::textile
