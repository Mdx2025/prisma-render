#include <prisma/render.hpp>
#include <cassert>
#include <iostream>
#include <iterator>

using namespace prisma;

static Finish matte(const Vertex &, Kind) { return {{.4f, .25f, .08f}, {}}; }

static std::string bytes(const std::string &path) {
  std::ifstream input(path, std::ios::binary);
  return {std::istreambuf_iterator<char>(input), {}};
}

// Compare the packed tree against an independent, unpruned face scan.
static Hit brute(const Mesh &mesh, Ray r, uint32_t mask, float limit) {
  Hit closest{limit};
  for (int i = 0; i < int(mesh.faces.size()); ++i) {
    Face f = mesh.faces[i];
    if (!(mask & (1u << f.kind)))
      continue;
    V a = mesh.points[f.a].p, ab = mesh.points[f.b].p - a, ac = mesh.points[f.c].p - a;
    V p = cross(r.d, ac), s = r.o - a;
    float det = dot(ab, p);
    if (abs(det) < 1.e-16f)
      continue;
    float inv = 1 / det, u = dot(s, p) * inv;
    V q = cross(s, ab);
    float v = dot(r.d, q) * inv, t = dot(ac, q) * inv;
    if (u >= 0 && v >= 0 && u + v <= 1 && t > eps && t < closest.t)
      closest = {t, u, v, i};
  }
  return closest;
}

static void traversal() {
  Mesh mesh;
  Stream rng{73};
  for (int i = 0; i < 160; ++i) {
    V p = rng.rnd() * 2 - V(1);
    int start = mesh.put({p});
    mesh.put({p + rng.rnd() - V(.5f)});
    mesh.put({p + rng.rnd() - V(.5f)});
    mesh.face(start, start + 1, start + 2, Kind(i % 5));
  }
  mesh.build();
  assert(mesh.has(Crystal));
  for (int pose = 0; pose < 2; ++pose) {
    if (pose) {
      for (auto &v : mesh.points)
        v.p = turn(v.p, 1.2f) + V(1, 0, 0);
      for (auto &f : mesh.faces)
        if (f.kind == Crystal)
          f.kind = Solid;
      mesh.refit();
      assert(!mesh.has(Crystal));
    }
    auto nodes = mesh.linearNodes();
    int next = 0;
    for (size_t i = 0; i < nodes.size(); ++i) {
      auto &n = nodes[i];
      if (n.count) {
        assert(n.first == next);
        next += n.count;
      } else {
        assert(n.first > int(i) + 1 && n.first <= int(nodes.size()));
      }
    }
    assert(next == int(mesh.faces.size()));
    int hits = 0;
    for (int i = 0; i < 2500; ++i) {
      V o = rng.rnd() * 4 - V(2), d = unit(rng.rnd() - V(.5f));
      if (i % 4 == 0)
        d = {-0.f, 0.f, i % 8 ? -1.f : 1.f};
      if (i % 4 == 1)
        d = unit(V(.5f, 0, 0) - o);
      Ray r{o, d};
      float limit = i % 3 ? 10.f : .7f;
      uint32_t mask = i % 2 ? visible : (1u << (i % 5));
      auto expected = brute(mesh, r, mask, limit);
      auto actual = mesh.trace(r, mask, limit);
      assert(actual.id == expected.id && actual.t == expected.t);
      assert((mesh.trace<true>(r, mask, limit).id >= 0) == (actual.id >= 0));
      hits += actual.id >= 0;
    }
    assert(hits > 100);
  }
  mesh.faces.pop_back();
  try {
    mesh.refit();
    assert(false);
  } catch (const std::logic_error &) {
  }
}

int main() {
  traversal();
  assert(defaultWorkers() >= 1 && defaultWorkers() <= 128);
  Mesh m;
  try {
    m.build();
    return 1;
  } catch (const std::runtime_error &) {
  }
  for (int layer = 0; layer < 8; ++layer) {
    float z = 1.f - layer;
    int start = m.put({{-.7f, -.7f, z}});
    m.put({{.7f, -.7f, z}});
    m.put({{0, .7f, z}});
    m.face(start, start + 1, start + 2, layer ? Solid : Air);
  }
  m.build();
  Ray ray{{0, 0, 2}, {0, 0, -1}};
  Hit front = m.trace(ray);
  assert(front.id >= 0 && m.faces[front.id].kind == Solid);
  assert(abs(front.t - 2.f) < 1.e-5f);
  assert(abs(m.sample(front).n.z - 1.f) < 1.e-5f);
  assert(m.trace(ray, 1u << Air).t < front.t);
  assert(m.trace(ray, solid, 1.5f).id < 0);
  assert(m.trace({{3, 3, 2}, ray.d}).id < 0);

  Studio studio(m, matte);
  studio.ambient = V(.7f);
  render(m, studio, {}, 2.f, 32, 4, 1, "build/single.ppm");
  render(m, studio, {}, 2.f, 32, 4, 3, "build/multi.ppm");
  auto image = bytes("build/single.ppm");
  const std::string header = "P6\n32 32\n255\n";
  assert(image.starts_with(header) && image.size() == header.size() + 32 * 32 * 3);
  assert(image[header.size()] == 0 && image[header.size() + (16 * 32 + 16) * 3] != 0);
  assert(image == bytes("build/multi.ppm"));
  std::cout << "PASS: BVH, masks, normals, PPM and thread determinism\n";
}
