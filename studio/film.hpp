#pragma once
#include "develop.hpp"
#include "oidn.hpp"
#include <chrono>
#include <istream>
#include <optional>

namespace workbench {
// One photographic frame. Samples accumulate over one or more poses (shutter
// slices), optionally stopping early where the pixel is already clean, and are
// then denoised once. A plain render is one slice of every sample.
class Film {
  int next = 0, width = 0, height = 0, spp = 0, count = 0;
  std::array<float, 8> recipe{};
  bool raw = false;
  std::vector<V> sum;
  std::vector<float> moment; // sum of squared luminance
  std::vector<int> taken;
  std::vector<PhotoSet::Features> features;

  template <class Pick>
  void expose(int from, int to, int stride, int workers, const PhotoSet &set, const Lens &lens,
              const Vapor &vapor, Pick pick) {
    // Independent rectangular jobs keep nearby rays in cache and avoid a
    // last long scanline keeping the remaining cores idle. Pixel order
    // within the sample sequence is unchanged.
    const int columns = (width + 31) / 32;
    prisma::detail::parallelRows(columns * ((height + 3) / 4), workers, [&](int job) {
      const int left = (job % columns) * 32, top = (job / columns) * 4;
      for (int y = top; y < min(top + 4, height); ++y)
        for (int x = left; x < min(left + 32, width); ++x) {
          const int i = y * width + x;
          if (!pick(i))
            continue;
          const uint32_t pixel = hash32(uint32_t(i));
          V total = sum[i];
          float squareSum = moment[i];
          const Samples base = set.samples({pixel, 0}, x, y, spp);
          Samples s = base;
          for (int j = from; j < to; j += stride) {
            s.step = j;
            s.order = base.order | uint32_t(j);
            auto ray = lens.ray((x + s.at(0)) / width, (y + s.at(1)) / height, s);
            V L = set.trace(ray, s, vapor, features.empty() ? nullptr : &features[i]);
            if (!std::isfinite(L.x + L.y + L.z))
              throw std::runtime_error("non-finite radiance");
            L = vmin(L, set.sampleClamp);
            total += L;
            squareSum += sq(photo::luma(L));
          }
          taken[i] += (to - from + stride - 1) / stride;
          moment[i] = squareSum;
          sum[i] = total;
        }
    });
  }
  float variance(int i) const {
    const int n = taken[i];
    return max(0.f, moment[i] / n - sq(photo::luma(sum[i] / float(n)))) / max(n - 1, 1);
  }
  // Double the samples only where the standard error, relative to the square
  // root of the exposed value, is still visible in a 3 x 3 neighbourhood.
  void adapt(int workers, const PhotoSet &set, const Lens &lens, const Vapor &vapor) {
    std::vector<unsigned char> active(sum.size(), 1);
    int done = 0;
    const int limit = spp / count;
    for (int until = min(16, limit);; until = min(2 * until, limit)) {
      expose(next + done * count, until * count, count, workers, set, lens, vapor,
             [&](int i) { return active[i] != 0; });
      done = until;
      if (done == limit)
        return;
      std::vector<unsigned char> noisy(sum.size());
      prisma::detail::parallelRows(height, workers, [&](int y) {
        for (int x = 0; x < width; ++x) {
          float error = 0, light = 0, low = 1e20f, high = 0;
          int n = 0;
          for (int v = max(0, y - 1); v <= min(height - 1, y + 1); ++v)
            for (int u = max(0, x - 1); u <= min(width - 1, x + 1); ++u, ++n) {
              const int j = v * width + u;
              error += variance(j);
              const float mean = photo::luma(sum[j]) / taken[j];
              light += mean;
              low = min(low, mean);
              high = max(high, mean);
            }
          error = sqrtf(error / n) * set.exposure;
          light = light / n * set.exposure;
          const bool edge = done * count < set.edgeSamples && (high - low) * set.exposure >
                              .08f * sqrtf(light + .001f);
          noisy[y * width + x] = edge || error > set.noise * sqrtf(light + .001f);
        }
      });
      bool any = false;
      for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x) {
          bool keep = false;
          for (int v = max(0, y - 1); v <= min(height - 1, y + 1); ++v)
            for (int u = max(0, x - 1); u <= min(width - 1, x + 1); ++u)
              keep |= noisy[v * width + u] != 0;
          // A pixel that stopped stays stopped: its samples must stay a prefix.
          any |= active[y * width + x] = active[y * width + x] && keep;
        }
      if (!any)
        return;
    }
  }

  // Each shutter interval represents the same amount of time. Do not
  // brighten a noisy pose by averaging raw sums with unequal sample counts.
  // Store sums of pose means, then restore sum units for resolve().
  std::vector<V> means;
  std::vector<float> squares;
  std::vector<int> totals;
  std::vector<PhotoSet::Features> guides;

  void mergePose() {
    if (!next) {
      means.resize(sum.size());
      squares.resize(sum.size());
      totals.resize(sum.size());
      guides.resize(features.size());
    }
    const bool last = next + 1 == count;
    for (size_t i = 0; i < sum.size(); ++i) {
      float n = float(taken[i]);
      totals[i] += taken[i];
      means[i] += sum[i] / n;
      squares[i] += moment[i] / n;
      const float scale = last ? float(totals[i]) / count : 0.f;
      sum[i] = means[i] * scale;
      moment[i] = squares[i] * scale;
      taken[i] = last ? totals[i] : 0;
      if (!guides.empty()) {
        guides[i].albedo += features[i].albedo / n;
        guides[i].normal += features[i].normal / n;
        features[i] = {guides[i].albedo * scale, guides[i].normal * scale};
      }
    }
    if (last) {
      std::vector<V>().swap(means);
      std::vector<float>().swap(squares);
      std::vector<int>().swap(totals);
      std::vector<PhotoSet::Features>().swap(guides);
    }
  }

public:
  double samplingMs = 0, resolveMs = 0;

  // The caller discards this object on any worker error or after delivery.
  // Return no frame until all slices have contributed.
  std::optional<Frame> add(int index, int slices, int w, int rows, int samples, int workers, bool linear,
                           const PhotoSet &set, const Lens &lens, const Lens &guide,
                           const Vapor &vapor, std::vector<float> *uncertainty = nullptr) {
    if (slices < 1 || samples < 1 || samples > 256 || samples % slices || w < 1 || rows < 1 ||
        index >= slices || index != next)
      throw std::invalid_argument("invalid shutter slice order or dimensions");
    if (set.edgeSamples > samples)
      throw std::invalid_argument("edge_samples exceeds spp");
    const std::array<float, 8> asked{set.exposure,      float(set.denoise), float(set.neural),
                                     float(set.detail), float(set.blue),    float(set.seed),
                                     set.noise, float(set.edgeSamples)};
    if (next == 0) {
      width = w;
      height = rows;
      spp = samples;
      count = slices;
      recipe = asked;
      raw = linear;
      sum.resize(size_t(w) * rows);
      moment.resize(sum.size());
      taken.resize(sum.size());
      if (!raw && (set.neural || (set.denoise && set.detail)))
        features.resize(sum.size());
      if (!raw && set.neural)
        Oidn::shared(); // fail before the render, not after it
    } else if (width != w || height != rows || spp != samples || count != slices || raw != linear || recipe != asked)
      throw std::invalid_argument("mismatched shutter slice settings");
    using Timer = std::chrono::steady_clock;
    auto start = Timer::now();
    if (set.noise > 0) {
      adapt(workers, set, lens, vapor);
      if (count > 1)
        mergePose();
    } else
      expose(index, spp, count, workers, set, lens, vapor, [](int) { return true; });
    samplingMs += std::chrono::duration<double, std::milli>(Timer::now() - start).count();
    if (++next != count)
      return std::nullopt;
    start = Timer::now();
    auto frame = resolve(workers, set, guide, uncertainty);
    resolveMs = std::chrono::duration<double, std::milli>(Timer::now() - start).count();
    return frame;
  }
  // Consume the fixed-size packet before validating the rest of the request.
  // At 8K the guided wire format alone is 3 GiB: do not duplicate it here.
  void ingest(std::istream &in, int w, int rows, int samples, bool linear, bool guided,
              bool adaptive, int slices) {
    width = w;
    height = rows;
    spp = samples;
    raw = linear;
    const size_t pixels = size_t(w) * rows;
    const size_t stride = guided ? 3 : 1;
    sum.resize(pixels);
    moment.resize(pixels);
    taken.assign(pixels, samples);
    if (guided && !raw)
      features.resize(pixels);
    using Word = std::array<float, 4>;
    std::array<Word, 3 * 1024> block;
    bool valid = true;
    for (size_t offset = 0; offset < pixels;) {
      const size_t length = std::min<size_t>(1024, pixels - offset);
      if (!in.read(reinterpret_cast<char *>(block.data()), length * stride * sizeof(Word)))
        throw std::runtime_error("short Photoreal input");
      for (size_t j = 0; j < length; ++j) {
        auto vector = [&](size_t k) {
          const auto &v = block[j * stride + k];
          valid &= std::isfinite(v[0] + v[1] + v[2]);
          return V{v[0], v[1], v[2]};
        };
        sum[offset + j] = vector(0);
        moment[offset + j] = block[j * stride][3];
        valid &= std::isfinite(moment[offset + j]);
        if (!features.empty())
          features[offset + j] = {vector(1), vector(2)};
      }
      offset += length;
    }
    if (adaptive) {
      static_assert(sizeof(int) == 4);
      if (!in.read(reinterpret_cast<char *>(taken.data()), pixels * sizeof(int)))
        throw std::runtime_error("short adaptive sample counts");
      for (auto n : taken)
        if (n != samples && (n < 16 * slices || n > samples || (slices == 1 && (n & (n - 1)))))
          throw std::runtime_error("invalid adaptive sample count");
    }
    if (!valid)
      throw std::runtime_error("non-finite Photoreal output");
  }

  Frame finish(int workers, const PhotoSet &set, const Lens &guide,
               std::vector<float> *uncertainty = nullptr) {
    if ((!raw && (set.neural || (set.denoise && set.detail))) != !features.empty())
      throw std::invalid_argument("incorrect Photoreal guides");
    return resolve(workers, set, guide, uncertainty);
  }

private:
  Frame resolve(int workers, const PhotoSet &set, const Lens &guide,
                std::vector<float> *uncertainty) {
    Frame frame{std::move(sum)};
    const bool estimate = uncertainty || (set.denoise && !set.neural);
    std::vector<float> spread(estimate && !raw ? taken.size() : 0);
    std::vector<V> albedo, normal;
    albedo.reserve(features.size());
    if (set.neural)
      normal.reserve(features.size());
    for (size_t i = 0; i < taken.size(); ++i) {
      const float n = float(taken[i]);
      frame.samples += taken[i];
      frame.linear[i] = frame.linear[i] / n;
      if (!spread.empty())
        spread[i] = max(0.f, moment[i] / taken[i] - sq(photo::luma(frame.linear[i]))) /
                    max(taken[i] - 1, 1);
      if (!features.empty()) {
        albedo.push_back(vmin(features[i].albedo / n, 1));
        if (set.neural)
          normal.push_back(features[i].normal / n);
      }
    }
    // Release accumulation buffers before allocating the filter's guides.
    std::vector<float>().swap(moment);
    std::vector<int>().swap(taken);
    std::vector<PhotoSet::Features>().swap(features);
    if (raw)
      return frame;
    if (set.neural)
      Oidn::shared().filter(frame.linear, albedo, normal, width, workers);
    else if (set.denoise && spp > 1)
      Develop(width, height).filter(frame.linear, spread, std::move(albedo), workers, set, guide);
    // Variance of the *mean*, including the actual per-pixel sample budget.
    // TemporalAccumulator therefore receives no second 1/spp multiplier.
    if (uncertainty && spp > 1)
      *uncertainty = std::move(spread);
    return frame;
  }
};
} // namespace workbench
