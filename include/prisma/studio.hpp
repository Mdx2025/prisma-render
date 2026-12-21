#pragma once
#include "mesh.hpp"

namespace prisma {
struct Finish {
  V base, bump, tint{1};
  float rough = .4f, gloss = 1, wrap = 0, gel = 0, diffuseBack = 0;
};

struct Softbox {
  V p, axis, up, normal, rgb;
  bool window = false;
  float width, height, power, reflection;
  Softbox(V center, V target, V color, float w, float h, float flux, float spec, float tilt)
      : p(center), normal(unit(target - center)), rgb(color), width(w), height(h), power(flux),
        reflection(spec) {
    if (!(dot(normal, normal) > .99f && w > 0 && h > 0))
      throw std::invalid_argument("softbox needs a direction and positive dimensions");
    // A straight overhead panel has no horizontal cross product with world up.
    V reference = abs(normal.y) > .999999f ? V{0, 0, 1} : V{0, 1, 0};
    V x = unit(cross(normal, reference)), y = cross(x, normal);
    axis = x * cosf(tilt) + y * sinf(tilt);
    up = y * cosf(tilt) - x * sinf(tilt);
  }
  V sample(float u, float v) const {
    return p + axis * ((u - .5f) * width) + up * ((v - .5f) * height);
  }
  // Integrate a soft microfacet footprint over the finite rectangle in light
  // space. Kept analytic to preserve silk reflections at modest ray counts.
  float silk(V origin, V reflectionDir, float rough) const {
    float facing = -dot(normal, reflectionDir);
    if (facing <= .0001f)
      return 0;
    float distance = dot(normal, origin - p) / facing;
    if (distance <= 0)
      return 0;
    V delta = origin + reflectionDir * distance - p;
    float blur = distance * (.022f + rough * rough * 1.93f);
    auto edge = [](float x, float size, float b) {
      float d = abs(x) - size * .5f;
      return ease(b, -b, d) * ease(-size * .5f - b, -size * .5f + b, abs(x));
    };
    float x = dot(delta, axis), y = dot(delta, up);
    float frame = 1;
    if (window) {
      float strip = abs(fract((x + .11f * y * y) / 2.1f + .5f) - .5f) * 2.1f;
      frame = (1 - .89f * bell(strip / .198f)) * (1 - .22f * bell((y - .99f) / .15f));
    }
    float shape = frame * edge(x, width, blur) * edge(y, height, blur);
    float veil = bell(x / (.48f * width + blur)) * bell(y / (.48f * height + blur));
    float energy = width * height / ((width + .37f * blur) * (height + .37f * blur));
    return (.77f * shape + .23f * veil) * energy * reflection * pi * power / (width * height);
  }
};

class Studio {
  const Mesh &mesh;

public:
  using Material = Finish (*)(const Vertex &, Kind);
  Material material;
  std::vector<Softbox> lights;
  V ambient{};
  Studio(const Mesh &geometry, Material shader) : mesh(geometry), material(shader) {}

  V trace(Ray ray, Hit hit, const Samples &s, V background) const {
    if (hit.id < 0)
      return background;
    return illuminate(mesh.sample(hit), mesh.faces[hit.id].kind, ray, s);
  }

private:
  V jelly(const Vertex &v, V d, V n, V cone) const {
    V path = refract(d, unit(n + cone * .065f), 1 / 1.455f);
    if (dot(path, path) < .5f)
      return {};
    V transmission{1}, radiance{};
    V start = v.p + path * .00028f;
    constexpr V extinction{2.58f, 10.1f, 11.7f};
    for (int step = 0; step < 4; step++) {
      Ray internal{start, path};
      Hit back = mesh.trace(internal, solid);
      if (back.id < 0)
        break;
      Hit bubble = mesh.trace(internal, 1u << Air, back.t);
      if (bubble.id >= 0) {
        V bn = mesh.normal(bubble);
        float glow = powf(sat(dot(reflect(path, bn), unit(V(-.8f, .5f, -.2f)))), 16);
        float edge = 1 - abs(dot(bn, path));
        radiance += transmission * vexp(-extinction * bubble.t) *
                    (V(1, .29f, .46f) * (.55f * edge + 2.45f * glow) - V(.21f, .005f, .03f));
        transmission *= .78f;
      }
      V out = internal.at(back.t), bn = mesh.normal(back);
      if (dot(bn, path) < 0)
        bn = -bn;
      V attenuation = vexp(-extinction * back.t);
      radiance += transmission * (V(1) - attenuation) * V(.215f, .0001f, .0002f);
      transmission = transmission * attenuation;
      V through = refract(path, -unit(bn + cone * .048f), 1.455f);
      if (dot(through, through) > .5f) {
        // A ruby diffuser is seen only through the refracting medium.
        float hot = bell((through.x - .10f) / .56f) * bell((through.y - .42f) / .62f);
        // Rear flag: deepen one wall without losing the soft centre of the gel.
        float grad = .37f + .63f * ease(.70f, -.6f, v.local.x);
        V backlight = V(.31f, .004f, .018f) + V(1.96f, .095f, .16f) * hot * grad;
        for (const auto &box : lights)
          backlight += box.rgb * box.silk(out, through, .16f) * .042f;
        radiance += transmission * backlight;
        break;
      }
      path = reflect(path, bn);
      start = out + path * .00032f;
    }
    return vmax(radiance, 0);
  }
  V illuminate(const Vertex &v, Kind kind, Ray ray, const Samples &s) const {
    Finish mat = material(v, kind);
    V view = -ray.d, ng = dot(v.n, view) < 0 ? -v.n : v.n;
    V n = unit(ng + mat.bump - ng * dot(mat.bump, ng)), origin = v.p + ng * .00030f;
    V spec{}, direct{}, through{};
    float fresnel = .041f + .68f * p5(1 - sat(dot(n, view)));
    V refl = reflect(ray.d, n);
    float r = sqrtf(s.at(4)), phi = tau * s.at(5);
    V basis = perp(ng);
    V hemi = ng * sqrtf(1 - r * r) + r * (basis * cosf(phi) + cross(ng, basis) * sinf(phi));
    Hit ao = mesh.trace({origin, hemi}, visible, 1.2f);
    float occlusion = ao.id < 0 ? 0 : 1 / (1 + ao.t * 6);
    if (ao.id >= 0 && mesh.faces[ao.id].kind == Crystal)
      occlusion *= .29f;
    V bounce = ambient * (1 - .80f * occlusion);
    if (ao.id >= 0) {
      Kind blocker = mesh.faces[ao.id].kind;
      V color = blocker == Gel ? mat.base : V(.17, .059, .023);
      bounce += color * (.078f * occlusion);
    }
    V cone = hemi - ng * dot(ng, hemi);
    float self = 1;
    if (mat.rough < .52f && dot(refl, ng) > .003f) {
      Hit cover =
          mesh.trace<true>({origin, unit(refl + cone * (.05f + sq(mat.rough) * 2))}, solid, 11);
      if (cover.id >= 0)
        self = .16f + .52f * mat.rough;
    }
    int dim = 6;
    for (auto &box : lights) {
      V delta = box.sample(s.at(dim), s.at(dim + 1)) - origin;
      dim += 2;
      float dist = length(delta);
      V l = delta / dist;
      float ln = dot(n, l), gn = dot(ng, l);
      float flux = box.power * sat(-dot(l, box.normal)) / sq(dist);
      float cosine = sat((ln + mat.wrap) / (1 + mat.wrap));
      float mask = 1;
      if (gn > 0 && (cosine > 0 || mat.gloss > 0)) {
        Hit shadow = mesh.has(Crystal) ? mesh.trace({origin, l}, visible, dist)
                                       : mesh.trace<true>({origin, l}, visible, dist);
        if (shadow.id >= 0) {
          bool crystal = mesh.faces[shadow.id].kind == Crystal;
          mask = crystal ? .72f : .035f + mat.wrap * .24f;
        }
      } else if (gn <= 0)
        mask = mat.wrap * .55f;
      direct += box.rgb * (cosine * flux * mask);
      if (gn < 0 && mat.diffuseBack > 0) {
        Hit far = mesh.trace({v.p - ng * .00035f, l}, solid, dist);
        float depth = far.id >= 0 ? far.t : 1;
        float scatter = expf(-depth * (mat.wrap > .32f ? 4.5f : 2.05f));
        through += box.rgb * (flux * (-gn) * scatter * mat.diffuseBack * 2.3f);
      }
      float silk = box.silk(origin, refl, mat.rough);
      if (kind == Gel) {
        // A softer reflection from beneath the thin coat.
        silk = .86f * silk + .56f * box.silk(origin, refl, .46f);
      }
      if (silk > 1.e-6f && dot(ng, refl) > 0) {
        spec += box.rgb * (silk * mat.gloss * fresnel * self * ease(0, .10f, dot(ng, refl)));
      }
    }
    V color = (bounce + direct + through) * mat.base;
    if (mat.gel > 0) {
      float rim = powf(1 - sat(dot(ng, view)), 1.8f);
      V inner = jelly(v, ray.d, ng, cone);
      V rubyColor = color * .53f + inner * .56f;
      rubyColor += V(.31f, .004f, .006f) * rim;
      color = mix(color, rubyColor, mat.gel);
    }
    return color + spec * mat.tint;
  }
};
} // namespace prisma
