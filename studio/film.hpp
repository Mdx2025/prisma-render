#pragma once
#include "develop.hpp"
#include "oidn.hpp"
#include <istream>
#include <optional>

namespace workbench {
// One photographic frame. Samples accumulate over one or more poses (shutter
// slices), optionally stopping early where the pixel is already clean, and are
// then denoised once. A plain render is one slice of every sample.
class Film {
  int next = 0, width = 0, spp = 0, count = 0;
  std::array<float, 6> recipe{};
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
    prisma::detail::parallelRows(columns * ((width + 3) / 4), workers, [&](int job) {
      const int left = (job % columns) * 32, top = (job / columns) * 4;
      for (int y = top; y < min(top + 4, width); ++y)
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
            auto ray = lens.ray((x + s.at(0)) / width, (y + s.at(1)) / width, s);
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
    for (int until = min(16, spp);; until = min(2 * until, spp)) {
      expose(done, until, 1, workers, set, lens, vapor, [&](int i) { return active[i] != 0; });
      done = until;
      if (done == spp)
        return;
      std::vector<unsigned char> noisy(sum.size());
      prisma::detail::parallelRows(width, workers, [&](int y) {
        for (int x = 0; x < width; ++x) {
          float error = 0, light = 0, low = 1e20f, high = 0;
          int n = 0;
          for (int v = max(0, y - 1); v <= min(width - 1, y + 1); ++v)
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
          const bool edge = done < set.edgeSamples && (high - low) * set.exposure >
                              .08f * sqrtf(light + .001f);
          noisy[y * width + x] = edge || error > set.noise * sqrtf(light + .001f);
        }
      });
      bool any = false;
      for (int y = 0; y < width; ++y)
        for (int x = 0; x < width; ++x) {
          bool keep = false;
          for (int v = max(0, y - 1); v <= min(width - 1, y + 1); ++v)
            for (int u = max(0, x - 1); u <= min(width - 1, x + 1); ++u)
              keep |= noisy[v * width + u] != 0;
          // A pixel that stopped stays stopped: its samples must stay a prefix.
          any |= active[y * width + x] = active[y * width + x] && keep;
        }
      if (!any)
        return;
    }
  }

public:
  // The caller discards this object on any worker error or after delivery.
  // Return no frame until all slices have contributed.
  std::optional<Frame> add(int index, int slices, int w, int samples, int workers, bool linear,
                           const PhotoSet &set, const Lens &lens, const Lens &guide,
                           const Vapor &vapor, std::vector<float> *uncertainty = nullptr) {
    if (slices < 1 || samples < 1 || samples > 256 || samples % slices || w < 1 ||
        index >= slices || index != next)
      throw std::invalid_argument("invalid shutter slice order or dimensions");
    if (set.edgeSamples > samples)
      throw std::invalid_argument("edge_samples exceeds spp");
    if (set.noise > 0 && slices > 1)
      throw std::invalid_argument("noise needs a single shutter slice");
    const std::array<float, 6> asked{set.exposure,      float(set.denoise), float(set.neural),
                                     float(set.detail), float(set.blue),    float(set.seed)};
    if (next == 0) {
      width = w;
      spp = samples;
      count = slices;
      recipe = asked;
      raw = linear;
      sum.resize(size_t(w) * w);
      moment.resize(sum.size());
      taken.resize(sum.size());
      if (!raw && (set.neural || (set.denoise && set.detail)))
        features.resize(sum.size());
      if (!raw && set.neural)
        Oidn::shared(); // fail before the render, not after it
    } else if (width != w || spp != samples || count != slices || raw != linear || recipe != asked)
      throw std::invalid_argument("mismatched shutter slice settings");
    if (set.noise > 0)
      adapt(workers, set, lens, vapor);
    else
      expose(index, spp, count, workers, set, lens, vapor, [](int) { return true; });
    if (++next != count)
      return std::nullopt;
    return resolve(workers, set, guide, uncertainty);
  }
  // Consume the fixed-size packet before validating the rest of the request.
  // At 8K the guided wire format alone is 3 GiB: do not duplicate it here.
  void ingest(std::istream &in, int w, int samples, bool linear, bool guided, bool adaptive = false) {
    width = w;
    spp = samples;
    raw = linear;
    const size_t pixels = size_t(w) * w;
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
        if (n != samples && (n < 16 || n > samples || (n & (n - 1))))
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
      Develop(width).filter(frame.linear, spread, std::move(albedo), workers, set, guide);
    // Variance of the *mean*, including the actual per-pixel sample budget.
    // TemporalAccumulator therefore receives no second 1/spp multiplier.
    if (uncertainty && spp > 1)
      *uncertainty = std::move(spread);
    return frame;
  }
};
} // namespace workbench
