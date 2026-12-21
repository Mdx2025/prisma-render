#pragma once
#include <prisma/studio.hpp>
#include <bit>
namespace prisma::compute {
struct Stream {
  std::vector<uint32_t> words;
  void put(V v, float w) {
    for (float f : {v.x, v.y, v.z, w})
      words.push_back(std::bit_cast<uint32_t>(f));
  }
  Stream(const Mesh &mesh, const std::vector<Softbox> &lights, int frames) {
    static_assert(std::endian::native == std::endian::little && sizeof(float) == 4);
    auto nodes = mesh.linearNodes();
    words = {uint32_t(nodes.size()), uint32_t(mesh.faces.size()), uint32_t(lights.size()),
             uint32_t(frames)};
    words.reserve(4 + 8 * nodes.size() + 24 * mesh.faces.size() + 20 * lights.size() + 8 +
                  12 * frames);
    for (auto &n : nodes) {
      put(n.box.lo, std::bit_cast<float>(uint32_t(n.first)));
      put(n.box.hi, std::bit_cast<float>(uint32_t(n.count)));
    }
    for (auto f : mesh.faces) {
      const auto &a = mesh.points[f.a], &b = mesh.points[f.b], &c = mesh.points[f.c];
      put(a.p, a.local.y);
      put(b.p, b.local.y);
      put(c.p, c.local.y);
      put(a.n, a.attr.x);
      put(b.n, 0);
      put(c.n, 0);
    }
    for (const auto &l : lights) {
      put(l.p, l.width);
      put(l.axis, l.height);
      put(l.up, l.power);
      put(l.normal, l.reflection);
      put(l.rgb, 0);
    }
  }
};
} // namespace prisma::compute
