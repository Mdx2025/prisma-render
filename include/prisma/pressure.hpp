#pragma once
#include "dynamics.hpp"
#include <map>

// A closed elastic membrane. Volume is a constraint in mm^3; pressure here
// controls a target volume ratio, not a calibrated gas equation of state.
namespace prisma::dynamics {
class Membrane {
  std::vector<V> p, previous, gradient;
  std::vector<std::array<int, 3>> triangles;
  std::vector<Link> edges;
  float radius, targetRatio, compliance, inflation, baseVolume;
  int step = 0;

  double volumeAndGradient() {
    std::fill(gradient.begin(), gradient.end(), V{});
    V origin;
    for (auto a : p)
      origin += a;
    origin = origin / float(p.size());
    double v = 0;
    for (auto [i, j, k] : triangles) {
      V a = p[i] - origin, b = p[j] - origin, c = p[k] - origin;
      v += dot(a, cross(b, c));
      gradient[i] += cross(b, c) / 6;
      gradient[j] += cross(c, a) / 6;
      gradient[k] += cross(a, b) / 6;
    }
    return v / 6;
  }

public:
  Membrane(int subdivisions, float r, float pressure, float stiffness, float inflateSeconds,
           V velocity = {})
      : radius(r), targetRatio(pressure), compliance(1 - stiffness), inflation(inflateSeconds) {
    check(subdivisions >= 0 && subdivisions <= 5 && r >= 1 && r <= 10000 && pressure >= .5f &&
              pressure <= 1.5f && stiffness >= .01f && stiffness <= 1 && inflateSeconds >= 0 &&
              inflateSeconds <= 600 && dot(velocity, velocity) <= 3.e10f,
          "invalid membrane");
    // Subdivide one welded, outward-facing octahedron. A shared edge must
    // create only one midpoint, including across the original eight faces.
    p = {{1, 0, 0}, {0, 0, 1}, {-1, 0, 0}, {0, 0, -1}, {0, 1, 0}, {0, -1, 0}};
    for (int i = 0; i < 4; ++i) {
      triangles.push_back({4, (i + 1) % 4, i});
      triangles.push_back({5, i, (i + 1) % 4});
    }
    for (int level = 0; level < subdivisions; ++level) {
      std::map<std::pair<int, int>, int> midpoints;
      auto between = [&](int a, int b) {
        auto [it, added] = midpoints.emplace(std::minmax(a, b), int(p.size()));
        if (added)
          p.push_back(unit(p[a] + p[b]));
        return it->second;
      };
      auto old = std::move(triangles);
      triangles.clear();
      for (auto [a, b, c] : old) {
        int d = between(a, b), e = between(b, c), f = between(c, a);
        triangles.insert(triangles.end(), {{a, d, f}, {d, b, e}, {f, e, c}, {d, e, f}});
      }
    }
    for (auto &x : p)
      x *= r;
    gradient.resize(p.size());
    baseVolume = float(volumeAndGradient());
    check(baseVolume > 0, "open membrane");
    for (auto [a, b, c] : triangles)
      for (auto [i, j] : {std::pair{a, b}, std::pair{b, c}, std::pair{c, a}})
        if (i < j)
          edges.push_back({i, j, length(p[i] - p[j]), stiffness});
    const float scale = std::cbrt(inflation > 0 ? .125f : targetRatio);
    for (auto &x : p) {
      x *= scale;
      previous.push_back(x - velocity / 120);
    }
  }

  float volumeRatio() { return float(volumeAndGradient()) / baseVolume; }
  void advance(float dt, V acceleration, float floor, const std::vector<Ball> &obstacles) {
    validateStep(dt, acceleration, floor, obstacles);
    const float ratio =
        inflation > 0 ? mix(.125f, targetRatio, ease(0, inflation, ++step * dt)) : targetRatio;
    const float scale = std::cbrt(ratio);
    for (size_t i = 0; i < p.size(); ++i) {
      V a = p[i];
      p[i] += (a - previous[i]) * .982f + acceleration * (dt * dt);
      previous[i] = a;
    }
    for (int pass = 0; pass < 8; ++pass) {
      for (auto link : edges) {
        V d = p[link.b] - p[link.a];
        float l = length(d);
        if (l < 1e-6f)
          continue;
        V correction = d * (.5f * link.weight * (l - link.rest * scale) / l);
        p[link.a] += correction;
        p[link.b] += -correction;
      }
      double v = volumeAndGradient(), norm = 0;
      for (auto d : gradient)
        norm += dot(d, d);
      check(norm > 1.e-12 && v > 0, "collapsed membrane");
      float lambda = float((ratio * baseVolume - v) / norm) * (1 - .2f * compliance);
      for (size_t i = 0; i < p.size(); ++i) {
        V delta = gradient[i] * lambda;
        p[i] += delta * min(1.f, radius * .1f / max(length(delta), 1.e-8f));
        for (auto ball : obstacles)
          p[i] = outside(p[i], ball);
        p[i].y = max(p[i].y, floor);
      }
    }
  }
  Mesh mesh() const {
    Mesh m;
    for (auto v : p)
      m.put(v);
    for (auto [a, b, c] : triangles)
      m.face(a, b, c, Solid);
    sculpt::normals(m);
    return m;
  }
};
} // namespace prisma::dynamics
