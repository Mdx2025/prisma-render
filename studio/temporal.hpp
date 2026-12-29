#pragma once
#include "photo.hpp"
#include <prisma/reconstruct.hpp>
#include <optional>

namespace workbench {
// History lives only between the explicit start/end of a take. Reproject the
// last pinhole pose of each shutter. Deformation has no rigid correspondence:
// invalidate those pixels instead of dragging their old illumination along.
class TakeHistory {
  std::optional<Lens> camera;
  std::vector<Instance> previous;
  // A rigid point is not a rigid highlight. Limit history to a few frames,
  // especially on glossy moving surfaces, and gate light changes against
  // the measured per-pixel noise rather than a spatial edge estimate.
  reconstruct::TemporalAccumulator accumulator{[] {
    reconstruct::TemporalConfig cfg;
    cfg.alpha_min = .45f;
    cfg.max_history = 3;
    cfg.depth_rel_threshold = .035f;
    cfg.normal_cos_threshold = .94f;
    cfg.clamp_sigma = 1;
    // A 0.002 absolute floor can keep a bright filament visible in a
    // nearly black studio after it has moved away.
    cfg.clamp_min_margin = .00001f;
    cfg.outlier_sigma = 2;
    return cfg;
  }()};

public:
  uint64_t accepted = 0, moving = 0;
  void accumulate(Frame &frame, int w, int workers, const PhotoSet &set, const Lens &guide,
                  std::vector<float> uncertainty) {
    reconstruct::FrameBuffers now;
    now.variance = std::move(uncertainty);
    const int rows = int(frame.linear.size() / w);
    now.width = w;
    now.height = rows;
    now.beauty = std::move(frame.linear);
    const size_t n = now.beauty.size();
    now.depth.resize(n);
    now.normal.resize(n);
    now.instance_id.resize(n);
    now.motion.assign(n, {float(2 * w), float(2 * rows)});
    const auto &objects = set.scene.objects;
    std::vector<Placement> local;
    for (const auto &o : objects)
      local.emplace_back(o.pos, o.axes);
    std::vector<int> motion(rows);
    prisma::detail::parallelRows(rows, workers, [&](int y) {
      for (int x = 0; x < w; ++x) {
        int i = y * w + x;
        Ray ray = guide.ray((x + .5f) / w, (y + .5f) / rows, {0, 0});
        V g;
        const float ground = set.plane(ray, &g);
        auto h = set.scene.trace(*set.world, ray, ground, 0);
        const float t = min(ground, h.t);
        // Never borrow a moving sky, an offscreen point, or a previous
        // object's shade. A clear floor is a stationary world-space receiver.
        if (!(t < 1e14f))
          continue;
        V p = ray.at(t);
        now.depth[i] = t;
        if (h.id >= 0) {
          const int id = set.world->object(h);
          const auto &o = objects[id];
          now.instance_id[i] = id + 2;
          now.normal[i] = set.world->sample(h).n;
          if (size_t(id) >= previous.size() || o.shape != previous[id].shape ||
              o.ink != previous[id].ink || local[id].flat() || set.scene.palette[o.ink].ior > 1)
            continue;
          const auto &old = previous[id];
          p = (old.axes(local[id].local(p * 100 - o.pos)) + old.pos) * .01f;
        } else {
          now.normal[i] = g;
          now.instance_id[i] = 1;
        }
        if (camera) {
          const auto q = camera->project(p);
          if (q.z > 0) {
            const float dx = x + .5f - w * q.x, dy = y + .5f - rows * q.y;
            if (std::abs(dx) + std::abs(dy) > .01f)
              ++motion[y];
            now.motion[i] = {dx, dy};
          }
        }
      }
    });
    reconstruct::TemporalStats stats;
    frame.linear = accumulator.accumulate(now, &stats).beauty;
    accepted += stats.valid_pixels;
    for (auto count : motion)
      moving += count;
    previous = objects;
    camera = guide;
  }
};
} // namespace workbench
