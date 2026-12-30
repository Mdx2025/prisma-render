#pragma once
#include "photo.hpp"
#include <map>
#include <optional>
#include <string_view>

namespace workbench {
// The cloth lattice, magnetic height field and membrane keep vertex order
// as they move. A marching liquid surface does not, even on two frames with
// the same vertex count. Identify a simulation by the same fields as its
// checkpoint, omitting just the tick; do not assume arbitrary meshes match.
class VertexHistory {
  using Tracks = std::map<const Mesh *, std::string>;
  Tracks previous;
  std::vector<int> offset;

  static Tracks tracks(const PhotoSet &set) {
    Tracks result;
    if (set.world != &set.scene.world)
      return result; // Displacement can split and add vertices.
    for (const auto &[key, shape] : set.scene.cache) {
      std::string_view name = key;
      name.remove_prefix(std::min(name.size(), name.find_first_not_of(' ')));
      if (!name.starts_with("ferrofluid ") && !name.starts_with("cloth ") &&
          !name.starts_with("membrane "))
        continue;
      Reader fields(key);
      const auto kind = fields.read<std::string>();
      const int resolution = fields.count();
      fields.count(); // Simulation tick.
      result.emplace(shape.get(), kind + " " + std::to_string(resolution) +
                                      key.substr(size_t(fields.input.tellg())));
    }
    return result;
  }

public:
  void prepare(const PhotoSet &set, const std::vector<Instance> &before) {
    auto now = tracks(set);
    const auto &objects = set.scene.objects;
    offset.assign(objects.size(), -1);
    size_t base = 0;
    for (size_t id = 0; id < objects.size(); ++id) {
      const Mesh *current = objects[id].shape.get();
      if (id < before.size() && now.contains(current)) {
        const Mesh *old = before[id].shape.get();
        if (previous.contains(old) && previous.at(old) == now.at(current) &&
            old->points.size() == current->points.size())
          offset[id] = set.world->instanced() ? 0 : int(base);
      }
      base += current->points.size();
    }
    previous = std::move(now);
  }

  // A BVH build permutes faces, not vertices. Use the actual hit triangle,
  // including a reflection's winding, never the old triangle with the same id.
  std::optional<V> project(const World &world, const Contact &hit, int id,
                           const Instance &old) const {
    const int start = offset[id];
    if (start < 0)
      return {};
    const auto &face = world.mesh(hit).faces[hit.id];
    const auto &points = old.shape->points;
    auto local = [&](int i) { return i >= start && size_t(i - start) < points.size(); };
    if (!local(face.a) || !local(face.b) || !local(face.c))
      return {};
    const V q = points[face.a - start].p * (1 - hit.u - hit.v) +
                points[face.b - start].p * hit.u + points[face.c - start].p * hit.v;
    return (old.axes(q) + old.pos) * .01f;
  }
};
} // namespace workbench
