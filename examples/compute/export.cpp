// Local little-endian stream consumed by render.mjs. Export once per turn,
// not once per frame. WGSL vec3 members begin at 16-byte offsets.
#include "../knot/scene.hpp"
#include "../../benchmarks/atelier/number.hpp"
#include "../../benchmarks/atelier/studio.hpp"
#include <prisma/obj.hpp>
#include <bit>
#include <iostream>

using namespace prisma;

int main(int argc, char **argv) try {
  static_assert(std::endian::native == std::endian::little && sizeof(float) == 4);
  if (argc != 6)
    throw std::invalid_argument("usage: gpu-scene SCENE FRAMES NEW_DIRECTORY YAW LIGHT");
  std::string_view scene(argv[1]), arg(argv[2]);
  bool knot = scene == "knot";
  if (!knot && scene != "perfume" && scene != "alloy" && scene != "lens")
    throw std::invalid_argument("unknown scene");
  int frames = atelier::number(arg, 1, 360);
  float yaw = atelier::number(argv[4], -360.f, 360.f);
  float light = atelier::number(argv[5], -180.f, 180.f);
  std::filesystem::path dir(argv[3]);
  if (!std::filesystem::create_directories(dir))
    throw std::runtime_error("choose a new output directory");
  auto mesh = knot                 ? trefoil::knot()
              : scene == "perfume" ? atelier::perfume()
              : scene == "alloy"   ? atelier::rings()
                                   : atelier::sphere();
  writeObj(mesh, dir / (knot ? "knot.obj" : "model.obj"));
  mesh.build();
  auto nodes = mesh.linearNodes();
  Studio studio(mesh, trefoil::glaze);
  if (knot)
    trefoil::light(studio);
  else
    studio.lights = atelier::Campaign(scene, 0, rad(light), .19f, 1, false).panels;
  static_assert(atelier::Bottle == 0 && atelier::Cavity == 1 && atelier::LiquidTop == 2 &&
                atelier::Cap == 4 && atelier::Dark == 6 && atelier::Rose == 7 &&
                atelier::Light == 8 && atelier::LensBall == 9);

  std::vector<uint32_t> words{uint32_t(nodes.size()), uint32_t(mesh.faces.size()),
                              uint32_t(studio.lights.size()), uint32_t(frames)};
  auto put = [&](V v, float w) {
    for (float f : {v.x, v.y, v.z, w})
      words.push_back(std::bit_cast<uint32_t>(f));
  };
  for (auto &n : nodes) {
    put(n.box.lo, std::bit_cast<float>(uint32_t(n.first)));
    put(n.box.hi, std::bit_cast<float>(uint32_t(n.count)));
  }
  for (auto f : mesh.faces) {
    const auto &a = mesh.points[f.a], &b = mesh.points[f.b], &c = mesh.points[f.c];
    put(a.p, a.local.y);
    put(b.p, b.local.y);
    put(c.p, c.local.y);
    put(a.n, a.attr.x);
    put(b.n, 0);
    put(c.n, 0);
  }
  for (const auto &l : studio.lights) {
    put(l.p, l.width);
    put(l.axis, l.height);
    put(l.up, l.power);
    put(l.normal, l.reflection);
    put(l.rgb, 0);
  }
  put(studio.ambient, trefoil::span);
  put(trefoil::background, 0);
  for (int i = 0; i < frames; ++i) {
    auto r = knot ? trefoil::pose(i, frames)
                  : Basis::euler(0, rad(std::remainder(yaw + 360.f * i / frames, 360.f)), 0);
    put(r.x, 0);
    put(r.y, 0);
    put(r.z, 0);
  }
  std::cout.write(reinterpret_cast<const char *>(words.data()), words.size() * sizeof(uint32_t));
  std::cout.flush();
  if (!std::cout)
    throw std::runtime_error("scene export failed");
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
