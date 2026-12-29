#pragma once
#include "mesh.hpp"
#include <span>

// Centred Y-up solids. Distinct normals on either side of a crease intentionally
// duplicate positions. No BVH is built until the caller assembles a scene.
namespace prisma::geometry {
namespace detail {
inline void require(bool ok) {
  if (!ok)
    throw std::invalid_argument("invalid geometry dimensions or resolution");
}
inline bool positive(float x) { return x > 0 && std::isfinite(x); }
// Mesh::face drops collapsed triangles. Never return an accidentally open solid.
inline Mesh finish(Mesh m, size_t faces) {
  require(m.faces.size() == faces);
  for (auto &v : m.points)
    require(std::isfinite(dot(v.p, v.p)) && abs(dot(v.n, v.n) - 1) < .001f);
  return m;
}
inline void check(int sides) { require(sides >= 3 && sides <= 4096); }
inline V radial(int i, int n) {
  float a = tau * (i % n) / n;
  return {cosf(a), 0, sinf(a)};
}
inline void band(Mesh &m, int a, int b, int n) {
  for (int i = 0; i < n; i++) {
    int j = (i + 1) % n;
    m.quad(a + i, b + i, b + j, a + j, Solid);
  }
}
inline void caps(Mesh &m, int bottom, int top, int n, V axis = {0, 1, 0}) {
  for (int start : {bottom, top}) {
    int a = int(m.points.size());
    for (int i = 0; i < n; i++) {
      V p = m.points[start + i].p;
      m.put({p, start == top ? axis : -axis});
    }
    for (int i = 1; i < n - 1; i++) {
      if (start == bottom)
        m.face(a, a + i, a + i + 1, Solid);
      else
        m.face(a, a + i + 1, a + i, Solid);
    }
  }
}
} // namespace detail

struct Section {
  float radius, y;
};
// Close the meridian along the axis exactly as the cap triangles will. A
// clockwise or self-crossing outline would invert normals or trap glass rays.
inline void checkProfile(std::span<const Section> profile, bool closed) {
  detail::require(profile.size() <= 512 && profile.size() >= (closed ? 3u : 2u));
  std::vector<Section> loop(profile.begin(), profile.end());
  for (size_t i = 0; i < profile.size(); i++) {
    Section v = profile[i];
    detail::require(
        std::isfinite(v.radius) && std::isfinite(v.y) &&
        (v.radius > 0 || (v.radius == 0 && !closed && (i == 0 || i + 1 == profile.size()))));
  }
  if (!closed) {
    if (profile.back().radius > 0)
      loop.push_back({0, profile.back().y});
    if (profile.front().radius > 0)
      loop.push_back({0, profile.front().y});
  }
  auto turn = [](Section a, Section b, Section c) {
    return (double(b.radius) - a.radius) * (double(c.y) - a.y) -
           (double(b.y) - a.y) * (double(c.radius) - a.radius);
  };
  size_t n = loop.size();
  double area = 0;
  for (size_t i = 0; i < n; i++) {
    auto a = loop[i], b = loop[(i + 1) % n], next = loop[(i + 2) % n];
    area += turn(loop[0], a, b);
    detail::require(a.radius != b.radius || a.y != b.y);
    if (turn(a, b, next) == 0)
      detail::require(
          (b.radius - a.radius) * (next.radius - b.radius) + (b.y - a.y) * (next.y - b.y) > 0);
    for (size_t j = i + 2; j < n; j++) {
      if (i == 0 && j + 1 == n)
        continue;
      auto c = loop[j], d = loop[(j + 1) % n];
      auto separate = [](float a, float b, float c, float d) {
        return max(a, b) < min(c, d) || max(c, d) < min(a, b);
      };
      if (separate(a.radius, b.radius, c.radius, d.radius) || separate(a.y, b.y, c.y, d.y))
        continue;
      detail::require(turn(a, b, c) * turn(a, b, d) > 0 || turn(c, d, a) * turn(c, d, b) > 0);
    }
  }
  detail::require(area > 0);
}

// Round a coarse polyline into a curve through the same points. A tangent
// follows the longer neighbour, so a straight wall next to a small bevel stays
// straight. Turns with a cosine below `crease` stay sharp. Pieces are added only
// where the line bends, at most `step` radians each.
inline std::vector<V> curve(std::span<const V> path, bool closed = false, float crease = -1,
                            float step = .1f) {
  detail::require(path.size() >= 2 && path.size() <= 65536 && step > .01f);
  const int n = int(path.size()), spans = closed ? n : n - 1;
  std::vector<V> chord(spans);
  std::vector<float> size(spans);
  for (int i = 0; i < spans; i++) {
    V d = path[(i + 1) % n] - path[i];
    size[i] = length(d);
    detail::require(std::isfinite(size[i]) && size[i] > 1e-6f);
    chord[i] = d / size[i];
  }
  // The shared tangent at a point, or zero at an end or a crease.
  auto joint = [&](int i) {
    if (!closed && (i == 0 || i == n - 1))
      return V{};
    int a = (i + spans - 1) % spans, b = i % spans;
    if (dot(chord[a], chord[b]) < crease)
      return V{};
    return unit(chord[a] * (size[a] * size[a]) + chord[b] * (size[b] * size[b]));
  };
  std::vector<V> out;
  for (int i = 0; i < spans; i++) {
    V a = path[i], b = path[(i + 1) % n], u = chord[i];
    V from = joint(i), to = joint((i + 1) % n);
    // Without a tangent at one side, continue as a circular arc.
    bool start = dot(from, from) > .5f, end = dot(to, to) > .5f;
    if (!start)
      from = end ? u * (2 * dot(to, u)) - to : u;
    if (!end)
      to = start ? u * (2 * dot(from, u)) - from : u;
    float bend = acosf(std::clamp(dot(from, u), -1.f, 1.f)) + acosf(std::clamp(dot(to, u), -1.f, 1.f));
    int pieces = std::clamp(int(ceilf(bend / step - 1e-3f)), 1, 32);
    float reach = size[i] / sq(cosf(min(bend, pi) / 4));
    out.push_back(a);
    for (int k = 1; k < pieces; k++) {
      float t = float(k) / pieces, s = 1 - t;
      out.push_back(a * (s * s * (1 + 2 * t)) + b * (t * t * (3 - 2 * t)) +
                    (from * s - to * t) * (reach * s * t));
    }
  }
  if (!closed)
    out.push_back(path.back());
  // Stay within the limit of the solids below. Coarser steps end at `path` itself.
  if (out.size() > 512 && step < 2 * pi)
    return curve(path, closed, crease, step * 1.5f);
  return out;
}

// The same for a lathe profile. Corners of more than 60 degrees stay sharp and a
// shallow end on the axis closes as a dome. If the curve would leave the valid
// range, such as in a very thin wall, keep the original points.
inline constexpr float sharpCorner = .5f;
inline std::vector<Section> curve(std::span<const Section> profile, bool closed = false) {
  std::vector<Section> kept(profile.begin(), profile.end()), out;
  checkProfile(profile, closed);
  if (kept.size() < 3)
    return kept;
  std::vector<V> path;
  // Mirror an end on the axis so that the tangent there is horizontal.
  bool first = !closed && !kept.front().radius, last = !closed && !kept.back().radius;
  if (first)
    path.push_back({-kept[1].radius, kept[1].y, 0});
  for (auto s : kept)
    path.push_back({s.radius, s.y, 0});
  if (last)
    path.push_back({-kept[kept.size() - 2].radius, kept[kept.size() - 2].y, 0});
  auto line = curve(path, closed, sharpCorner);
  // Keep the height as drawn, so that a base still rests on the floor.
  auto [low, high] =
      std::minmax_element(kept.begin(), kept.end(), [](auto a, auto b) { return a.y < b.y; });
  for (V p : line)
    if (p.x > 1e-5f)
      out.push_back({p.x, std::clamp(p.y, low->y, high->y)});
  if (first)
    out.insert(out.begin(), kept.front());
  if (last)
    out.push_back(kept.back());
  try {
    checkProfile(out, closed);
  } catch (const std::invalid_argument &) {
    return kept;
  }
  return out;
}

// Trace the outer wall from bottom to top. Return down the inside for hollow
// vessels. Closed profiles (e.g. a gasket) join last to first instead of the axis.
// `smooth` shares normals between bands, except across turns with a cosine below `crease`.
inline Mesh lathe(std::span<const Section> profile, int sides = 48, bool closed = false,
                  bool smooth = false, float crease = -1) {
  detail::check(sides);
  checkProfile(profile, closed);
  int n = int(profile.size());
  Mesh m;
  auto normal = [&](int i) {
    auto a = profile[i], b = profile[(i + 1) % n];
    V v{b.y - a.y, a.radius - b.radius, 0};
    detail::require(std::isfinite(a.radius + a.y + b.radius + b.y) && a.radius >= 0 &&
                    b.radius >= 0 && (a.radius > 0 || b.radius > 0) && length(v) > 1e-6f);
    return unit(v);
  };
  for (int i = 0; i < (closed ? n : n - 1); i++) {
    V dir = normal(i);
    int start = int(m.points.size());
    for (int k = 0; k < 2; k++) {
      auto s = profile[(i + k) % n];
      V face = dir;
      if (smooth && (closed || (i + k > 0 && i + k < n - 1))) {
        V next = normal((i + (k ? 1 : n - 1)) % n);
        if (dot(dir, next) >= crease)
          face = unit(dir + next);
      }
      detail::require(dot(face, face) > .99f);
      for (int j = 0; j < sides; j++) {
        V d = detail::radial(j, sides);
        m.put({d * s.radius + V(0, s.y, 0), d * face.x + V(0, face.y, 0)});
      }
    }
    detail::band(m, start, start + sides, sides);
  }
  if (!closed) {
    for (int end : {0, n - 1}) {
      auto s = profile[end];
      if (!s.radius)
        continue;
      int a = int(m.points.size());
      for (int j = 0; j < sides; j++)
        m.put({detail::radial(j, sides) * s.radius + V(0, s.y, 0), {0, end ? 1.f : -1.f, 0}});
      for (int j = 1; j < sides - 1; j++)
        m.face(a, a + j + (end ? 1 : 0), a + j + (end ? 0 : 1), Solid);
    }
  }
  int faces = 2 * sides * (closed ? n : n - 1);
  if (!closed)
    for (auto v : {profile.front(), profile.back()})
      faces += v.radius ? sides - 2 : -sides;
  return detail::finish(std::move(m), faces);
}
inline Mesh cylinder(float radius, float height, float bevel = 0, int sides = 48) {
  detail::require(detail::positive(height) && detail::positive(radius) && bevel >= 0 &&
                  bevel < min(height * .5f, radius));
  float h = height * .5f;
  std::vector<Section> p{{radius - bevel, -h}};
  if (bevel) {
    p.push_back({radius, -h + bevel});
    p.push_back({radius, h - bevel});
  }
  p.push_back({radius - bevel, h});
  return lathe(p, sides);
}
namespace detail {
// A generated circle need not use the editable lathe's 512-point profile
// or duplicate both boundaries of each band. Share smooth rings and poles
// for dense spheres (major == 0) and tori. Preserve existing small assets'
// vertex order, including their GLB and OBJ indices.
inline Mesh roundRings(std::span<const Section> profile, int sides, float major) {
  check(sides);
  const bool poles = major == 0;
  const int rings = int(profile.size()) - (poles ? 2 : 0);
  require(rings >= 2 && rings <= 4096 && std::isfinite(major));
  const int triangles = 2 * sides * rings;
  Mesh m;
  m.points.reserve(size_t(rings) * sides + (poles ? 2 : 0));
  m.faces.reserve(triangles);
  std::vector<V> direction;
  direction.reserve(sides);
  for (int j = 0; j < sides; ++j)
    direction.push_back(radial(j, sides));
  for (int k = 0; k < rings; ++k) {
    auto [r, y] = profile[k + int(poles)];
    require(positive(r) && std::isfinite(y));
    for (V d : direction) {
      const V h{0, y, 0};
      m.put({d * r + h, unit(d * (r - major) + h)});
    }
    if (k)
      band(m, (k - 1) * sides, k * sides, sides);
  }
  const int last = (rings - 1) * sides;
  if (poles) {
    const int bottom = m.put({{0, profile.front().y, 0}, {0, -1, 0}});
    const int top = m.put({{0, profile.back().y, 0}, {0, 1, 0}});
    for (int i = 0; i < sides; ++i) {
      const int j = (i + 1) % sides;
      m.face(bottom, i, j, Solid);
      m.face(top, last + j, last + i, Solid);
    }
  } else {
    band(m, last, 0, sides);
  }
  return finish(std::move(m), triangles);
}
} // namespace detail

inline Mesh sphere(float radius, int sides = 32) {
  detail::check(sides);
  detail::require(detail::positive(radius) && sides >= 6);
  std::vector<Section> p{{0, -radius}};
  for (int k = 1; k < sides / 2; k++) {
    float a = pi * k / (sides / 2);
    p.push_back({radius * sinf(a), -radius * cosf(a)});
  }
  p.push_back({0, radius});
  if (p.size() > 512)
    return detail::roundRings(p, sides, 0);
  Mesh m = lathe(p, sides);
  for (auto &v : m.points)
    v.n = unit(v.p);
  return m;
}
inline Mesh torus(float radius, float tube, int sides = 48, int steps = 12) {
  detail::check(steps);
  detail::require(detail::positive(tube) && radius > tube);
  std::vector<Section> p;
  for (int i = 0; i < steps; i++) {
    float t = tau * i / steps;
    p.push_back({radius + tube * cosf(t), tube * sinf(t)});
  }
  if (p.size() > 512)
    return detail::roundRings(p, sides, radius);
  return lathe(p, sides, true, true);
}

// Standard 20-degree full-depth external spur gear. Millimetres. The flanks
// follow involutes of the base circle, not a radial array of rectangular teeth.
// A short straight relief below the base circle replaces the hob fillet. The
// backlash parameter reduces *each wheel's* pitch-circle tooth thickness.
inline Mesh gear(int teeth, float module, float height, float bore, float backlash = 0,
                 int steps = 8) {
  detail::require(teeth >= 18 && teeth <= 128 && steps >= 3 && steps <= 16 &&
                  detail::positive(module) && detail::positive(height) &&
                  detail::positive(bore) && backlash >= 0 && backlash <= .25f * module);
  constexpr double angle = 0.3490658503988659;
  const double pitch = .5 * module * teeth, base = pitch * std::cos(angle),
               root = pitch - 1.25 * module, tip = pitch + module, start = std::max(base, root);
  detail::require(bore < root);
  const double period = 6.283185307179586 / teeth;
  auto flank = [&](double r) {
    double t = std::sqrt(std::max(0., r * r / (base * base) - 1));
    return period * .25 - .5 * backlash / pitch + std::tan(angle) - angle - (t - std::atan(t));
  };
  detail::require(flank(tip) > 0 && flank(start) < period * .45);
  struct SectionPoint {
    V inside, outside;
  };
  std::vector<SectionPoint> ring;
  for (int tooth = 0; tooth < teeth; ++tooth) {
    auto add = [&](double r, double a) {
      double theta = tooth * period + a;
      V d{float(std::sin(theta)), 0, float(std::cos(theta))};
      ring.push_back({d * bore, d * float(r)});
    };
    add(root, -.5 * period);
    if (root < start)
      add(root, -flank(start) - .012 * period);
    for (int i = 0; i <= steps; ++i) {
      double r = start + (tip - start) * i / steps;
      add(r, -flank(r));
    }
    add(tip, 0);
    for (int i = steps; i >= 0; --i) {
      double r = start + (tip - start) * i / steps;
      add(r, flank(r));
    }
    if (root < start)
      add(root, flank(start) + .012 * period);
  }
  Mesh m;
  auto side = [&](V a, V b, V c, V d) {
    V n = unit(cross(b - a, c - a));
    int k = m.put({a, n});
    m.put({b, n});
    m.put({c, n});
    m.put({d, n});
    m.quad(k, k + 1, k + 2, k + 3, Solid);
  };
  V h{0, height * .5f, 0};
  for (size_t i = 0; i < ring.size(); ++i) {
    auto [a, b] = ring[i];
    auto [d, c] = ring[(i + 1) % ring.size()];
    side(a + h, b + h, c + h, d + h);
    side(d - h, c - h, b - h, a - h);
    side(b - h, c - h, c + h, b + h);
    side(d - h, a - h, a + h, d + h);
  }
  return detail::finish(std::move(m), ring.size() * 8);
}

// Extrude a strictly convex counter-clockwise XZ outline (viewed in XY on paper).
inline Mesh extrude(std::span<const V> outline, float height) {
  detail::require(outline.size() >= 3 && outline.size() <= 512 && detail::positive(height));
  Mesh m;
  int n = int(outline.size());
  V up{0, height * .5f, 0};
  for (int i = 0; i < n; i++) {
    V a = outline[i], b = outline[(i + 1) % n];
    detail::require(a.y == 0 && std::isfinite(a.x + a.z));
    for (int j = 0; j < n; j++)
      if (j != i && j != (i + 1) % n)
        detail::require(cross(b - a, outline[j] - a).y < 0);
    V normal = unit(cross(up, b - a));
    int k = m.put({a - up, normal});
    m.put({a + up, normal});
    m.put({b + up, normal});
    m.put({b - up, normal});
    m.quad(k, k + 1, k + 2, k + 3, Solid);
  }
  for (auto p : outline)
    m.put({p - up, {0, -1, 0}});
  for (auto p : outline)
    m.put({p + up, {0, 1, 0}});
  for (int i = 1; i < n - 1; i++) {
    m.face(4 * n, 4 * n + i, 4 * n + i + 1, Solid);
    m.face(5 * n, 5 * n + i + 1, 5 * n + i, Solid);
  }
  return detail::finish(std::move(m), 4 * n - 4);
}

inline Mesh box(V size, float corner = 0, float bevel = 0, int steps = 6) {
  V h = size * .5f;
  detail::require(detail::positive(h.x) && detail::positive(h.y) && detail::positive(h.z) &&
                  corner >= 0 && corner < min(h.x, h.z) && bevel >= 0 && bevel < h.y &&
                  steps >= 1 && steps <= 64);
  if (!corner) {
    detail::require(!bevel);
    return extrude(
        std::array<V, 4>{{{h.x, 0, h.z}, {-h.x, 0, h.z}, {-h.x, 0, -h.z}, {h.x, 0, -h.z}}}, size.y);
  }
  detail::require(bevel < corner);
  Mesh m;
  int width = 4 * (steps + 1);
  auto ring = [&](float y, float inset, float tilt) {
    int first = int(m.points.size());
    for (int j = 0; j < 4; j++) {
      V center{(j == 0 || j == 3 ? 1 : -1) * (h.x - corner), y, (j < 2 ? 1 : -1) * (h.z - corner)};
      for (int i = 0; i <= steps; i++) {
        V d = detail::radial(j * steps + i, 4 * steps);
        m.put({center + d * (corner - inset), unit(d + V(0, tilt, 0))});
      }
    }
    return first;
  };
  int low = ring(-h.y, bevel, bevel ? -2 : 0);
  int last = low;
  if (bevel) {
    int a = ring(-h.y + bevel, 0, 0), b = ring(h.y - bevel, 0, 0);
    detail::band(m, low, a, width);
    detail::band(m, a, b, width);
    last = b;
  }
  int high = ring(h.y, bevel, bevel ? 2 : 0);
  detail::band(m, last, high, width);
  detail::caps(m, low, high, width);
  return detail::finish(std::move(m), (bevel ? 8 : 4) * width - 4);
}

// Parallel-transport a circular section along a polyline. The caller chooses
// bend radii and spacing; adjacent tangents may not reverse.
inline Mesh sweep(std::span<const V> path, float radius, int sides = 16) {
  detail::check(sides);
  detail::require(path.size() >= 2 && path.size() <= 512 && detail::positive(radius));
  Mesh m;
  V x, first, last;
  int n = int(path.size());
  for (int i = 0; i < n; i++) {
    V p = path[i];
    detail::require(std::isfinite(p.x + p.y + p.z) && (i == 0 || length(p - path[i - 1]) > 1e-5f));
    V t = unit(unit(p - path[max(0, i - 1)]) + unit(path[min(i + 1, n - 1)] - p));
    detail::require(dot(t, t) > .99f);
    if (!i) {
      first = t;
      x = perp(t);
    } else {
      float d = 1 + dot(last, t);
      detail::require(d > 1.e-4f);
      x = unit(x - (last + t) * (dot(x, t) / d));
    }
    last = t;
    V z = cross(x, t);
    for (int j = 0; j < sides; j++) {
      V d = detail::radial(j, sides), normal = x * d.x + z * d.z;
      m.put({p + normal * radius, normal});
    }
    if (i)
      detail::band(m, (i - 1) * sides, i * sides, sides);
  }
  for (int i : {0, n - 1}) {
    int a = int(m.points.size());
    for (int j = 0; j < sides; j++) {
      V p = m.points[i * sides + j].p;
      m.put({p, i ? last : -first});
    }
    for (int j = 1; j < sides - 1; j++)
      m.face(a, a + j + (i ? 1 : 0), a + j + (i ? 0 : 1), Solid);
  }
  return detail::finish(std::move(m), 2 * n * sides - 4);
}

// Exact through-bores in a rectangular plate. Subdivide the square perimeter
// identically on neighbouring cells; only external edges receive a side wall.
inline Mesh drilledPlate(int columns, int rows, float pitch, float thickness, float radius,
                         int sides = 16) {
  detail::check(sides);
  detail::require(columns > 0 && rows > 0 && columns <= 256 && rows <= 256 && sides % 4 == 0 &&
                  columns * rows * sides <= 65536 && detail::positive(pitch) &&
                  detail::positive(thickness) && radius > 0 && radius < pitch * .5f);
  Mesh m;
  V up{0, 1, 0}, lift = up * (thickness * .5f);
  const int q = sides / 4;
  for (int z = 0; z < rows; z++)
    for (int x = 0; x < columns; x++) {
      V center{(x + .5f - columns * .5f) * pitch, 0, (z + .5f - rows * .5f) * pitch};
      auto edge = [&](int i) {
        int side = (i % sides) / q, t = i % q;
        int u = x * q + (side == 0 ? q : side == 1 ? q - t : side == 2 ? 0 : t);
        int v = z * q + (side == 0 ? t : side == 1 ? q : side == 2 ? q - t : 0);
        return V{(u - columns * q * .5f) * (pitch / q), 0, (v - rows * q * .5f) * (pitch / q)};
      };
      auto circle = [&](int i) {
        float a = tau * (i % sides) / sides - pi * .25f;
        return V{cosf(a), 0, sinf(a)};
      };
      auto quad = [&](V a, V b, V c, V d, V n, V end) {
        int k = m.put({a, n});
        m.put({b, n});
        m.put({c, end});
        m.put({d, end});
        m.quad(k, k + 1, k + 2, k + 3, Solid);
      };
      for (int i = 0; i < sides; i++) {
        V a = edge(i), b = edge(i + 1), na = circle(i), nb = circle(i + 1);
        V c = center + na * radius, d = center + nb * radius;
        quad(a + lift, c + lift, d + lift, b + lift, up, up);
        quad(c - lift, a - lift, b - lift, d - lift, -up, -up);
        quad(c + lift, c - lift, d - lift, d + lift, -na, -nb);
        int side = i / q;
        if ((side == 0 && x + 1 == columns) || (side == 1 && z + 1 == rows) || (side == 2 && !x) ||
            (side == 3 && !z)) {
          V n = unit(cross(up, b - a));
          quad(a - lift, a + lift, b + lift, b - lift, n, n);
        }
      }
    }
  return detail::finish(std::move(m), 6 * columns * rows * sides + 4 * (columns + rows) * q);
}

// Return an unbuilt local mesh, even if the original already has a BVH.
// Reflection reverses orientation: flip winding as well as the normal.
inline Mesh mirror(const Mesh &source, int axis) {
  detail::require(axis >= 0 && axis < 3 && !source.faces.empty());
  V sign{axis == 0 ? -1.f : 1.f, axis == 1 ? -1.f : 1.f, axis == 2 ? -1.f : 1.f};
  Mesh result;
  result.points = source.points;
  result.faces = source.faces;
  for (auto &v : result.points) {
    v.p = v.p * sign;
    v.n = v.n * sign;
  }
  for (auto &f : result.faces)
    std::swap(f.b, f.c);
  return result;
}
} // namespace prisma::geometry
