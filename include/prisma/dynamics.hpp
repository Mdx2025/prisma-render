#pragma once
#include "sculpt.hpp"
#include <map>

// Small, deterministic CPU studies in millimetres and seconds. No global state:
// scrubbing backwards and rendering a frame in isolation take the same path.
namespace prisma::dynamics {
using sculpt::check;
struct Ball {
  V center;
  float radius;
};
inline void validateStep(float dt, V acceleration, float floor, const std::vector<Ball> &objects) {
  check(dt > 0 && dt <= 1 && abs(floor) <= 100000 && dot(acceleration, acceleration) <= 3.e10f &&
            objects.size() <= 16,
        "invalid simulation step");
  for (auto b : objects)
    check(b.radius > 0 && b.radius <= 100000 && dot(b.center, b.center) <= 3.e10f,
          "invalid collider");
}
inline V outside(V p, Ball b) {
  V d = p - b.center;
  float r = length(d);
  if (r >= b.radius)
    return p;
  return b.center + (r > 1.e-6f ? d / r : V(0, 1, 0)) * b.radius;
}
struct Link {
  int a, b;
  float rest, weight;
};
struct Cloth {
  std::vector<V> p, prev;
  std::vector<bool> fixed;
  std::vector<Link> links;
  int columns, rows;
  bool loop;
  int id(int i, int j) const { return j * columns + i % columns; }

  // A rectangular sheet in XZ, a hanging flag or a closed, flared skirt.
  Cloth(int nx, int ny, float width, float drop, int pattern, float flare)
      : columns(nx), rows(ny), loop(pattern == 2) {
    check(nx >= 6 && nx <= 512 && ny >= 3 && ny <= 512 && pattern >= 0 && pattern <= 2 &&
              width >= 1 && width <= 1e6f && drop >= 1 && drop <= 1e6f && flare >= .2f &&
              flare <= 4,
          "invalid cloth pattern");
    for (int j = 0; j < ny; j++)
      for (int i = 0; i < nx; i++) {
        float u = float(i) / (loop ? nx : nx - 1), v = float(j) / (ny - 1);
        float a = tau * u, r = width * .5f * mix(1.f, flare, v) * (1 + .05f * v * cosf(8 * a));
        if (loop)
          p.emplace_back(r * cosf(a), -drop * v, .84f * r * sinf(a));
        else if (pattern == 1)
          p.emplace_back((u - .5f) * width, -drop * v, .025f * width * sinf(4 * a));
        else
          p.emplace_back((u - .5f) * width, 0, (v - .5f) * drop);
        fixed.push_back(j == 0 && pattern != 0);
      }
    prev = p;
    for (int j = 0; j < ny; j++)
      for (int i = 0; i < nx; i++) {
        auto link = [&](int x, int y, float stiffness) {
          if ((!loop && x >= nx) || y >= ny)
            return;
          int a = id(i, j), b = id(x, y);
          links.push_back({a, b, length(p[a] - p[b]), stiffness});
        };
        link(i + 1, j, 1);
        link(i, j + 1, 1);
        link(i + 1, j + 1, .65f);
        if (j)
          link(i + 1, j - 1, .65f);
        link(i + 2, j, .25f);
        link(i, j + 2, .25f);
      }
  }
  // A deterministic vertex contact pass, not continuous triangle collision.
  // Exclude the one-ring, including the wrapped seam of a closed skirt.
  void separate(float thickness) {
    using Cell = std::array<int64_t, 3>;
    std::map<Cell, std::vector<int>> cells;
    for (int i = 0; i < int(p.size()); ++i) {
      Cell cell;
      for (int k = 0; k < 3; ++k) {
        const double u = double(p[i][k]) / thickness;
        check(std::abs(u) < 1e16, "cloth contact out of range");
        cell[k] = int64_t(std::floor(u));
      }
      for (int z = -1; z <= 1; ++z)
        for (int y = -1; y <= 1; ++y)
          for (int x = -1; x <= 1; ++x) {
            auto bucket = cells.find({cell[0]+x, cell[1]+y, cell[2]+z});
            if (bucket == cells.end())
              continue;
            for (int j : bucket->second) {
              int dx = abs(i % columns - j % columns);
              if (loop)
                dx = min(dx, columns - dx);
              if (dx <= 1 && abs(i / columns - j / columns) <= 1)
                continue;
              const int free = !fixed[i] + !fixed[j];
              V d = p[i] - p[j];
              const float l = length(d);
              if (!free || l >= thickness)
                continue;
              V dp = (l < 1.e-6f ? V(0, 1, 0) : d/l) * ((thickness-l)/free);
              if (!fixed[i])
                p[i] += dp;
              if (!fixed[j])
                p[j] += -dp;
            }
          }
      cells[cell].push_back(i);
    }
  }
  void advance(float dt, V acceleration, float floor, const std::vector<Ball> &obstacles,
               V wind = {}, float drag = 0, float thickness = 0) {
    validateStep(dt, acceleration, floor, obstacles);
    check(dot(wind, wind) <= 3.e10f && drag >= 0 && drag <= 1, "invalid cloth wind");
    check(thickness == 0 || (thickness >= .001f && thickness <= 1000), "invalid cloth thickness");
    // Drag acts on relative velocity normal to each patch, on both sides.
    std::vector<V> impulse;
    if (drag > 0) {
      impulse.resize(p.size());
      for (int y = 0; y < rows; ++y)
        for (int x = 0; x < columns; ++x) {
          int i = id(x, y);
          V a = p[id(loop ? x + 1 : min(columns - 1, x + 1), y)] -
                p[id(loop ? x + columns - 1 : max(0, x - 1), y)];
          V b = p[id(x, min(rows - 1, y + 1))] - p[id(x, max(0, y - 1))];
          V normal = cross(a, b);
          if (length(normal) > 1.e-7f) {
            normal = unit(normal);
            impulse[i] = normal * (drag * dot(wind * dt - (p[i] - prev[i]), normal));
          }
        }
    }
    for (size_t i = 0; i < p.size(); i++) {
      if (fixed[i])
        continue;
      V old = p[i];
      p[i] += (p[i] - prev[i]) * .99f + acceleration * (dt * dt);
      if (drag > 0)
        p[i] += impulse[i];
      prev[i] = old;
    }
    for (int pass = 0; pass < 6; pass++) {
      for (auto l : links) {
        V d = p[l.b] - p[l.a];
        float dist = length(d);
        int free = !fixed[l.a] + !fixed[l.b];
        if (dist < 1e-6f || free == 0)
          continue;
        V dp = d * ((dist - l.rest) * l.weight / (dist * free));
        if (!fixed[l.a])
          p[l.a] += dp;
        if (!fixed[l.b])
          p[l.b] += -dp;
      }
      if (thickness > 0 && (pass == 2 || pass == 5))
        separate(thickness);
      for (size_t i = 0; i < p.size(); i++) {
        if (fixed[i])
          continue;
        for (auto b : obstacles)
          p[i] = outside(p[i], b);
        p[i].y = max(floor, p[i].y);
      }
    }
  }
  Mesh mesh() const {
    Mesh m;
    for (auto v : p)
      m.put(v);
    for (int j = 0; j + 1 < rows; j++)
      for (int i = 0; i < columns - !loop; i++) {
        int a = id(i, j), b = id(i + 1, j), c = id(i + 1, j + 1), d = id(i, j + 1);
        if (loop)
          m.quad(a, b, c, d, Solid);
        else
          m.quad(a, d, c, b, Solid);
      }
    sculpt::normals(m);
    return m;
  }
};

// Equal-mass, position-based liquid. Project excess local density using
// compact kernels. Free surfaces are not pulled toward an artificial target.
class Liquid {
  using Cell = std::array<int, 3>;
  static unsigned bucket(Cell c) { return grid(c[0], c[1], c[2]) & 2047u; }
  float h, spacing;
  std::vector<V> velocity;
  float rest = 0;
  // Reduced enthalpy model. Heat capacity is constant, so latent heat is
  // expressed as the equivalent temperature rise in kelvins. A partially
  // molten sample moves less; dry solid is anchored, not a rigid-body solve.
  float melt = 0, latent = 0, air = 0, plate = 0, transfer = 0, coupling = 0;
  std::vector<float> heat;
  float temperature(size_t i) const {
    return heat[i] - std::clamp(heat[i] - melt, 0.f, latent);
  }
  void exchangeHeat(float dt, float floor, const std::vector<std::vector<int>> &nearby) {
    std::vector<float> flux(heat.size());
    const float conduction = 1 - expf(-coupling * dt);
    for (size_t i = 0; i < p.size(); ++i) {
      const float theta = temperature(i);
      // A hot plate affects the first few particle layers. Diffusion across
      // a pair is conservative; only this external source changes net heat.
      float blend = expf(-max(0.f, p[i].y - floor - spacing * .5f) / spacing);
      float target = air + (plate - air) * blend;
      flux[i] += (target - theta) * (1 - expf(-transfer * dt));
      for (int j : nearby[i]) {
        if (size_t(j) <= i)
          continue;
        float q = kernel((p[i] - p[j]) / h) * conduction * (temperature(j) - theta) /
                  float(max(nearby[i].size(), nearby[j].size()));
        flux[i] += q;
        flux[j] -= q;
      }
    }
    for (size_t i = 0; i < p.size(); ++i)
      heat[i] += flux[i];
  }
  Cell cell(V v) const {
    check(dot(v, v) < 1.e16f, "liquid moved outside working volume");
    return {int(floorf(v.x / h)), int(floorf(v.y / h)), int(floorf(v.z / h))};
  }
  float kernel(V d) const {
    float q = max(0.f, 1 - dot(d, d));
    return q * q * q;
  }
  V grad(V d) const { return d * (-6 * sq(max(0.f, 1 - dot(d, d)))); }

public:
  std::vector<V> p;
  Liquid(int n, float pitch, V initial) : h(pitch * 1.85f), spacing(pitch) {
    check(n >= 2 && n <= 48 && pitch >= 1 && pitch <= 1000 && dot(initial, initial) <= 3.e10f,
          "invalid liquid lattice");
    for (int k = -1; k <= 1; k++)
      for (int j = -1; j <= 1; j++)
        for (int i = -1; i <= 1; i++)
          rest += kernel(V(i, j, k) * (pitch / h));
    for (int k = 0; k < n; k++)
      for (int j = 0; j < n; j++)
        for (int i = 0; i < n; i++) {
          V v = V(i, j, k) - V(.5f * (n - 1));
          p.push_back(v * pitch);
          velocity.push_back(initial);
        }
  }
  void thermal(float initialC, float meltC, float latentK, float airC, float plateC,
               float transferPerSecond, float diffusionPerSecond) {
    check(abs(initialC) <= 500 && abs(meltC) <= 500 && abs(airC) <= 500 && abs(plateC) <= 500 &&
              latentK > 0 && latentK <= 1000 && transferPerSecond >= 0 && transferPerSecond <= 100 &&
              diffusionPerSecond >= 0 && diffusionPerSecond <= 100,
          "invalid thermal configuration");
    melt = meltC;
    latent = latentK;
    air = airC;
    plate = plateC;
    transfer = transferPerSecond;
    coupling = diffusionPerSecond;
    heat.assign(p.size(), initialC + (initialC > meltC ? latentK : 0.f));
  }
  float fraction(size_t i) const {
    return heat.empty() ? 1.f : std::clamp((heat.at(i) - melt) / latent, 0.f, 1.f);
  }
  void advance(float dt, V acceleration, float floor, float halfWidth,
               const std::vector<Ball> &obstacles, float viscosity = 0) {
    validateStep(dt, acceleration, floor, obstacles);
    check(viscosity >= 0 && viscosity <= 1, "invalid liquid viscosity");
    check(halfWidth > 0 && halfWidth <= 100000 && p.size() == velocity.size(),
          "invalid liquid tank");
    check(heat.empty() || heat.size() == p.size(), "thermal particle count changed");
    auto old = p;
    auto confine = [&](V x) {
      for (auto b : obstacles)
        x = outside(x, {b.center, b.radius + .5f * spacing});
      x.y = max(floor + .5f * spacing, x.y);
      x.x = std::clamp(x.x, -halfWidth, halfWidth);
      x.z = std::clamp(x.z, -halfWidth, halfWidth);
      return x;
    };
    for (size_t i = 0; i < p.size(); i++) {
      V travel = (velocity[i] + acceleration * dt) * dt;
      p[i] = confine(p[i] + (heat.empty() ? travel : travel * sq(fraction(i))));
    }
    std::vector<float> lambda(p.size());
    std::vector<V> delta(p.size());
    std::vector<std::vector<int>> nearby(p.size());
    // A bounded hash grid avoids a heap allocation per cell per pass.
    // Insert backwards to preserve ascending particle order within
    // each cell, including when two different cells share a bucket.
    std::vector<Cell> cells(p.size());
    std::vector<int> next(p.size());
    std::array<int, 2048> heads;
    for (int pass = 0; pass < 3; pass++) {
      heads.fill(-1);
      for (int i = int(p.size()) - 1; i >= 0; --i) {
        cells[i] = cell(p[i]);
        auto &head = heads[bucket(cells[i])];
        next[i] = head;
        head = i;
      }
      for (int i = 0; i < int(p.size()); i++) {
        auto c = cells[i];
        float rho = 1, denom = 0;
        V sum;
        nearby[i].clear();
        for (int z = c[2] - 1; z <= c[2] + 1; z++)
          for (int y = c[1] - 1; y <= c[1] + 1; y++)
            for (int x = c[0] - 1; x <= c[0] + 1; x++) {
              Cell query{x, y, z};
              for (int j = heads[bucket(query)]; j >= 0; j = next[j]) {
                if (j == i || cells[j] != query)
                  continue;
                V d = (p[i] - p[j]) / h;
                if (dot(d, d) >= 1)
                  continue;
                nearby[i].push_back(j);
                rho += kernel(d);
                V g = grad(d);
                sum += g;
                denom += dot(g, g);
              }
            }
        lambda[i] = -max(0.f, rho - rest) / (.1f + denom + dot(sum, sum));
      }
      for (size_t i = 0; i < p.size(); i++) {
        V dp;
        for (int j : nearby[i]) {
          V d = (p[i] - p[j]) / h;
          dp += grad(d) * (lambda[i] + lambda[j] - .005f * sq(kernel(d)));
        }
        delta[i] = dp * (h / max(1.f, 5 * length(dp)));
      }
      for (size_t i = 0; i < p.size(); i++)
        p[i] = confine(p[i] + (heat.empty() ? delta[i] : delta[i] * sq(fraction(i))));
    }
    for (size_t i = 0; i < p.size(); i++) {
      V v = (p[i] - old[i]) / dt;
      velocity[i] = v * (.993f / max(1.f, length(v) * dt / spacing));
    }
    if (viscosity > 0) {
      // Pairwise symmetric exchanges conserve linear momentum. Reuse the
      // final density neighbourhood; do not smooth across empty space.
      std::fill(delta.begin(), delta.end(), V());
      for (size_t i = 0; i < p.size(); ++i)
        for (int j : nearby[i]) {
          if (size_t(j) <= i)
            continue;
          float w = kernel((p[i] - p[j]) / h);
          float scale = viscosity * w / float(max(nearby[i].size(), nearby[j].size()));
          V impulse = (velocity[j] - velocity[i]) * scale;
          delta[i] += impulse;
          delta[j] += -impulse;
        }
      for (size_t i = 0; i < p.size(); ++i)
        velocity[i] += delta[i];
    }
    if (!heat.empty())
      exchangeHeat(dt, floor, nearby);
  }
  Mesh mesh(int resolution, float kernelRadius = 1.26f) const {
    check(kernelRadius >= 1 && kernelRadius <= 2.5f, "invalid liquid surface radius");
    const float radius = kernelRadius * spacing;
    Box box;
    for (V v : p) {
      box.add(v - V(max(h, radius)));
      box.add(v + V(max(h, radius)));
    }
    // For broad reconstruction kernels normalize the iso-value by volume.
    float scale = kernelRadius / 1.26f;
    sculpt::Grid surface(box, resolution, .38f * scale * scale * scale);
    for (V v : p)
      surface.splat(v, radius);
    return surface.surface();
  }
};
} // namespace prisma::dynamics
