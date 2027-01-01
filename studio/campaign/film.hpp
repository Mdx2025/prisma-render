#pragma once
#include "stage.hpp"
#include <prisma/finishes.hpp>
#include <prisma/render.hpp>

// Art-directed CPU shader. Work in display-referred unit values; do not
// share its highlight roll-off or optical approximations with Photoreal.
namespace campaign {
struct Look {
  finish::Glass glass;
  finish::Label label;
  std::string material, movement;
  cine::LightRig rig;
  V sky, cloth, tint;
  float cap = 1, edgeHeight = 0;
  bool edge = true;
  bool protectLabel = false;
};

struct Shot {
  std::string name;
  int begin = 0, end = 0;
  cine::Shot camera;
  float phase(float frame) const { return sat((frame - begin) / max(1, end - begin - 1)); }
};

// Focus and film gates are independent of image resolution. Close-up
// cameras ride in product space, rather than re-projecting a source image.
inline cine::Lens lensAt(const Shot &cut, float frame, const StageState &state, const Look &look,
                         V delayed, float aspect) {
  const auto &s = state.config;
  auto shot = cut.camera;
  float t = cut.phase(frame);
  if (!shot.macro()) {
    shot.span *= max(1.f, 1.414f / aspect);
    return shot.view(t, s.height, state.rig.body.pose.origin, delayed);
  }
  bool paper = cut.name == "macro_label";
  float f = .5f + (shot.phase(t) - .5f) * shot.travel, r = s.radius;
  float yaw = paper ? .52f - .82f * f : -.70f + .68f * f;
  float pitch = paper ? .145f - .17f * f : -.48f + .36f * f;
  float roll = paper ? -.29f + .10f * f : .62f - .24f * f;
  float angle = paper ? look.label.angle + .183f - .356f * f : -1.46f + .51f * f;
  if (cut.name == "macro_sweep")
    angle = mix(-.76f, .76f, f);
  float h = paper ? look.label.center + look.label.height * (.035f - .15f * f)
                  : (cut.name == "macro_sweep" ? .47f * s.height : r * (.183f + .052f * f));
  float span = paper ? look.label.width * (1.035f + .025f * f) : r * (.63f + .034f * f);
  V target = V(sinf(angle) * r, h, cosf(angle) * r);
  if (look.label.planar && paper)
    target = turn(V((.2f - .4f * f) * r, h, .7f * r), look.label.angle);
  if (paper)
    yaw += look.label.angle;
  yaw += shot.azimuth - 24 * pi / 180;
  pitch = std::clamp(pitch + shot.elevation, -1.51f, 1.51f);
  target += V(shot.targetX - .11f, shot.targetY - .545f, 0) * s.height;
  span *= shot.span / 1.326f;
  V eye = target + V(sinf(yaw) * cosf(pitch), sinf(pitch), cosf(yaw) * cosf(pitch)) *
                       (2.85f * r * shot.distance / 3.83f);
  auto lens = cine::Lens::look(eye, target, {0, 1, 0}, span * max(1.f, .85f / aspect), roll);
  lens.focus += paper ? .045f * r : (-.019f + .042f * f) * r;
  lens.aperture = shot.aperture * 2.5f;
  return lens;
}

struct Exposure {
  const StageState &state;
  const Look &look;
  const Mesh &product;
  const Shot &cut;
  const Mesh *liquid;
  cine::Lens camera;
  Pose pose;
  Mesh fabric;
  float phase, pixel;
  V key, localKey;
  Exposure(const StageState &s, const Look &style, const Mesh &mesh, const Shot &shot,
           const Mesh *fluid, float frame, V delayed, int w, int h, int refine, float dt)
      : state(s), look(style), product(mesh), cut(shot), liquid(fluid),
        camera(lensAt(shot, frame, s, style, delayed, float(h) / w)), phase(cut.phase(frame)),
        pixel(camera.width / w) {
    auto b = s.rig.body;
    b.move(b.velocity * dt, b.omega * dt);
    pose = b.pose;
    if (!cut.camera.macro()) {
      fabric = s.rig.surface(refine, dt);
      fabric.build();
    }
    key = look.rig.key(phase, atan2f(-camera.forward.x, -camera.forward.z));
    localKey = cut.camera.macro() ? key : pose.inverseVector(key);
  }

  V background(Ray ray, float x, float y) const {
    float u = (x - .19f * key.x) * 1.38f, v = (y - .08f) * 1.22f;
    V sky = look.sky * (.22f + .83f * bell(u * .77f) * bell(v));
    sky += V(.22f, .39f, .51f) * bell((v - .12f) / .67f) * bell(u * .95f);
    if (look.edge && !cut.camera.macro()) {
      float distance = (camera.distance + .87f * state.config.height) / dot(ray.d, camera.forward);
      float ledge = (look.edgeHeight - ray.at(distance).y) / state.config.height;
      V lower = look.sky * (.22f + .84f * bell((ledge + .027f) / .59f) * bell((x + .04f) / .63f));
      lower += V(.082f, .145f, .125f) * bell((ledge - .03f) / .085f);
      sky = mix(sky, lower, ease(-.008f, .01f, ledge));
      sky +=
          V(.13f, .19f, .16f) * bell(ledge / .012f) + V(.086f, .086f, .05f) * bell(ledge / .055f);
    }
    return sky;
  }

  V finishProduct(Vertex hit, Ray ray, float &labelArea) const {
    const Stage &s = state.config;
    V p = hit.p, view = -ray.d, n = hit.n;
    if (dot(view, n) < 0)
      n = -n;
    float a = atan2f(p.x, p.z), y = p.y / s.height, r = sqrtf(sq(p.x) + sq(p.z)) / s.radius;
    float keyAngle = atan2f(localKey.x, localKey.z);
    float az = atan2f(view.x, view.z);
    float light = -.52f + .56f * localKey.x + .4f * az;
    if (cut.camera.macro())
      light = .65f * keyAngle + .35f * az;
    float da = atan2f(sinf(a - light), cosf(a - light));
    float side = bell(da / (.23f + .54f * look.rig.softness)), glow = bell((a - .45f) / .7f);
    auto glass = look.glass.sample(p, n, view, s.height, s.radius, pixel);
    float rib = glass.rib;
    float facing = sat(dot(view, n));
    float panel = look.rig.reflection(reflect(ray.d, glass.normal), localKey);
    if (look.material == "fluted_glass" || look.material == "glass")
      panel *= .5f + 11.74f * sq((look.glass.ior - 1) / (look.glass.ior + 1));
    float rough = look.glass.roughness;
    float strip = bell((da + .24f) / (.055f + .15f * rough));
    float rim = bell((a - .95f) / (.034f + .12f * rough));
    V highlight(1, .77f, .49f);
    V c;
    if (y > look.cap) {
      float spec = .65f * bell((da + .12f) / .23f) + .28f * side + .4f * rim + .32f * panel;
      c = V(.047f, .021f, .017f) + V(.25f, .15f, .11f) * spec +
          highlight * (bell((y - look.cap - .004f) / .003f) + bell((y - .987f) / .004f)) *
              (.08f + side);
    } else if (look.material == "glass" || look.material == "fluted_glass") {
      float level = s.innerHeight * s.fill;
      V up = pose.inverseVector({0, 1, 0});
      float tilt = (p.x * up.x + p.z * up.z) * .67f;
      float line = (p.y - level + tilt - state.meniscus.offset(a)) / s.height;
      float juice = s.liquid == Stage::Dry || s.fill == 0 ? 0 : 1 - ease(-.005f, .005f, line);
      float edge = s.liquid != Stage::Dry ? bell(line / .009f) : 0;
      float glint = 0;
      V through = refract(ray.d, glass.normal, 1 / look.glass.ior);
      if (liquid) {
        // Trace both interfaces of the particle envelope. A thin grazing
        // segment should not look like a solid chunk of coloured plastic.
        float skip = max(.0003f * s.radius, .001f);
        Ray inner{p + through * skip, through};
        auto h = liquid->trace(inner);
        juice = edge = 0;
        if (liquid->contains(h)) {
          V surface = liquid->normal(h);
          auto out = liquid->trace({inner.at(h.t + skip), through});
          float lengthInside = liquid->contains(out) ? out.t : 0;
          juice = 1 - expf(-2.3f * lengthInside / s.radius);
          float face = sat(abs(dot(surface, through)));
          float top = ease(.07f, .77f, surface.y);
          edge = (.24f + .76f * top) * sq(1 - face);
          glint = top * (.36f + .44f * sq(1 - face)) + .27f * edge;
        }
      }
      float transmission = .46f + .54f * bell(da / 1.25f);
      float hot = bell((y - .335f) / .32f);
      float caustic = glass.caustic * (side + .35f);
      float bevel =
          bell((y - .012f) / .006f) + bell((y - .108f) / .007f) + bell((y - .755f) / .01f);
      V wall = mix(look.tint * V(.32f, .42f, .84f), look.tint * (.62f + .45f * hot), juice);
      c = wall * transmission * (.67f + .44f * rib) * glass.transmittance;
      if (look.material == "glass") {
        // A simple refracted studio field, separate from Photoreal transport.
        float behind = bell((through.x + .22f * localKey.x) / .63f);
        V light = look.sky * (.22f + .61f * behind + .23f * dot(through, -localKey));
        V clear = light * glass.transmittance * (.67f + .25f * hot);
        V filled = mix(clear, look.tint, .22f + .18f * behind) * glass.transmittance;
        c = mix(clear, filled, juice) + look.tint * glint;
        bevel = bell((y - .025f) / .018f) + .44f * bell((y - .065f) / .01f);
        highlight = mix(V(1), look.tint, .15f);
      }
      c += highlight *
           (.17f * glow + .36f * caustic + .44f * bevel * (.13f + side) * (.35f + .65f * rib) +
            .39f * edge * (.4f + rib) + .09f * bell((y - .69f) / .1f) * sq(rib));
      float flash = bell((da + .31f * (rib - .5f)) / (.078f + .16f * rough));
      c += highlight *
           ((.29f * flash + .34f * panel) * (.22f + .78f * sq(rib)) + .155f * strip + .21f * rim +
            .085f * sq(1 - facing)) *
           (1 - .48f * rough);
      c *= 1 - .42f * bell((y - .026f) / .028f) - .2f * bell((y - .112f) / .011f);
      c *= 1 - .37f * bell((a - .79f + .23f * y) / .23f) - .45f * bell((a + 1.29f) / .24f);
      if (look.material == "fluted_glass" && y < .003f && abs(n.y) > .4f) {
        float ring = .28f * bell((r - .67f) / .023f) + .45f * bell((r - .8f) / .015f) +
                     .48f * bell((r - .87f) / .052f) * rib;
        c = look.tint * .12f + highlight * ((.04f + ring * .56f) * (.42f + side + glow) +
                                            .15f * bell((r - .64f) / .06f));
        if (!look.label.artwork.empty()) {
          auto mark =
              look.label.artwork.sample(.5f + p.x / (1.24f * s.radius),
                                        .5f - p.z / (.59f * s.radius), pixel / (1.24f * s.radius));
          c += highlight * (.18f * mark.alpha);
        }
      }
    } else {
      float matte = sat(dot(n, localKey)), fresnel = sq(1 - facing);
      float polish = look.material == "metal" ? 1 : look.material == "ceramic" ? .48f : .075f;
      c = look.tint * (.17f + look.rig.fill + .51f * matte + .2f * fresnel);
      c += mix(V(1), look.tint, polish * .65f) *
           (panel * polish * (1 - .75f * rough) + .1f * fresnel);
    }
    if (abs(n.y) < .85f)
      c = look.label.apply(c, p, s.radius, n, view, localKey, pixel, labelArea);
    return c;
  }

  V shade(float x, float y, float &blur) const {
    bool macro = cut.camera.macro();
    Ray world = camera.ray(x, y);
    Ray ray = macro ? world : Ray{pose.local(world.o), pose.inverseVector(world.d)};
    auto g = product.trace(ray);
    V c = background(world, x, y);
    float labelArea = 0;
    blur = .44f;
    if (product.contains(g)) {
      c = finishProduct(product.sample(g), ray, labelArea);
      blur = .12f + .82f * camera.defocus(world.at(g.t));
    }
    if (!macro) {
      if (!look.protectLabel)
        labelArea = 0;
      V scatter, gain(1);
      float limit = g.t;
      for (int i = 0; i < 6; i++) {
        auto hit = fabric.trace(world, visible, limit);
        if (!fabric.contains(hit))
          break;
        auto f = fabric.sample(hit);
        V local = pose.local(f.p);
        float r = sqrtf(sq(local.x) + sq(local.z)) / state.config.radius;
        float h = local.y / state.config.height;
        float contact = bell(max(0.f, r - .92f) / .16f) * bell((h + .006f) / .039f);
        float near =
            bell(max(0.f, r - .93f) / .46f) * ease(-.05f, .036f, h) * (1 - ease(.68f, .94f, h));
        float fibre = field(V(f.local.x * 460, f.local.y * 4200, 1)).value;
        auto cloth = textile::shade(state.config.weave, look.cloth, f.n, -world.d, key, f.local,
                                    fibre, contact, (1 - .5f * near) * (1 - .96f * labelArea));
        // Suppress a sharp fold crossing printed type in the art-directed
        // pass only. This never changes the cloth or collision data.
        float lift = (.28f + .72f * ease(-.7f, .24f, y)) * (1 - .74f * near);
        scatter += gain * cloth.radiance * (lift * (1 - .97f * labelArea));
        gain = gain * cloth.transmission;
        if (i == 0 && !product.contains(g))
          blur = .19f + .7f * camera.defocus(f.p);
        float skip = hit.t + .00013f * state.config.height;
        limit -= skip;
        world.o = world.at(skip);
      }
      c = c * gain + scatter;
    }
    c = c * look.rig.balance() * max(.15f, 1 - .24f * sq(x / .71f) - .2f * sq(y / .82f));
    auto shoulder = [](float v) {
      return v < .82f ? v : .82f + .18f * (1 - expf((.82f - v) / .18f));
    };
    return V(shoulder(c.x), shoulder(c.y), shoulder(c.z));
  }
};
// Thin-focus approximation: sample a pyramid with depth-dependent footprint.
inline void focusFilm(std::vector<V> &rgb, const std::vector<float> &coc, int w, int h) {
  std::vector<V> a = rgb;
  int W = w, H = h;
  for (int level = 1; level <= 5; level++) {
    int nw = W / 2, nh = H / 2;
    if (nw < 2 || nh < 2)
      break;
    std::vector<V> b(nw * nh);
    for (int j = 0; j < nh; j++)
      for (int i = 0; i < nw; i++) {
        V sum;
        for (int v = -1; v <= 2; v++)
          for (int u = -1; u <= 2; u++) {
            int idx = std::clamp(2 * j + v, 0, H - 1) * W + std::clamp(2 * i + u, 0, W - 1);
            sum += a[idx] * float((v == 0 || v == 1 ? 3 : 1) * (u == 0 || u == 1 ? 3 : 1));
          }
        b[j * nw + i] = sum / 64.f;
      }
    float scale = 1.f / (1 << level);
    for (int j = 0; j < h; j++)
      for (int i = 0; i < w; i++) {
        int ix = j * w + i;
        float alpha = ease(.47f, 1.07f, sq(coc[ix]) * w * .023f * scale);
        if (alpha == 0)
          continue;
        float x = std::clamp((i + .5f) * scale - .5f, 0.f, nw - 1.001f),
              y = std::clamp((j + .5f) * scale - .5f, 0.f, nh - 1.001f);
        auto p = &b[int(y) * nw + int(x)];
        rgb[ix] =
            mix(rgb[ix], mix(mix(p[0], p[1], fract(x)), mix(p[nw], p[nw + 1], fract(x)), fract(y)),
                alpha);
      }
    a.swap(b);
    W = nw;
    H = nh;
  }
}
} // namespace campaign
