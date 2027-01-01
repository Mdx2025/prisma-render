#pragma once
#include "sculpt.hpp"
#include <utility>

// Contact in local coordinates (mm). A projector returns the smallest outward
// correction it knows, or zero outside. The rigid solver only sees this contract.
namespace prisma::dynamics {
struct Pose {
  V origin;
  Basis basis;
  V inverseVector(V p) const { return {dot(p, basis.x), dot(p, basis.y), dot(p, basis.z)}; }
  V local(V p) const { return inverseVector(p - origin); }
  V world(V p) const { return origin + basis(p); }
};

inline Basis rotated(Basis b, V rotation) {
  float a = length(rotation);
  if (a < 1e-10f)
    return b;
  V axis = rotation / a;
  auto turnAxis = [&](V p) {
    return p * cosf(a) + cross(axis, p) * sinf(a) + axis * (dot(axis, p) * (1 - cosf(a)));
  };
  V x = unit(turnAxis(b.x)), z = unit(cross(x, turnAxis(b.y)));
  return {x, cross(z, x), z};
}

struct RigidBody {
  Pose pose;
  V center, velocity, omega; // local centre of mass; world velocities in mm/s and rad/s
  float mass = 1;            // kg
  V inertia{1};              // principal moments (kg mm²) in the body frame
  V com() const { return pose.world(center); }
  V inverseInertia(V v) const { return pose.basis(pose.inverseVector(v) / inertia); }
  void move(V translation, V rotation) {
    V next = com() + translation;
    pose.basis = rotated(pose.basis, rotation);
    pose.origin = next - pose.basis(center);
  }
  void validate() const {
    sculpt::check(mass > 0 && mass <= 1e6f && inertia.x > 0 && inertia.y > 0 && inertia.z > 0 &&
                      std::isfinite(inertia.x + inertia.y + inertia.z),
                  "invalid mass or inertia");
  }
};

struct Ring {
  float height, radius;
};

// Closed surface of revolution. Search in the meridian plane, not a bounding
// sphere: a taper, shoulder and flat seat must generate different normals.
class RevolvedContact {
  std::vector<Ring> rings;
  float radius = 0;

public:
  explicit RevolvedContact(std::vector<Ring> profile) : rings(std::move(profile)) {
    sculpt::check(rings.size() >= 2 && rings.front().height < rings.back().height,
                  "expected a bottom and top");
    float previous = rings.front().height;
    for (auto [h, r] : rings) {
      sculpt::check(h >= previous && abs(h) <= 1e6f && r > 0 && r <= 1e6f,
                    "invalid collision profile");
      previous = h;
      radius = max(radius, r);
    }
  }
  V operator()(V p, float gap) const {
    float lo = rings.front().height, hi = rings.back().height, rsq = sq(p.x) + sq(p.z);
    if (p.y < lo - gap || p.y > hi + gap || rsq > sq(radius + gap))
      return {};
    float r = sqrtf(rsq);
    V outward = r > eps ? V(p.x, 0, p.z) / r : V(1, 0, 0);
    float best = 1e30f, dr = 0, dy = 0;
    bool inside = false;
    Ring a{lo, 0};
    V normal;
    auto segment = [&](Ring b) {
      float w = b.radius - a.radius, h = b.height - a.height;
      if (a.height <= p.y && p.y < b.height && r < a.radius + w * ((p.y - a.height) / h))
        inside = true;
      float d = w * w + h * h;
      if (d > 0) {
        float k = sat(((r - a.radius) * w + (p.y - a.height) * h) / d);
        float x = a.radius + k * w - r, y = a.height + k * h - p.y;
        if (x * x + y * y < best) {
          best = x * x + y * y;
          dr = x;
          dy = y;
          normal = (outward * h - V(0, w, 0)) / sqrtf(d);
        }
      }
      a = b;
    };
    for (auto b : rings)
      segment(b);
    segment({hi, 0});
    if (!inside && best >= gap * gap)
      return {};
    V delta = outward * dr + V(0, dy, 0);
    return best < 1e-12f ? normal * gap : delta * (1 + (inside ? gap : -gap) / sqrtf(best));
  }
};

// Sample the parity of a closed mesh once in body space. Three crossings
// votes avoid rays landing on a shared edge. A 26-neighbour distance sweep
// retains concavities at grid resolution, independent of triangle winding.
class MeshContact {
  V start;
  float cell;
  int n;
  std::vector<float> field;
  int id(int i, int j, int k) const { return (k * n + j) * n + i; }
  float sample(V v) const {
    int x = int(v.x), y = int(v.y), z = int(v.z);
    auto row = [&](int j, int k) {
      return mix(field[id(x, j, k)], field[id(x + 1, j, k)], v.x - x);
    };
    auto plane = [&](int k) { return mix(row(y, k), row(y + 1, k), v.y - y); };
    return mix(plane(z), plane(z + 1), v.z - z);
  }

public:
  // Supply a built mesh, without a world transform. Reserve an extra
  // exterior band for queries with a gap larger than two voxels.
  MeshContact(const Mesh &mesh, int resolution = 64, float clearance = 0) {
    sculpt::check(resolution >= 12 && resolution <= 192 && !mesh.faces.empty() && clearance >= 0,
                  "invalid contact grid");
    Box bounds;
    for (auto &v : mesh.points)
      bounds.add(v.p);
    V extent = bounds.hi - bounds.lo;
    cell = max({extent.x, extent.y, extent.z}) / resolution;
    sculpt::check(cell > eps && std::isfinite(cell), "collapsed contact mesh");
    sculpt::check(clearance <= cell * resolution, "mesh clearance exceeds the load extent");
    n = resolution + 8 + 2 * max(0, int(ceilf(clearance / cell)) - 2);
    sculpt::check(n <= 320, "reduce the contact clearance or grid resolution");
    start = (bounds.lo + bounds.hi) * .5f - V(.5f * (n - 1) * cell);
    std::vector<unsigned char> votes(n * n * n);
    for (int axis = 0; axis < 3; axis++) {
      auto perm = [axis](float a, float b, float c) {
        return axis == 0 ? V(a, b, c) : axis == 1 ? V(c, a, b) : V(b, c, a);
      };
      V d = perm(1, 0, 0);
      for (int i = 0; i < n; i++)
        for (int j = 0; j < n; j++) {
          V p = start + perm(0, i + .00031f, j - .00017f) * cell;
          float cursor = 0;
          bool inside = false;
          int x = 0;
          while (x < n) {
            auto hit = mesh.trace({p + d * cursor, d});
            float end = mesh.contains(hit) ? cursor + hit.t : n * cell;
            while (x < n && x * cell <= end) {
              V pos = perm(x++, i, j);
              votes[id(int(pos.x), int(pos.y), int(pos.z))] += inside;
            }
            inside = !inside;
            cursor = end + max(.001f * cell, .0001f);
          }
        }
    }
    field.assign(votes.size(), float(n));
    int count = 0;
    for (int k = 1; k < n - 1; k++)
      for (int j = 1; j < n - 1; j++)
        for (int i = 1; i < n - 1; i++) {
          int a = id(i, j, k);
          count += votes[a] >= 2;
          for (int off : {1, -1, n, -n, n * n, -n * n})
            if ((votes[a] >= 2) != (votes[a + off] >= 2))
              field[a] = .5f;
        }
    sculpt::check(count > 0, "no interior in mesh collider");
    for (int pass : {1, -1}) {
      int begin = pass == 1 ? 1 : n - 2, end = pass == 1 ? n - 1 : 0;
      for (int k = begin; k != end; k += pass)
        for (int j = begin; j != end; j += pass)
          for (int i = begin; i != end; i += pass) {
            int a = id(i, j, k);
            for (int z = -1; z <= 1; z++)
              for (int y = -1; y <= 1; y++)
                for (int x = -1; x <= 1; x++) {
                  int b = id(i + x, j + y, k + z);
                  if ((a - b) * pass > 0)
                    field[a] = min(field[a], field[b] + sqrtf(float(x * x + y * y + z * z)));
                }
          }
    }
    for (size_t i = 0; i < field.size(); i++)
      if (votes[i] >= 2)
        field[i] = -field[i];
  }
  float spacing() const { return cell; }
  V operator()(V p, float gap) const {
    V q = (p - start) / cell;
    if (!std::isfinite(q.x + q.y + q.z))
      throw std::invalid_argument("invalid mesh query");
    if (min({q.x, q.y, q.z}) < 1 || max({q.x, q.y, q.z}) >= n - 2)
      return {};
    float depth = gap - sample(q) * cell;
    if (depth <= 0)
      return {};
    auto grad = [&](V d) { return sample(q + d) - sample(q - d); };
    V g(grad({.5f, 0, 0}), grad({0, .5f, 0}), grad({0, 0, .5f}));
    return (length(g) > eps ? unit(g) : V(0, -1, 0)) * depth;
  }
};
} // namespace prisma::dynamics
