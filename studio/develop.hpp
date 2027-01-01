#pragma once
#include "photo.hpp"
#if defined(PRISMA_FILTER8) && defined(__AVX2__) && (defined(__GNUC__) || defined(__clang__))
#include <immintrin.h>
#define PRISMA_HAS_FILTER8 1
#endif

namespace workbench {
// Edge-stopping filter with an independent pinhole guide. Filtering is optional and never applied
// to linear EXR.
struct Develop {
  struct Guide {
    V normal;
    float distance = 0, variance = 0;
    int object = -1;
  };
  int w, height;
  std::vector<Guide> guides;
  Develop(int width, int rows) : w(width), height(rows), guides(w * height) {}
#ifdef PRISMA_HAS_FILTER8
  // Keep a small stripe in L1. Process eight adjacent centers at a time;
  // never reorder the contributions to a given pixel. No approximate exp.
  static constexpr int block = 96, rowSize = block + 16;
  struct alignas(32) Planes {
    float r[rowSize], g[rowSize], b[rowSize], nx[rowSize], ny[rowSize], nz[rowSize];
    float distance[rowSize], variance[rowSize];
    int object[rowSize];
  };

  void stripe(const std::vector<V> &colors, std::vector<V> &out,
              int x, int y, int n, int step) const {
    Planes rows[5];
    const int pad = 2 * step;
    for (int t = 0; t < 5; ++t) {
      auto &p = rows[t];
      const int start = (y + (t - 2) * step) * w + x - pad;
      for (int i = 0; i < n + 2 * pad; ++i) {
        const Guide &a = guides[start + i];
        const V c = colors[start + i];
        p.r[i] = c.x;
        p.g[i] = c.y;
        p.b[i] = c.z;
        p.nx[i] = a.normal.x;
        p.ny[i] = a.normal.y;
        p.nz[i] = a.normal.z;
        p.distance[i] = a.distance;
        p.variance[i] = a.variance;
        p.object[i] = a.object;
      }
    }
    auto load = [](const float *p) { return _mm256_loadu_ps(p); };
    auto id = [](const int *p) { return _mm256_loadu_si256(reinterpret_cast<const __m256i *>(p)); };
    auto f = [](float t) { return _mm256_set1_ps(t); };
    auto square = [](__m256 t) { return t * t; };
    const auto &a = rows[2];
    for (int i = pad; i < n + pad; i += 8) {
      const auto object = id(a.object + i);
      const auto nx = load(a.nx + i), ny = load(a.ny + i), nz = load(a.nz + i);
      const auto depth = load(a.distance + i), var = load(a.variance + i);
      const auto scale = f(.005f) + f(.018f) * depth * f(float(step));
      const auto r = load(a.r + i), g = load(a.g + i), b = load(a.b + i);
      const auto luma = r * f(.2126f) + g * f(.7152f) + b * f(.0722f);
      const auto floor = square(f(.002f) + f(.014f) * luma);
      alignas(32) float weights[24 * 8];
      int k = 0;
      for (int v = -2; v <= 2; ++v) {
        const auto &p = rows[v + 2];
        for (int u = -2; u <= 2; ++u) {
          if (!u && !v)
            continue;
          int j = i + u * step;
          auto normal = nx * load(p.nx + j) + ny * load(p.ny + j) + nz * load(p.nz + j);
          normal = _mm256_min_ps(f(1), _mm256_max_ps(f(0), normal));
          auto z = _mm256_andnot_ps(f(-0.f), depth - load(p.distance + j)) / scale;
          auto delta = square(r - load(p.r + j)) + square(g - load(p.g + j)) + square(b - load(p.b + j));
          auto sigma = (var + load(p.variance + j)) * f(3) / f(float(step)) + floor;
          auto value = f(-.55f * (u * u + v * v)) - f(12) * (f(1) - normal) - square(z) -
                       delta / (f(3) * sigma);
          auto same = _mm256_castsi256_ps(_mm256_cmpeq_epi32(object, id(p.object + j)));
          _mm256_store_ps(weights + k, _mm256_blendv_ps(f(-INFINITY), value, same));
          k += 8;
        }
      }
      for (float &weight : weights)
        weight = expf(weight);
      __m256 sr = r, sg = g, sb = b, total = f(1);
      k = 0;
      for (int v = -2; v <= 2; ++v) {
        const auto &p = rows[v + 2];
        for (int u = -2; u <= 2; ++u) {
          if (!u && !v)
            continue;
          int j = i + u * step;
          const auto wt = _mm256_load_ps(weights + k);
          const auto same = _mm256_castsi256_ps(_mm256_cmpeq_epi32(object, id(p.object + j)));
          sr = _mm256_blendv_ps(sr, sr + load(p.r + j) * wt, same);
          sg = _mm256_blendv_ps(sg, sg + load(p.g + j) * wt, same);
          sb = _mm256_blendv_ps(sb, sb + load(p.b + j) * wt, same);
          total += wt;
          k += 8;
        }
      }
      const auto scaleOut = f(1) / total; // V / float multiplies by the reciprocal.
      alignas(32) float rr[8], gg[8], bb[8];
      _mm256_store_ps(rr, sr * scaleOut);
      _mm256_store_ps(gg, sg * scaleOut);
      _mm256_store_ps(bb, sb * scaleOut);
      for (int t = 0; t < 8; ++t)
        out[y * w + x + i - pad + t] = {rr[t], gg[t], bb[t]};
    }
  }
#endif
  // `spread` is the variance of each pixel mean. With `albedo`, light is
  // filtered apart from surface colour, so printed and veined detail survives.
  void filter(std::vector<V> &colors, const std::vector<float> &spread, std::vector<V> albedo,
              int workers, const PhotoSet &set, const Lens &pinhole) {
    for (size_t i = 0; i < albedo.size(); ++i) {
      albedo[i] = vmax(albedo[i], .02f);
      colors[i] = colors[i] / albedo[i];
    }
    detail::parallelRows(height, workers, [&](int y) {
      for (int x = 0; x < w; ++x) {
        int i = y * w + x;
        auto &a = guides[i];
        Ray ray = pinhole.ray((x + .5f) / w, (y + .5f) / height, {0, 0});
        V ground;
        auto h = set.scene.trace(*set.world, ray, set.plane(ray, &ground), 0);
        a.distance = h.t;
        if (h.id >= 0) {
          a.object = set.world->object(h);
          a.normal = set.world->sample(h).n;
        } else if (h.t < 1e14f)
          a.normal = ground;
        else
          a.normal = {0, 0, 1};
        a.variance = albedo.empty() ? spread[i] : spread[i] / sq(photo::luma(albedo[i]));
      }
    });
    std::vector<V> buffer(colors.size());
    for (int step : {1, 2, 4}) {
      detail::parallelRows(height, workers, [&](int y) {
#ifdef PRISMA_HAS_FILTER8
        const int begin = 2 * step;
        int end = begin;
        if (y >= begin && y + begin < height) {
          while (w - begin - end >= 8) {
            const int n = min(block, (w - begin - end) / 8 * 8);
            stripe(colors, buffer, end, y, n, step);
            end += n;
          }
        }
#endif
        for (int x = 0; x < w; ++x) {
#ifdef PRISMA_HAS_FILTER8
          if (x == begin && x < end) {
            x = end - 1;
            continue;
          }
#endif
          int i = y * w + x;
          const auto &a = guides[i];
          V sum = colors[i];
          float total = 1;
          for (int v = -2; v <= 2; ++v)
            for (int u = -2; u <= 2; ++u) {
              int X = x + u * step, Y = y + v * step;
              if ((!u && !v) || X < 0 || X >= w || Y < 0 || Y >= height)
                continue;
              int j = Y * w + X;
              const auto &b = guides[j];
              if (a.object != b.object)
                continue;
              float normal = sat(dot(a.normal, b.normal));
              float z = abs(a.distance - b.distance) / (.005f + .018f * a.distance * step);
              V delta = colors[i] - colors[j];
              float sigma = (a.variance + b.variance) * 3.f / step +
                            sq(.002f + .014f * photo::luma(colors[i]));
              float weight = expf(-.55f * (u * u + v * v) - 12 * (1 - normal) - sq(z) -
                                  dot(delta, delta) / (3 * sigma));
              sum += colors[j] * weight;
              total += weight;
            }
          buffer[i] = sum / total;
        }
      });
      colors.swap(buffer);
    }
    for (size_t i = 0; i < albedo.size(); ++i)
      colors[i] = colors[i] * albedo[i];
  }
};
} // namespace workbench
