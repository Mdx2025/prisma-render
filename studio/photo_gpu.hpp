#pragma once
#include "photo.hpp"
#include <bit>
#include <iterator>
#include <limits>

namespace workbench {
// PGP1: little-endian 32-bit words. Section offsets are in words, not bytes.
// Keep the header, strides and camera slots in sync with photo.wgsl.
struct PhotoPacket {
  enum Header {
    Magic,
    Words,
    Nodes,
    NodeCount,
    Triangles,
    Objects,
    Materials,
    Textures,
    Maps,
    Lights,
    LightCount,
    Layer,
    Sobol,
    Bounces,
    Marble,
    Environment,
    HeaderSize
  };
  std::vector<uint32_t> words = std::vector<uint32_t>(HeaderSize);
  void put(float f) { words.push_back(std::bit_cast<uint32_t>(f)); }
  void put(V v, float w = 0) {
    for (float f : {v.x, v.y, v.z, w})
      put(f);
  }
  void uint4(uint32_t x, uint32_t y = 0, uint32_t z = 0, uint32_t w = 0) {
    words.insert(words.end(), {x, y, z, w});
  }
  uint32_t offset() const {
    if (words.size() > std::numeric_limits<uint32_t>::max())
      throw std::length_error("Photoreal packet exceeds address space");
    return uint32_t(words.size());
  }
  // Imported images shared by base colour, packed roughness/metal and
  // tangent-space normal samplers. One little-endian RGBA word per texel.
  using Meshes = std::vector<const Mesh *>;
  void packSkins(const Scene &scene, const Meshes &meshes, bool tinted, const Glowing &lights) {
    words[52] = offset();
    std::map<const Image *, uint32_t> images;
    std::vector<std::pair<size_t, const Image *>> slots;
    for (const auto &skin : scene.skins) {
      for (const Sampler *sampler : {&skin.color, &skin.surface, &skin.normal}) {
        if (*sampler)
          slots.emplace_back(words.size(), sampler->image);
        uint4(0, sampler->wrap[0], sampler->wrap[1], 0);
        for (float v : sampler->matrix)
          put(v);
      }
      put(skin.bump);
      put(skin.alpha == Skin::Mask ? skin.cutoff : skin.alpha == Skin::Blend ? -2.f : -1.f);
      put(skin.opacity);
      if (skin.glow)
        slots.emplace_back(words.size(), skin.glow.image);
      uint4(0, skin.glow.wrap[0], skin.glow.wrap[1], 0);
      for (float v : skin.glow.matrix)
        put(v);
      put(skin.emission, lights.power > 0 ? lights.density(skin, 1, 1) : 0);
    }
    for (auto [slot, image] : slots) {
      auto [it, fresh] = images.emplace(image, offset());
      words[slot] = it->second;
      if (fresh) {
        uint4(image->w, image->h);
        for (int y = 0; y < image->h; ++y)
          for (int x = 0; x < image->w; ++x) {
            const auto *t = image->pixel(x, y);
            words.push_back(uint32_t(t[0]) | uint32_t(t[1]) << 8 |
                            uint32_t(t[2]) << 16 | uint32_t(t[3]) << 24);
          }
      }
    }
    words[53] = offset();
    for (const auto *mesh : meshes)
      for (const auto &f : mesh->faces)
        for (int k : {f.a, f.b, f.c}) {
          put(mesh->points[k].attr.y);
          put(mesh->points[k].attr.z);
        }
    if (tinted) {
      words[54] = offset();
      for (const auto *mesh : meshes)
        for (const auto &f : mesh->faces)
          for (int k : {f.a, f.b, f.c})
            put(mesh->tint.empty() ? V(1) : mesh->tint[k]);
    }
    words[55] = offset();
    for (int i = 0; i < 256; ++i)
      put(Image::linear(static_cast<unsigned char>(i)));
  }
  PhotoPacket(const PhotoSet &set, V eye, V target, float fov, const Vapor &vapor) {
    // Derive the actual lens basis on the CPU, including Lens validation.
    (void)set.camera(eye, target, fov);
    const float mm = set.focal ? set.focal : 18 / tanf(rad(fov) * .5f);
    if (set.focal)
      fov = 2 * atanf(18 / set.focal) * 180 / pi;
    if (set.focus)
      target = eye + unit(target - eye) * (.01f * set.focus);
    const V forward = target - eye, right = unit(cross(forward, {0, 1, 0}));
    words[Magic] = 0x31504750u;
    words[Bounces] = uint32_t(set.bounces);
    words[Marble] = uint32_t(set.marble);
    put(eye, set.stop ? .005f * mm / set.stop : 0);
    put(forward, length(forward) * tanf(rad(fov) * .5f));
    put(right, set.exposure);
    put(unit(cross(right, forward)), set.gain);
    put(set.floor, set.radius);
    put(set.front, set.start);
    put({set.curve, set.rough, vapor.density}, vapor.seconds);
    put(vapor.base, vapor.height);

    // Optional PGP1 extension between the camera and BVH. Old packets still
    // start their nodes at word 48. Guides have a separate readback format.
    const bool guides = set.neural || (set.denoise && set.detail);
    const auto &world = *set.world;
    Meshes meshes;
    std::map<const Mesh *, size_t> index;
    auto add = [&](const Mesh *mesh) {
      if (index.try_emplace(mesh, meshes.size()).second)
        meshes.push_back(mesh);
    };
    if (world.flat)
      add(world.flat);
    else
      for (const auto &b : world.bodies)
        add(b.mesh);
    const bool tinted = std::any_of(meshes.begin(), meshes.end(),
                                    [](const Mesh *m) { return !m->tint.empty(); });
    bool imported = tinted;
    for (const auto &skin : set.scene.skins) {
      imported |= skin.color || skin.surface || skin.normal || skin.glow || skin.lit ||
                  skin.alpha != Skin::Opaque;
    }
    const uint32_t flags = uint32_t(set.blue) | uint32_t(guides) << 1 |
                           uint32_t(imported) << 2 | uint32_t(set.sampleClamp != 10) << 3 |
                           uint32_t(set.scene.cutouts) << 4 | uint32_t(set.world->offsetScale() > 0) << 5 |
                           uint32_t(!set.optics.empty()) << 6 | uint32_t(set.nested) << 7 |
                           uint32_t(set.glassRough > 0 || set.dispersion > 0) << 8 |
                           uint32_t(set.sun && set.sun->solid > 0) << 9 |
                           uint32_t(!set.scene.lamps.empty()) << 10 | uint32_t(bool(set.haze)) << 11 |
                           uint32_t(world.instanced()) << 12 | uint32_t(!set.glowing.panels.empty()) << 13 |
                           uint32_t(bool(set.bands)) << 14 | uint32_t(!set.guide.cells.empty()) << 15 |
                           uint32_t(set.noise > 0) << 16 | uint32_t(set.hidePanels) << 17;
    if (set.energy || set.metalEdge || flags || set.seed) {
      uint4(flags, set.seed, 0, std::bit_cast<uint32_t>(set.metalEdge));
      if (imported || set.sampleClamp != 10 || flags >= 64) {
        uint4(0); // 52: skin records, UVs, tints, transfer function
        put(set.sampleClamp);
        uint4(0, std::bit_cast<uint32_t>(set.glassRough), std::bit_cast<uint32_t>(set.dispersion));
        words.resize(64);
        if (set.noise > 0) {
          words.resize(72);
          words[68] = std::bit_cast<uint32_t>(set.noise);
          words[69] = uint32_t(set.edgeSamples);
        } else if (flags & (8192u | 16384u | 32768u))
          words.resize(68);
        if (!set.guide.cells.empty()) {
          words[67] = offset();
          put(set.guide.corner, set.guide.scale);
          for (auto c : set.guide.cells)
            put(c.axis, c.spread);
        }
        if (set.bands) {
          words[66] = offset();
          for (auto w : *set.bands)
            put(w.response, w.shift);
        }
        if (flags & 8192u) {
          words[64] = offset();
          const auto &lights = set.glowing;
          words[65] = uint32_t(lights.panels.size());
          for (size_t i = 0; i < lights.panels.size(); ++i) {
            const auto &p = lights.panels[i];
            // First float sample that can select the following triangle.
            float threshold = float(lights.cdf[i] / lights.power);
            if (double(threshold) * lights.power < lights.cdf[i])
              threshold = std::nextafter(threshold, 2.f);
            put(p.a, threshold);
            put(p.ab, std::bit_cast<float>(uint32_t(p.ink)));
            put(p.ac);
            put(p.ta);
            put(p.tb);
            put(p.tc);
          }
        }
        if (!set.optics.empty()) {
          words[57] = offset();
          for (auto o : set.optics) {
            put({o.nm, o.gradient, o.distance}, o.forward);
            put(o.absorption, 0);
          }
        }
        if (flags & (512u | 1024u | 2048u)) {
          words[60] = offset();
          words[61] = uint32_t(set.scene.lamps.size());
          if (flags & 512u) {
            put(set.sun->toSun, set.sun->cosine);
            put(set.sun->disc(), set.sun->solid);
          } else {
            uint4(0);
            uint4(0);
          }
          put(set.haze.color, set.haze.density);
          put(set.haze.box.lo, set.haze.g);
          put(set.haze.box.hi, float(set.haze.puffs.size()));
          for (auto l : set.scene.lamps) {
            put(l.p, std::bit_cast<float>(uint32_t(l.kind)));
            put(l.direction, l.inner);
            put(l.rgb, l.outer);
          }
          for (const auto &p : set.haze.puffs) {
            put(p.center, p.radius);
            put(V(p.extinction));
          }
        }
        if (imported)
          packSkins(set.scene, meshes, tinted, set.glowing);
      }
      if (set.energy) {
        words[50] = offset();
        for (const auto &row : photo::LayerEnergy::white())
          for (float value : row)
            put(value);
      }
    }
    // Concatenate BLASes without expanding shared geometry. A branch skips
    // nodes; a leaf indexes the triangle table. Keep the flat layout intact.
    std::vector<uint32_t> starts{0};
    uint32_t triangles = 0;
    words[Nodes] = offset();
    for (const Mesh *mesh : meshes) {
      const auto nodes = mesh->linearNodes();
      for (const auto &n : nodes) {
        uint32_t first = n.first + (n.count ? triangles : starts.back());
        put(n.box.lo, std::bit_cast<float>(first));
        put(n.box.hi, std::bit_cast<float>(uint32_t(n.count)));
      }
      starts.push_back(starts.back() + uint32_t(nodes.size()));
      triangles += uint32_t(mesh->faces.size());
    }
    words[NodeCount] = starts.back();
    words[Triangles] = offset();
    for (const Mesh *mesh : meshes)
      for (const auto &f : mesh->faces) {
        const auto &a = mesh->points[f.a], &b = mesh->points[f.b], &c = mesh->points[f.c];
        put(a.p, std::bit_cast<float>(uint32_t(f.kind)));
        put(b.p - a.p);
        put(c.p - a.p);
        put(a.n, a.attr.x);
        put(b.n, b.attr.x);
        put(c.n, c.attr.x);
        put(a.local);
        put(b.local);
        put(c.local);
      }
    if (world.instanced()) {
      // Each 28-word transform carries its original object slot and BLAS
      // range. Local rays keep world t even under a shear or a reflection.
      const uint32_t table = offset();
      for (size_t i = 0; i < world.bodies.size(); ++i) {
        const auto &body = world.bodies[i];
        const auto &t = body.place;
        size_t k = index.at(body.mesh);
        put(t.pos, std::bit_cast<float>(uint32_t(world.owner[i])));
        put(t.normals.x, std::bit_cast<float>(starts[k]));
        put(t.normals.y, std::bit_cast<float>(starts[k + 1]));
        put(t.normals.z, std::bit_cast<float>(uint32_t(t.relief)));
        put(t.axes.x);
        put(t.axes.y);
        put(t.axes.z);
      }
      words[62] = offset();
      auto emit = [&](auto &&self, int node, const Box &box) -> void {
        uint32_t at = offset();
        put(box.lo);
        put(box.hi, std::bit_cast<float>(uint32_t(node < 0)));
        if (node < 0) {
          words[at + 3] = table + 28u * uint32_t(~node);
        } else {
          const auto &fork = world.forks[node];
          for (int i : {0, 1})
            self(self, fork.child[i], fork.box[i]);
          words[at + 3] = offset(); // absolute escape address in the TLAS
        }
      };
      emit(emit, world.forks.empty() ? ~0 : 0, world.all);
      words[63] = offset();
    }
    words[Objects] = offset();
    for (const auto &o : set.scene.objects) {
      put(o.pos, std::bit_cast<float>(uint32_t(o.ink)));
      put(o.axes.x);
      put(o.axes.y);
      put(o.axes.z);
    }
    words[Materials] = offset();
    for (const auto &m : set.scene.palette) {
      put(m.color, m.metal);
      put({m.rough, m.ior, m.anisotropy}, m.coat);
    }
    words[Textures] = offset();
    std::map<const Map *, uint32_t> ids;
    uint32_t id = 1; // 0 = no map
    for (const auto &entry : set.maps.cache)
      ids.emplace(&entry.second, id++);
    auto mapId = [&](const Map *map) { return map ? ids.at(map) : 0; };
    for (const auto &t : set.textures) {
      put(t.u, t.scale);
      put(t.v, t.amount);
      put(t.axis, std::bit_cast<float>(uint32_t(t.pattern)));
      uint4(mapId(t.color), mapId(t.roughness), mapId(t.normal), mapId(t.height));
    }
    words[Maps] = offset();
    uint32_t desc = offset();
    words.resize(words.size() + size_t(id) * 4);
    for (const auto &entry : set.maps.cache) {
      const auto &map = entry.second;
      size_t slot = desc + size_t(ids.at(&map)) * 4;
      words[slot] = offset();
      words[slot + 1] = uint32_t(map.w);
      words[slot + 2] = uint32_t(map.h);
      for (int i = 0; i < map.w * map.h; ++i)
        put(map.texel(i));
    }
    words[Lights] = offset();
    words[LightCount] = uint32_t(set.boxes.size());
    for (const auto &l : set.boxes) {
      put(l.p, l.width);
      put(l.axis, l.height);
      put(l.up);
      put(l.normal);
      put(l.rgb);
    }
    words[Layer] = offset();
    static const photo::LayerEnergy lut;
    auto energy = [&](V e) {
      put(e.x);
      put(e.y);
    };
    for (const auto &row : lut.table)
      for (V e : row)
        energy(e);
    for (V e : lut.average)
      energy(e);
    words[Sobol] = offset();
    static constexpr photo::PathSamples::Table sobol;
    for (const auto &row : sobol.data)
      words.insert(words.end(), std::begin(row), std::end(row));
    if (set.env && set.env->mean) { // 0 = no panorama
      words[Environment] = offset();
      set.env->pack([&](uint32_t word) { words.push_back(word); }, set.blue);
    }
    words[Words] = offset();
  }
};
} // namespace workbench
