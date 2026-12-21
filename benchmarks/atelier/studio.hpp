#pragma once
#include "models.hpp"
#include <prisma/optics.hpp>
#include <prisma/studio.hpp>
#include <string_view>

namespace atelier {
// Letter outlines in local bottle space. No font, image or screen overlay.
inline bool word(float x, float y) {
  if (abs(x) > 2.36f || abs(y) > .54f)
    return false;
  int i = int((x + 2.4f) / 1.2f);
  x -= (i - 1.5f) * 1.2f;
  auto bar = [](float d) { return abs(d) < .039f; };
  if (i == 0)
    return bar(sqrtf(sq(x) + sq(.94f * y)) - .46f);
  if (bar(x + .33f) && abs(y) < .5f)
    return true;
  if (i == 3)
    return x > -.34f && x < .345f && (bar(abs(y) - .46f) || (bar(y) && x < .23f));
  if (i == 1 && y < .01f && y > -.5f && bar(x + .70f * y))
    return true;
  if (i == 2)
    y = abs(y);
  return x < .04f ? (x > -.33f && (bar(y) || bar(y - .46f)))
                  : bar(sqrtf(sq(x - .04f) + sq(y - .23f)) - .23f);
}

inline Surface label(V p) {
  float x = p.x, y = p.y - 1.09f;
  V paper = V(.91f, .813f, .655f) * (1 + .056f * noise(p * 285));
  bool outline = abs(max(abs(x) - .601f, abs(y) - .421f)) < .004f;
  bool ink = word(x / .218f, (y - .012f) / .218f);
  float ring = sqrtf(sq(x) + sq(y - .274f));
  bool monogram = abs(ring - .058f) < .005f || (ring < .06f && abs(y - .274f - .5f * x) < .005f);
  bool rule = abs(y + .24f) < .0045f && abs(x) < .19f;
  if (ink)
    return {{.021f, .009f, .004f}, .009f, .52f};
  if (outline || monogram || rule)
    return {{.15f, .061f, .014f}, {.65f, .36f, .12f}, .24f};
  return {paper, .013f, .62f};
}

struct Campaign {
  float angle, light, rough, density;
  bool alloy, grid, marine;
  std::vector<Softbox> panels;
  Campaign(std::string_view subject, float yaw, float shift, float roughness, float strength,
           bool cool)
      : angle(yaw), light(shift), rough(roughness), density(strength), alloy(subject == "alloy"),
        grid(subject == "lens"), marine(cool) {
    auto panel = [&](V p, float w, float h, float energy, V color, float tilt) {
      V target{0, 1.5f, 0};
      panels.emplace_back(turn(p - target, light) + target, target, color, w, h, energy, 1, tilt);
    };
    panel({-3.5f, 3.6f, 2.8f}, 1.28f, 5.2f, 19, {1, .94f, .87f}, -.07f);
    panel({3.8f, 2.4f, 1.1f}, .48f, 5.2f, 7, {.88f, .93f, 1}, .04f);
    panel({-2.3f, 3, -2.7f}, 1.25f, 4.7f, 15, {1, .75f, .48f}, -.15f);
    panel({0, 5.8f, 0}, 4, 2, 18, {1, .91f, .80f}, .32f);
  }

  Surface material(const Vertex &v, bool front) const {
    Part id = Part(int(v.attr.x + .5f));
    constexpr Medium glass{1.518f, {.014f, .021f, .026f}};
    Medium elixir{1.36f, (marine ? V(3.7f, .76f, .39f) : V(.38f, 1.64f, 3.88f)) * density};
    V p = v.local;
    switch (id) {
    case Bottle:
      if (p.z > .5599f && abs(p.x) < .64f && abs(p.y - 1.09f) < .46f)
        return front ? label(p) : Surface{{.72f, .614f, .43f}, .01f, .62f};
      return Surface::boundary(glass);
    case Cavity:
      return Surface::boundary(p.y < 1.835f ? elixir : Medium{}, glass);
    case LiquidTop:
      return Surface::boundary(elixir);
    case LensBall:
      return Surface::boundary(glass);
    case Dark:
      return {{.012f, .014f, .021f}, {.12f, .13f, .16f}, rough * .65f};
    case Rose:
      return {{}, {.93f, .46f, .28f}, rough};
    case Light:
      return {{}, {.78f, .80f, .84f}, rough * 1.6f};
    case Cap:
      return {{},
              (marine ? V(.34f, .42f, .49f) : V(.80f, .50f, .194f)) *
                  (.96f + .04f * noise(p * 295)),
              rough + .115f};
    default:
      return {{}, marine ? V(.74f, .84f, .93f) : V(.92f, .61f, .24f), .085f};
    }
  }

  V direct(const Vertex &v, V normal) const {
    V irradiance(.18f);
    V point = turn(v.p, -angle), facing = turn(normal, -angle);
    for (const auto &box : panels) {
      V delta = box.p - point;
      irradiance += box.rgb * (box.power * sat(dot(facing, unit(delta))) / dot(delta, delta));
    }
    return irradiance;
  }

  V environment(Ray ray, float blur) const {
    V d = turn(ray.d, -angle), o = turn(ray.o, -angle);
    V radiance;
    if (grid && d.z < -.1f) {
      V p = o + d * ((-3.5f - o.z) / d.z);
      float x = fract(p.x * 2), y = fract(p.y * 2);
      return min(x, y) < .082f
                 ? V(.008f)
                 : mix(V(.057f, .30f, .43f), V(1, .56f, .15f), ease(-.08f, .08f, p.x));
    }
    // An illuminated sweep behind the product and black flags at either side.
    float rear = ease(.45f - blur, .69f + blur, -d.z);
    V q = o + d * ((-4 - o.z) / min(-.12f, d.z));
    float glow = bell((q.x + 1.4f) / 3.25f) * bell((q.y - 1.15f) / 3.7f);
    float flag = ease(-.55f, 1.25f, q.x - .61f * q.y);
    glow *= 1 - .62f * flag;
    V wall = alloy ? V(.008f, .015f, .034f) + V(.077f, .166f, .225f) * glow
                   : V(.047f, .014f, .009f) + V(1.48f, .91f, .44f) * glow;
    if (marine)
      wall = V(.006f, .018f, .039f) + V(.47f, .88f, 1.15f) * glow;
    V flags = V(.015f, .014f, .016f) + V(.38f, .32f, .25f) * ease(.25f, 1, d.y);
    radiance = mix(flags, wall, rear);
    if (d.y < -.0001f && o.y >= 0) {
      V p = o - d * (o.y / d.y);
      float r2 = sq(p.x) + sq(p.z);
      V floor = alloy ? V(.029f, .048f, .067f) : V(.49f, .261f, .142f);
      if (marine)
        floor = {.072f, .162f, .225f};
      float shadow = bell(p.x / 1.48f) * bell(p.z / .96f);
      V local = turn(p, angle);
      float edge = max(abs(local.x) - .89f, abs(local.z) - .39f);
      float contact = (1 - ease(-.1f, .3f, edge)) * (alloy ? .1f : .84f);
      float pool = bell((p.x - .13f) / 1.1f) * bell((p.z - .64f) / .39f);
      if (!alloy)
        floor += (marine ? V(.02f, .39f, .71f) : V(1, .32f, .015f)) * pool;
      floor *= (1 - .63f * shadow) * (1 - contact);
      floor *= 1 - .49f * ease(-.5f, 1.25f, p.x + .54f * p.z);
      if (!alloy && r2 < 60)
        floor *= 1 + .018f * noise(p * 98) + .012f * noise(p * 31);
      radiance = mix(radiance, floor, ease(60, 5, r2));
    }
    if (dot(o, o) < 40) {
      for (const auto &box : panels)
        radiance += box.rgb * box.silk(o, d, blur);
      if (!alloy && !grid)
        radiance += (marine ? V(.23f, .59f, 1.05f) : V(.87f, .46f, .195f)) * rear *
                    bell((q.x + .45f) / 1.4f) * bell((q.y - .15f) / .84f);
    }
    return radiance;
  }

  V trace(const Mesh &mesh, Ray ray) const {
    auto shader = [&](const Vertex &v, Kind, bool front) { return material(v, front); };
    auto room = [&](Ray r, float b) { return environment(r, b); };
    auto diffuse = [&](const Vertex &v, V n) { return direct(v, n); };
    Hit first = mesh.trace(ray);
    if (first.id >= 0)
      return transportFromHit(mesh, ray, first, shader, room, diffuse, 12, 1);
    V c = environment(ray, 0);
    if (!grid && ray.d.y < -.001f) {
      V p = ray.at(-ray.o.y / ray.d.y);
      if (dot(p, p) < 12) {
        Ray up{p, {ray.d.x, -ray.d.y, ray.d.z}};
        Hit reflected = mesh.trace(up);
        if (reflected.id >= 0)
          c = mix(c, transportFromHit(mesh, up, reflected, shader, room, diffuse, 10, 0),
                  .22f * ease(11, .8f, dot(p, p)));
      }
    }
    return c;
  }
};
} // namespace atelier
