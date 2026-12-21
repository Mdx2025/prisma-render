#pragma once
#include "math.hpp"
#include <limits>
#include <stdexcept>

namespace prisma {
enum Kind { Gel, Crystal, Air, Solid, Accent };
struct Vertex {
  V p, n, local, attr;
  Vertex(V p, V n = {}, V local = {}, V attr = {}) : p(p), n(n), local(local), attr(attr) {}
};
struct Face {
  int a, b, c;
  Kind kind;
};
struct Box {
  V lo{1e20f}, hi{-1e20f};
  void add(V p) {
    lo = vmin(lo, p);
    hi = vmax(hi, p);
  }
  void add(Box b) {
    lo = vmin(lo, b.lo);
    hi = vmax(hi, b.hi);
  }
  float area() const {
    V d = vmax(hi - lo, 0);
    return d.x * d.y + d.x * d.z + d.z * d.y;
  }
  float near(V origin, V inv, float stop) const {
    V a = (lo - origin) * inv, b = (hi - origin) * inv;
    V l = vmin(a, b), u = vmax(a, b);
    float enter = max(max(l.x, l.y), max(l.z, 0.f));
    return enter <= min(min(u.x, u.y), min(u.z, stop)) ? enter : 1.e20f;
  }
};
struct Hit {
  float t = 1.e15f, u = 0, v = 0;
  int id = -1;
};
struct Node {
  Box box;
  int first = 0, count = 0;
  uint32_t mask = 0;
};
inline constexpr uint32_t solid = ~((1u << Air) | (1u << Crystal));
inline constexpr uint32_t visible = ~(1u << Air);

class Mesh {
  std::vector<Node> nodes;
  struct Primitive {
    Box box;
    V center;
    Face face;
  };
  // Twelve bucket surface-area split. Children are contiguous, so any-hit
  // shadow rays can cheaply visit the nearer subtree first.
  void split(std::vector<Primitive> &data, int node, int from, int to, int depth) {
    Box bounds, centers;
    uint32_t mask = 0;
    for (int i = from; i < to; i++) {
      bounds.add(data[i].box);
      centers.add(data[i].center);
      mask |= 1u << data[i].face.kind;
    }
    nodes[node] = {bounds, from, to - from, mask};
    if (to - from <= 5 || depth >= 48)
      return;
    constexpr int B = 12;
    float cost = (to - from) * bounds.area(), scale = 0;
    int axis = -1, pivot = 0;
    for (int k = 0; k < 3; k++) {
      float size = centers.hi[k] - centers.lo[k];
      if (size < 1.e-7f)
        continue;
      float s = B / size;
      Box boxes[B], left;
      int counts[B] = {}, n = 0;
      float prefix[B];
      for (int i = from; i < to; i++) {
        int j = min(B - 1, int((data[i].center[k] - centers.lo[k]) * s));
        boxes[j].add(data[i].box);
        counts[j]++;
      }
      for (int j = 0; j < B; j++) {
        left.add(boxes[j]);
        n += counts[j];
        prefix[j] = n * left.area();
      }
      Box right;
      n = 0;
      for (int j = B - 1; j > 0; j--) {
        right.add(boxes[j]);
        n += counts[j];
        float trial = prefix[j - 1] + n * right.area() + bounds.area() * .6f;
        if (trial < cost) {
          cost = trial;
          axis = k;
          pivot = j;
          scale = s;
        }
      }
    }
    if (axis < 0)
      return;
    int mid = std::partition(data.begin() + from, data.begin() + to,
                             [&](const Primitive &p) {
                               return (p.center[axis] - centers.lo[axis]) * scale < pivot;
                             }) -
              data.begin();
    if (mid == from || mid == to)
      return;
    int next = nodes.size();
    nodes[node].first = next;
    nodes[node].count = 0;
    nodes.resize(next + 2);
    split(data, next, from, mid, depth + 1);
    split(data, next + 1, mid, to, depth + 1);
  }
  struct Tri {
    V a, ab, ac;
    uint32_t mask;
  };
  std::vector<Tri> tri;

public:
  std::vector<Vertex> points;
  std::vector<Face> faces;
  int put(Vertex v) {
    points.push_back(v);
    return int(points.size() - 1);
  }
  void face(int a, int b, int c, Kind k) {
    V e = cross(points[b].p - points[a].p, points[c].p - points[a].p);
    if (dot(e, e) > 1e-22f)
      faces.push_back({a, b, c, k});
  }
  void quad(int a, int b, int c, int d, Kind k) {
    face(a, b, c, k);
    face(c, d, a, k);
  }
  // Rings wind from +X to +Z. Cross the axial derivative with the
  // circumferential one, including the cut faces at the ends.
  void rings(int start, int width, int rows, Kind k) {
    for (int j = 0; j < rows; j++)
      for (int i = 0; i < width; i++) {
        int a = start + j * width + i, b = start + j * width + (i + 1) % width;
        int prev = start + j * width + (i + width - 1) % width;
        V du = points[b].p - points[prev].p;
        V dv = points[j + 1 < rows ? a + width : a].p - points[j ? a - width : a].p;
        points[a].n = unit(cross(dv, du));
        if (j + 1 < rows)
          quad(a, a + width, b + width, b, k);
      }
    for (int i = 1; i < width - 1; i++) {
      int last = start + (rows - 1) * width;
      face(start, start + i, start + i + 1, k);
      face(last, last + i + 1, last + i, k);
    }
  }
  void build() {
    if (faces.empty())
      throw std::runtime_error("empty shot");
    std::vector<Primitive> data;
    data.reserve(faces.size());
    for (auto f : faces) {
      Box b;
      b.add(points[f.a].p);
      b.add(points[f.b].p);
      b.add(points[f.c].p);
      data.push_back({b, (b.lo + b.hi) * .5f, f});
    }
    nodes.resize(1);
    split(data, 0, 0, int(data.size()), 0);
    tri.resize(faces.size());
    for (size_t i = 0; i < data.size(); i++) {
      auto f = faces[i] = data[i].face;
      V a = points[f.a].p;
      tri[i] = {a, points[f.b].p - a, points[f.c].p - a, 1u << f.kind};
    }
  }
  const Box &bounds() const {
    if (nodes.empty() || tri.size() != faces.size())
      throw std::logic_error("build the mesh before tracing");
    return nodes.front().box;
  }
  V geometricNormal(Hit h) const {
    return unit(cross(tri[h.id].ab, tri[h.id].ac));
  }
  template <bool any = false>
  Hit trace(Ray ray, uint32_t select = visible, float tmax = 1.e15f) const {
    auto inverse = [](float x) { return abs(x) > 1e-18f ? 1 / x : copysignf(1e18f, x); };
    V inv{inverse(ray.d.x), inverse(ray.d.y), inverse(ray.d.z)};
    Hit hit{tmax};
    struct Entry {
      int node;
      float near;
    };
    Entry stack[52];
    int top = 0;
    stack[top++] = {0, bounds().near(ray.o, inv, tmax)};
    while (top) {
      Entry entry = stack[--top];
      if (entry.near >= hit.t)
        continue;
      const auto &n = nodes[entry.node];
      if (!(n.mask & select))
        continue;
      int a = n.first;
      if (!n.count) {
        int b = a + 1;
        float l = nodes[a].box.near(ray.o, inv, hit.t), r = nodes[b].box.near(ray.o, inv, hit.t);
        if (l > r) {
          std::swap(a, b);
          std::swap(l, r);
        }
        if (r < hit.t)
          stack[top++] = {b, r};
        if (l < hit.t)
          stack[top++] = {a, l};
        continue;
      }
      for (int j = a; j < a + n.count; j++) {
        const auto &t = tri[j];
        if (!(t.mask & select))
          continue;
        V p = cross(ray.d, t.ac), s = ray.o - t.a;
        float det = dot(t.ab, p);
        if (abs(det) < 1.e-16f)
          continue;
        float d = 1 / det, u = dot(s, p) * d;
        if (u < 0 || u > 1)
          continue;
        V q = cross(s, t.ab);
        float v = dot(ray.d, q) * d;
        if (v < 0 || u + v > 1)
          continue;
        float dist = dot(t.ac, q) * d;
        if (dist <= eps || dist >= hit.t)
          continue;
        hit = {dist, u, v, j};
        if constexpr (any)
          return hit;
      }
    }
    return hit;
  }
  V normal(Hit h) const {
    auto f = faces[h.id];
    V n = points[f.a].n * (1 - h.u - h.v) + points[f.b].n * h.u + points[f.c].n * h.v;
    if (dot(n, n) < 1e-8f)
      n = cross(tri[h.id].ab, tri[h.id].ac);
    return unit(n);
  }
  Vertex sample(Hit h) const {
    auto f = faces[h.id];
    auto interpolate = [&](V Vertex::*member) {
      return points[f.a].*member * (1 - h.u - h.v) + points[f.b].*member * h.u +
             points[f.c].*member * h.v;
    };
    return {interpolate(&Vertex::p), normal(h), interpolate(&Vertex::local),
            interpolate(&Vertex::attr)};
  }
};
} // namespace prisma
