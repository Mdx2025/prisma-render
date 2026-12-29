#include <prisma/optics.hpp>
#include <prisma/render.hpp>
#include <cassert>
#include <iostream>

using namespace prisma;

static bool near(V a, V b, float tolerance = 1.e-5f) { return length(a - b) < tolerance; }

static void slab() {
  // Both faces share the dielectric. At normal incidence and zero reflected
  // branches this gives an independent, closed-form two-interface test.
  Mesh mesh;
  for (int side : {-1, 1}) {
    float z = float(side);
    int a = mesh.put({{-2, -2, z}});
    mesh.put({{2, -2, z}});
    mesh.put({{0, 2, z}});
    mesh.face(a, a + (side < 0 ? 2 : 1), a + (side < 0 ? 1 : 2), Crystal);
  }
  mesh.build();
  Surface lacquer;
  lacquer.coat = 1;
  lacquer.f0 = V(0);
  lacquer.anisotropy = 1;
  lacquer.tangent = {1, 0, 0};
  lacquer.roughness = .4f;
  auto finish = [&](Vertex, Kind, bool) { return lacquer; };
  auto white = [](Ray, float) { return V(1); };
  auto black = [](Vertex, V) { return V(); };
  // Normal incidence: a dark base plus a single 4% dielectric highlight.
  V coated = transport(mesh, {{0, 0, 3}, {0, 0, -1}}, finish, white, black, 4, 0);
  assert(near(coated, V(.04f)));
  assert(lacquer.width({1, 0, 0}, {0, 0, 1}) < lacquer.roughness);
  assert(lacquer.width({0, 1, 0}, {0, 0, 1}) > lacquer.roughness);
  auto glass = [](Vertex, Kind, bool) { return Surface::boundary({1.5f, {0, .5f, 1}}); };
  auto room = [](Ray r, float) { return V(r.d.z < 0 ? 1 : 0); };
  auto dark = [](Vertex, V) { return V(); };
  V c = transport(mesh, {{0, 0, 3}, {0, 0, -1}}, glass, room, dark, 4, 0);
  assert(near(c, V(1, expf(-1), expf(-2)) * sq(.96f), .0001f));
  Ray ray{{0, 0, 3}, {0, 0, -1}};
  auto first = mesh.trace(ray);
  assert(near(c, transportFromHit(mesh, ray, first, glass, room, dark, 4, 0)));
  first.id = int(mesh.faces.size());
  try {
    transportFromHit(mesh, ray, first, glass, room, dark, 4, 0);
    assert(false);
  } catch (const std::invalid_argument &) {
  }
}

static void optics() {
  V n{0, 0, 1};
  Split head = dielectric(-n, n, 1, 1.5f);
  assert(abs(head.reflection - .04f) < 1.e-6f && near(head.transmitted, -n));
  V d = unit({.8f, 0, -.6f});
  Split entry = dielectric(d, n, 1, 1.5f);
  assert(abs(entry.transmitted.x * 1.5f - d.x) < 1.e-6f);
  auto back = dielectric(-entry.transmitted, -n, 1.5f, 1);
  assert(near(back.transmitted, -d) && abs(entry.reflection - back.reflection) < 1.e-6f);
  auto internal = dielectric(d, n, 1.5f, 1);
  assert(internal.reflection == 1 && near(internal.transmitted, {}));
  assert(dielectric({1, 0, 0}, n, 1, 1).reflection == 0);
  Medium dye{1.36f, {.1f, .3f, .5f}};
  assert(near(dye.transmit(3), dye.transmit(2) * dye.transmit(1)));
  slab();
}

static void camera() {
  Lens lens({0, 0, 2}, {}, 90, .2f);
  for (auto [w, h] : {std::pair{1920, 1080}, {57, 103}, {128, 128}}) {
    auto gate = lens.framed(w, h);
    for (float u : {0.f, .5f, 1.f})
      for (float v : {0.f, .5f, 1.f}) {
        Ray ray = gate.ray(u, v, {42, 7});
        V plane = ray.at(-ray.o.z / ray.d.z);
        assert(near(plane, {(u - .5f) * 4.f * w / h, (.5f - v) * 4, 0}));
        assert(near(gate.project(plane), {u, v, 2}));
        assert(near(ray.o, lens.ray(u, v, {42, 7}).o)); // aperture remains circular
      }
    V center = gate.project({}), right = gate.project({.25f, 0, 0}), top = gate.project({0, .25f, 0});
    assert(abs(w * (right.x - center.x) - h * (center.y - top.y)) < .0002f);
  }
  for (int i = 0; i < 12; ++i) {
    Ray r = lens.ray(.75f, .25f, {42, i});
    assert(near(r.at(-r.o.z / r.d.z), {1, 1, 0}));
  }
  try {
    Lens bad({0, 2, 0}, {}, 30);
    assert(false);
  } catch (const std::invalid_argument &) {
  }
  Softbox top({0, 3, 0}, {}, 1, 1, 2, 3, 1, .4f);
  assert(abs(length(top.axis) - 1) < 1.e-5f && abs(length(top.up) - 1) < 1.e-5f);
  assert(abs(dot(top.axis, top.up)) < 1.e-5f);
  assert(near(top.sample(.5f, .5f), top.p));
}

static void sampling() {
  auto shader = [](int x, int, Samples s) { return x < 8 ? V(.1f) : V(s.at(0), .2f, .35f); };
  Mesh pending;
  try {
    pending.trace({{0, 0, 1}, {0, 0, -1}});
    assert(false);
  } catch (const std::logic_error &) {
  }
  try {
    integrate(8, 1, 4, [](int, int, Samples) -> V { throw std::logic_error("shader"); });
    assert(false);
  } catch (const std::logic_error &e) {
    assert(std::string(e.what()) == "shader");
  }
  Frame baseline = integrate(16, 32, 1, shader);
  Frame quick = integrate(16, 32, 4, shader, .1f);
  assert(baseline.samples == 16 * 16 * 32 && quick.samples == 16 * (7 * 8 + 9 * 32));
  for (size_t i = 0; i < baseline.linear.size(); ++i)
    assert(near(baseline.linear[i], quick.linear[i]));
  try {
    integrate(4, 1, 2, [](int, int, Samples) { return V(std::numeric_limits<float>::infinity()); });
    assert(false);
  } catch (const std::runtime_error &) {
  }
}

int main() {
  optics();
  camera();
  sampling();
  std::cout << "PASS: dielectric slab, Fresnel, lens, overhead panel and sampling\n";
}
