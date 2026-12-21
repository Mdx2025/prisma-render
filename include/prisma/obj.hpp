#pragma once
#include "mesh.hpp"
#include <cstddef>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <locale>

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
  out.imbue(std::locale::classic());
  out << std::setprecision(std::numeric_limits<float>::max_digits10);
  for (const auto &v : mesh.points)
    out << "v " << v.p.x << ' ' << v.p.y << ' ' << v.p.z << '\n';
  if (normals) {
    for (const auto &v : mesh.points) {
      V n = unit(v.n);
      out << "vn " << n.x << ' ' << n.y << ' ' << n.z << '\n';
    }
  }
  for (auto f : mesh.faces) {
    out << 'f';
    for (int i : {f.a, f.b, f.c}) {
      out << ' ' << i + 1;
      if (normals)
        out << "//" << i + 1;
    }
    out << '\n';
  }
  out.close();
  if (!out)
    throw std::runtime_error("cannot write " + path.string());
}
} // namespace prisma
