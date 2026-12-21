#pragma once
#include "mesh.hpp"
#include <cstddef>
#include <filesystem>
#include <fstream>
#include <charconv>
#include <limits>

namespace prisma {
// Geometry only. A mesh need not have a BVH. If normals are incomplete,
// leave them out rather than exporting zero vectors or inventing smoothing.
inline void writeObj(const Mesh &mesh, const std::filesystem::path &path) {
  if (mesh.faces.empty())
    throw std::invalid_argument("cannot export an empty mesh");
  bool normals = true;
  for (const auto &v : mesh.points) {
    if (!std::isfinite(v.p.x) || !std::isfinite(v.p.y) || !std::isfinite(v.p.z))
      throw std::invalid_argument("non-finite OBJ position");
    float size = dot(v.n, v.n);
    normals = normals && std::isfinite(size) && size >= 1.e-8f;
  }
  for (auto f : mesh.faces)
    for (int i : {f.a, f.b, f.c})
      if (i < 0 || static_cast<std::size_t>(i) >= mesh.points.size())
        throw std::invalid_argument("invalid OBJ index");

  std::ofstream out(path);
  // Format one record at a time, without locale facets per coordinate.
  // max_digits10 and general format match the previous defaultfloat output.
  char line[128];
  auto append = [&](char *p, auto value, auto... format) {
    // Leave enough space for separators (including "//") and the newline.
    char *last = line + sizeof(line) - 3;
    if (p >= last)
      throw std::runtime_error("OBJ record too long");
    auto part = std::to_chars(p, last, value, format...);
    if (part.ec != std::errc{})
      throw std::runtime_error("OBJ record too long");
    return part.ptr;
  };
  auto vector = [&](V v, bool normal) {
    char *p = line;
    *p++ = 'v';
    if (normal)
      *p++ = 'n';
    for (int i = 0; i < 3; ++i) {
      *p++ = ' ';
      p = append(p, v[i], std::chars_format::general, std::numeric_limits<float>::max_digits10);
    }
    *p++ = '\n';
    out.write(line, p - line);
  };
  for (const auto &v : mesh.points)
    vector(v.p, false);
  if (normals)
    for (const auto &v : mesh.points)
      vector(unit(v.n), true);
  for (auto f : mesh.faces) {
    char *p = line;
    *p++ = 'f';
    for (int i : {f.a, f.b, f.c}) {
      *p++ = ' ';
      auto index = unsigned(i) + 1;
      p = append(p, index);
      if (normals) {
        *p++ = '/';
        *p++ = '/';
        p = append(p, index);
      }
    }
    *p++ = '\n';
    out.write(line, p - line);
  }
  out.close();
  if (!out)
    throw std::runtime_error("cannot write " + path.string());
}
} // namespace prisma
