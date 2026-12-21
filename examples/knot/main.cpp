// Sweep a circle along a trefoil, export the mesh and render a turntable.
#include "scene.hpp"
#include <prisma/obj.hpp>
#include <prisma/render.hpp>
#include <charconv>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <sstream>

using namespace prisma;
namespace fs = std::filesystem;

static int number(const char *arg, int limit) {
  int n = 0;
  auto end = arg + std::char_traits<char>::length(arg);
  auto [ptr, error] = std::from_chars(arg, end, n);
  if (error != std::errc{} || ptr != end || n < 1 || n > limit)
    throw std::invalid_argument("expected an integer from 1 to " + std::to_string(limit));
  return n;
}

int main(int argc, char **argv) try {
  if (argc != 5 && argc != 6)
    throw std::invalid_argument("usage: knot FRAMES WIDTH SPP NEW_DIRECTORY [WORKERS]");
  int frames = number(argv[1], 360), width = number(argv[2], 2048), spp = number(argv[3], 256);
  int workers = argc == 6 ? number(argv[5], 128) : defaultWorkers();
  fs::path dir(argv[4]);
  if (!fs::create_directories(dir))
    throw std::runtime_error("choose a new output directory");
  const Mesh model = trefoil::knot();
  writeObj(model, dir / "knot.obj");
  Mesh pose = model;
  for (int i = 0; i < frames; ++i) {
    if (i)
      pose.points = model.points;
    auto rotate = trefoil::pose(i, frames);
    for (auto &point : pose.points) {
      point.p = rotate(point.p);
      point.n = rotate(point.n);
    }
    if (i)
      pose.refit();
    else
      pose.build();
    Studio studio(pose, trefoil::glaze);
    trefoil::light(studio);
    std::ostringstream name;
    name << "frame-" << std::setfill('0') << std::setw(3) << i << ".ppm";
    render(pose, studio, trefoil::background, trefoil::span, width, spp, workers,
           (dir / name.str()).string());
  }
  std::cout << model.faces.size() << " triangles, " << frames << " frame(s) in " << dir << '\n';
} catch (const std::exception &ex) {
  std::cerr << "Prisma: " << ex.what() << '\n';
  return 1;
}
