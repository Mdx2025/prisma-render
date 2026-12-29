#pragma once
#include <prisma/math.hpp>
#include <memory>
#ifdef PRISMA_STUDIO_PAGED
#include "scratch.hpp"
#endif
#include <algorithm>
#include <array>
#include <cstdint>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#pragma GCC diagnostic ignored "-Wunused-parameter"
#pragma GCC diagnostic ignored "-Wsign-compare"
#pragma GCC diagnostic ignored "-Wmissing-field-initializers"
#define STB_IMAGE_STATIC
#define STB_IMAGE_IMPLEMENTATION
#define STBI_NO_STDIO
#define STBI_NO_HDR
#define STBI_NO_LINEAR
#include "vendor/stb_image.h"
#pragma GCC diagnostic pop

namespace workbench {
using namespace prisma;

inline std::string decodePath(const std::string &s) {
  if (s == "-")
    return {};
  if (s.size() % 2 || s.size() > 16384)
    throw std::invalid_argument("invalid path");
  auto digit = [](char c) -> int {
    if (c >= '0' && c <= '9')
      return c - '0';
    if (c >= 'a' && c <= 'f')
      return c - 'a' + 10;
    throw std::invalid_argument("invalid path encoding");
  };
  std::string path;
  for (size_t i = 0; i < s.size(); i += 2) {
    char c = char(digit(s[i]) * 16 + digit(s[i + 1]));
    if (!c)
      throw std::invalid_argument("invalid path");
    path.push_back(c);
  }
  return path;
}

inline std::vector<unsigned char> readBytes(const std::string &path, uint64_t offset,
                                            uint64_t size) {
  std::ifstream file(path, std::ios::binary);
  std::vector<unsigned char> data(size);
  if (!file.seekg(std::streamoff(offset)) ||
      !file.read(reinterpret_cast<char *>(data.data()), std::streamsize(size)))
    throw std::runtime_error("short read from an imported file");
  return data;
}

// An imported PNG, JPEG, BMP or TGA. Texels stay 8-bit: a model with a dozen
// 4K maps needs 64 MB each here, a quarter of the float form.
struct Image {
  int w = 0, h = 0;
#if defined(PRISMA_STUDIO_PAGED)
  std::pmr::vector<unsigned char> texels;
#else
  std::vector<unsigned char> texels;
#endif
  // A file-backed 32 x 32 RGBA tile fits one 4 KiB page. Neighbouring
  // taps therefore touch one page in the common case, not 32 scanlines.
  // Packet encoders see only the unpadded raster via pixel(), never tiles.
  size_t tileColumns = 0;
  const unsigned char *pixel(int x, int y) const {
    if (!tileColumns)
      return texels.data() + 4 * (size_t(y) * w + x);
    const size_t tile = (y >> 5) * tileColumns + (x >> 5);
    return texels.data() + 4096 * tile + 128 * (y & 31) + 4 * (x & 31);
  }
  Image(const std::string &path, uint64_t offset, uint64_t size, bool imported = false) {
    auto data = readBytes(path, offset, size);
    if (data.size() > 0x7fffffff)
      throw std::runtime_error("image file over 2 GB");
    int channels = 0;
    auto *p = stbi_load_from_memory(data.data(), int(data.size()), &w, &h, &channels, 4);
    if (!p)
      throw std::runtime_error(std::string("cannot decode image: ") + stbi_failure_reason());
    std::unique_ptr<unsigned char, decltype(&stbi_image_free)> guard(p, stbi_image_free);
#if defined(PRISMA_STUDIO_PAGED) && defined(__linux__)
    if (imported && w >= 32 && h >= 32 && size_t(w) * h >= 65536 &&
        dynamic_cast<Scratch *>(texels.get_allocator().resource())) {
      tileColumns = (w + 31) / 32;
      texels.resize(tileColumns * ((h + 31) / 32) * 4096);
      for (int top = 0; top < h; top += 32)
        for (int left = 0; left < w; left += 32) {
          const size_t tile = (top / 32) * tileColumns + left / 32;
          for (int y = top; y < std::min(top + 32, h); ++y)
            std::copy_n(p + 4 * (size_t(y) * w + left), 4 * std::min(w - left, 32),
                        texels.data() + 4096 * tile + 128 * (y - top));
        }
      guard.reset();
      // Commit before discarding the staging mapping's resident pages.
      // A failed write is a render error, not an untextured substitute.
      if (msync(texels.data(), texels.size(), MS_SYNC))
        throw std::system_error(errno, std::generic_category(), "cannot write texture tiles");
      madvise(texels.data(), texels.size(), MADV_DONTNEED);
      return;
    }
#else
    (void)imported;
#endif
    texels.assign(p, p + size_t(w) * h * 4);
  }
  static float linear(unsigned char byte) {
    static const auto table = [] {
      std::array<float, 256> t{};
      for (int i = 0; i < 256; ++i) {
        const float x = i / 255.f;
        t[i] = x <= .04045f ? x / 12.92f : powf((x + .055f) / 1.055f, 2.4f);
      }
      return t;
    }();
    return table[byte];
  }
};

// One use of an image by a material: texture coordinates, tiling and transfer.
struct Sampler {
  enum Wrap { Repeat, Clamp, Mirror };
  const Image *image = nullptr;
  int wrap[2] = {Repeat, Repeat};
  float matrix[6] = {1, 0, 0, 0, 1, 0};
  explicit operator bool() const { return image != nullptr; }
  static int fold(int i, int n, int mode) {
    if (mode == Clamp)
      return std::clamp(i, 0, n - 1);
    if (mode == Mirror) {
      i = ((i % (2 * n)) + 2 * n) % (2 * n);
      return i < n ? i : 2 * n - 1 - i;
    }
    return ((i % n) + n) % n;
  }
  V sample(float s, float t, bool color, float *alpha = nullptr) const {
    // Texture coordinates of a broken export must not index out of range.
    float u = matrix[0] * s + matrix[1] * t + matrix[2], v = matrix[3] * s + matrix[4] * t + matrix[5];
    if (!(abs(u) < 1e5f && abs(v) < 1e5f))
      u = v = 0;
    const float x = u * image->w - .5f, y = v * image->h - .5f, fx = fract(x), fy = fract(y);
    const int i = int(floorf(x)), j = int(floorf(y));
    float sum[4] = {};
    for (int k = 0; k < 4; ++k) {
      const float weight = (k & 1 ? fx : 1 - fx) * (k & 2 ? fy : 1 - fy);
      const auto *p = image->pixel(fold(i + (k & 1), image->w, wrap[0]),
                                   fold(j + (k >> 1), image->h, wrap[1]));
      for (int c = 0; c < 3; ++c)
        sum[c] += weight * (color ? Image::linear(p[c]) : p[c] / 255.f);
      sum[3] += weight * (p[3] / 255.f);
    }
    if (alpha)
      *alpha = sum[3];
    return {sum[0], sum[1], sum[2]};
  }
};
} // namespace workbench
