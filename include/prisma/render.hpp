#pragma once
#include "studio.hpp"
#include <atomic>
#include <exception>
#include <fstream>
#include <mutex>
#include <string>
#include <thread>

namespace prisma {
inline unsigned char printChannel(float x) {
  // Toe and shoulder in scene-linear light; transform to sRGB once.
  x = max(x, 0.f);
  if (x > .56f)
    x = 1 - .44f * expf(-((x - .56f) / .44f));
  float srgb = x < .0031308f ? 12.92f * x : 1.055f * powf(x, 1 / 2.4f) - .055f;
  return std::clamp(int(255 * srgb + .5f), 0, 255);
}
inline void save(const std::vector<V> &linear, int w, int h, const std::string &path) {
  if (w < 1 || h < 1 || w > 8192 || h > 8192 || size_t(w * h) != linear.size())
    throw std::invalid_argument("invalid framebuffer size");
  for (V c : linear)
    if (!std::isfinite(c.x + c.y + c.z))
      throw std::invalid_argument("non-finite framebuffer");
  std::ofstream out(path, std::ios::binary);
  out << "P6\n" << w << " " << h << "\n255\n";
  for (int i = 0; i < w * h; i++) {
    V c = linear[i];
    for (int j = 0; j < 3; j++)
      out.put(printChannel(c[j]));
  }
  out.close();
  if (!out)
    throw std::runtime_error("cannot write " + path);
}

struct Frame {
  std::vector<V> linear;
  uint64_t samples = 0;
};

namespace detail {
template <class Row> void parallelRows(int width, int workers, Row draw) {
  std::atomic<int> row = 0;
  std::exception_ptr failure;
  std::mutex errorLock;
  auto work = [&] {
    try {
      for (int y; (y = row++) < width;)
        draw(y);
    } catch (...) {
      row = width;
      std::lock_guard lock(errorLock);
      if (!failure)
        failure = std::current_exception();
    }
  };
  std::vector<std::jthread> pool;
  for (int i = 1; i < min(width, workers); i++)
    pool.emplace_back(work);
  work();
  for (auto &t : pool)
    t.join();
  if (failure)
    std::rethrow_exception(failure);
}
} // namespace detail

// The shader must be thread-safe. Each pixel has a fixed sample sequence, even
// when other pixels exit early. A zero tolerance always takes the full budget.
template <class Shader>
Frame integrate(int width, int spp, int workers, Shader shade, float tolerance = 0,
                uint32_t seed = 0) {
  if (width < 1 || width > 8192 || spp < 1 || spp > 4096 || workers < 1 || workers > 128 ||
      !(tolerance >= 0 && tolerance <= 1))
    throw std::out_of_range("outside render limits");
  int size = width * width;
  Frame result{std::vector<V>(size)};
  constexpr int pilot = 8;
  const bool adaptive = tolerance > 0 && spp > pilot;
  std::vector<unsigned char> edges(adaptive ? size : 0);
  auto contrast = [&](V delta, V mean) {
    V span = delta / (V(.04f) + vmax(mean, 0));
    return max(span.x, max(span.y, span.z)) > tolerance;
  };
  auto sample = [&](int x, int y, uint32_t pixel, int step) {
    V c = shade(x, y, Samples{pixel, step});
    if (!std::isfinite(c.x + c.y + c.z))
      throw std::runtime_error("non-finite radiance");
    return vmin(c, 10);
  };
  int first = adaptive ? pilot : spp;
  detail::parallelRows(width, workers, [&](int y) {
    for (int x = 0; x < width; ++x) {
      int index = y * width + x;
      uint32_t pixel = hash32(uint32_t(index) ^ seed);
      V sum, low(10), high(-1.e30f);
      for (int j = 0; j < first; ++j) {
        V c = sample(x, y, pixel, j);
        sum += c;
        if (adaptive) {
          low = vmin(low, c);
          high = vmax(high, c);
        }
      }
      result.linear[index] = sum / float(first);
      if (adaptive)
        edges[index] = contrast(high - low, result.linear[index]);
    }
  });
  result.samples = uint64_t(size) * first;
  if (!adaptive)
    return result;

  // A fine line can fall between every pilot ray in one pixel. Rescue both
  // sides of a contrast boundary before any worker modifies the pilot image.
  auto mark = [&](int a, int b) {
    V u = result.linear[a], v = result.linear[b];
    if (contrast(vmax(u, v) - vmin(u, v), (u + v) * .5f))
      edges[a] = edges[b] = 1;
  };
  for (int i = 0; i < size; ++i) {
    if (i % width)
      mark(i, i - 1);
    if (i >= width)
      mark(i, i - width);
  }
  detail::parallelRows(width, workers, [&](int y) {
    for (int x = 0; x < width; ++x) {
      int index = y * width + x;
      if (!edges[index])
        continue;
      V sum = result.linear[index] * pilot;
      uint32_t pixel = hash32(uint32_t(index) ^ seed);
      for (int j = pilot; j < spp; ++j)
        sum += sample(x, y, pixel, j);
      result.linear[index] = sum / float(spp);
    }
  });
  result.samples += uint64_t(std::count(edges.begin(), edges.end(), 1)) * (spp - pilot);
  return result;
}

// Orthographic square frame. Build the mesh before constructing the studio.
inline void render(const Mesh &scene, const Studio &studio, V bg, float span, int width, int spp,
                   int workers, const std::string &path) {
  if (!(span > 0 && std::isfinite(span)))
    throw std::invalid_argument("invalid camera span");
  const float scale = span / max(width, 1);
  auto result = integrate(width, spp, workers, [&](int x, int y, const Samples &s) {
    Ray r{{(x + s.at(0) - width * .5f) * scale, (width * .5f - y - s.at(1)) * scale, 5},
          {0, 0, -1}};
    return studio.trace(r, scene.trace(r), s, bg);
  });
  save(result.linear, width, width, path);
}
} // namespace prisma
