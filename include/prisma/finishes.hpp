#pragma once
#include "cinematography.hpp"
#include <string>

namespace prisma::finish {
struct Ink {
  V rgb;
  float alpha = 0;
};
inline Ink blend(Ink a, Ink b, float t) { return {mix(a.rgb, b.rgb, t), mix(a.alpha, b.alpha, t)}; }

// Premultiplied mip pyramid: downsampling a black mark over transparent
// stock must never introduce a white fringe. Source pixels are straight RGBA.
class Artwork {
  struct Level {
    int w, h;
    std::vector<std::array<uint8_t, 4>> pixels;
    Ink at(int x, int y) const {
      auto rgba = pixels[std::clamp(y, 0, h - 1) * w + std::clamp(x, 0, w - 1)];
      return {V(rgba[0], rgba[1], rgba[2]) / 255, rgba[3] / 255.f};
    }
    Ink sample(float u, float v) const {
      float x = u * w - .5f, y = v * h - .5f;
      int a = int(floorf(x)), b = int(floorf(y));
      return blend(blend(at(a, b), at(a + 1, b), fract(x)),
                   blend(at(a, b + 1), at(a + 1, b + 1), fract(x)), fract(y));
    }
  };
  std::vector<Level> levels;

public:
  bool empty() const { return levels.empty(); }
  void set(int w, int h, const std::vector<uint8_t> &rgba) {
    if (w < 1 || h < 1 || size_t(w) * h > 16777216 || rgba.size() != size_t(w) * h * 4)
      throw std::invalid_argument("invalid artwork");
    levels.clear();
    Level first{w, h, {}};
    for (size_t i = 0; i < rgba.size(); i += 4) {
      int a = rgba[i + 3];
      auto channel = [&](int c) { return uint8_t((int(rgba[i + c]) * a + 127) / 255); };
      first.pixels.push_back({channel(0), channel(1), channel(2), uint8_t(a)});
    }
    levels.push_back(std::move(first));
    while (w > 1 || h > 1) {
      const Level &src = levels.back();
      w = (w + 1) / 2;
      h = (h + 1) / 2;
      Level dst{w, h, {}};
      dst.pixels.resize(w * h);
      for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++)
          for (int c = 0; c < 4; c++) {
            int sum = 0;
            for (int j = 0; j < 2; j++)
              for (int i = 0; i < 2; i++)
                sum += src.pixels[min(src.h - 1, 2 * y + j) * src.w + min(src.w - 1, 2 * x + i)][c];
            dst.pixels[y * w + x][c] = uint8_t((sum + 2) / 4);
          }
      levels.push_back(std::move(dst));
    }
  }
  Ink sample(float u, float v, float footprint) const {
    if (empty() || u < 0 || u > 1 || v < 0 || v > 1)
      return {};
    float lod = min(float(levels.size() - 1), log2f(max(1.f, footprint * levels[0].w)));
    int k = int(lod);
    Ink a = levels[k].sample(u, v);
    return k + 1 == int(levels.size()) ? a : blend(a, levels[k + 1].sample(u, v), fract(lod));
  }
};

struct Label {
  Artwork artwork;
  V paper{.88f, .83f, .76f};
  float width = 76, height = 36, center = 37, angle = 0, thickness = .12f, emboss = 0, varnish = 0;
  bool direct = false, planar = false;
  std::string foil = "none";
  V uv(V p, float radius) const {
    V q = turn(p, -angle);
    float x = planar ? q.x : atan2f(q.x, q.z) * radius;
    return {.5f + x / width, .5f + (center - q.y) / height, 0};
  }
  // Returns the actual footprint on the stock, not a screen-space mask.
  V apply(V base, V p, float radius, V normal, V view, V light, float pixel,
          float &coverage) const {
    coverage = 0;
    if (artwork.empty())
      return base;
    V st = uv(p, radius);
    float u = st.x, v = st.y;
    float border = min((.5f - abs(u - .5f)) * width, (.5f - abs(v - .5f)) * height);
    if (border < -max(pixel, thickness * 3) || (planar && turn(p, -angle).z <= 0))
      return base;
    float step = pixel / max(.12f, dot(normal, view)) / width;
    Ink ink = artwork.sample(u, v, step);
    float mask = sat(ink.alpha - .3333f * (ink.rgb.x + ink.rgb.y + ink.rgb.z));
    float edge = ease(-pixel * .58f, pixel * .58f, border);
    coverage = direct ? ink.alpha : edge;
    float relief = 0;
    if (emboss != 0) {
      auto depth = [&](float du, float dv) {
        Ink t = artwork.sample(u + du, v + dv, step);
        return t.alpha - (t.rgb.x + t.rgb.y + t.rgb.z) / 3;
      };
      float delta = max(step, .001f), dy = delta * width / height;
      relief = emboss * ((depth(-delta, 0) - depth(delta, 0)) * light.x +
                         (depth(0, dy) - depth(0, -dy)) * light.y);
    }
    float key = sat(dot(normal, light));
    float sheen = sat(dot(normal, unit(light + view)));
    float grain = field(V(u * width * 5, v * height * 17, 1)).value;
    V stock = paper * ((.55f + .45f * key) * (1 + .05f * grain) + .12f * powf(sheen, 18));
    V paint = ink.rgb * (.56f + .44f * key);
    if (foil != "none") {
      V metal = foil == "gold" ? V(1, .71f, .29f) : V(.86f, .91f, 1);
      paint = mix(paint, metal * (.34f + .27f * key + 1.6f * powf(sheen, 48)), mask);
    }
    V result = (direct ? base : stock) * (1 - ink.alpha) + paint +
               V(.32f * relief + varnish * mask * powf(sheen, 64));
    if (!direct) {
      result += V(.23f * bell((border - thickness) / max(pixel, thickness))) * sat(3 * thickness);
      base *= 1 - .5f * bell((border + thickness) / max(pixel, thickness)) * sat(4 * thickness);
    }
    return mix(base, result, edge);
  }
};

struct Glass {
  float ior = 1.52f, grooves = 144, depth = .7f, wall = 3, variation = .35f, roughness = .18f,
        wear = .025f;
  V absorption{.08f, .42f, .85f};
  struct Sample {
    V normal, transmittance;
    float rib, caustic;
  };
  Sample sample(V p, V n, V view, float height, float radius, float pixel) const {
    float a = atan2f(p.x, p.z), phase = a * grooves + .24f * sinf(7 * a);
    float cosi = abs(dot(n, view)), dy = p.y / height;
    float span = pixel * grooves / max(.001f, radius * max(.015f, cosi));
    float strength = grooves > 0 ? depth * (1 - ease(1.2f, pi, span)) : 0;
    float rib = .5f + .5f * strength * cosf(phase);
    float path =
        wall * (1 + variation * (.5f - rib + .42f * bell((dy - .04f) / .07f))) / max(.25f, cosi);
    V tangent(cosf(a), 0, -sinf(a));
    V bump = field(p * 2.51f).grad * (wear * .08f);
    V normal = unit(n + tangent * (strength * .29f * sinf(phase)) + bump);
    float caustic = bell((dy - .064f - .012f * sinf(3 * a)) / .031f) * (.45f + .55f * sq(1 - rib));
    return {normal, vexp(absorption * (-path * .26f)), rib, caustic};
  }
};
} // namespace prisma::finish
