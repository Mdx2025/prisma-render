#include "studio.hpp"
#include <prisma/obj.hpp>
#include <prisma/render.hpp>
#include <charconv>
#include <chrono>
#include <iostream>
#include <sstream>

using namespace atelier;
namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;
static double ms(Clock::time_point start) {
  return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

template <class T> static T number(std::string_view s, T low, T high) {
  T n{};
  auto [p, ec] = std::from_chars(s.data(), s.data() + s.size(), n);
  if (ec != std::errc{} || p != s.data() + s.size() || !(n >= low && n <= high))
    throw std::invalid_argument("out of range: " + std::string(s));
  return n;
}

int main(int argc, char **argv) try {
  if (argc == 2 && std::string_view(argv[1]) == "--help") {
    std::cout << "atelier perfume|alloy|lens NEW_DIRECTORY [options with defaults]\n"
                 "--frames 1 --width 384 --spp 16 --workers 4 --seed 0 --adaptive 0.12 --obj 1\n"
                 "--yaw 14 --light 0 --rough 0.19 --density 1 --aperture 0 --marine 0\n";
    return 0;
  }
  if (argc < 3 || argc % 2 == 0)
    throw std::invalid_argument("atelier perfume|alloy|lens NEW_DIRECTORY [--option value ...]");
  std::string_view subject(argv[1]);
  if (subject != "perfume" && subject != "alloy" && subject != "lens")
    throw std::invalid_argument("unknown subject");
  fs::path dir(argv[2]);
  int frames = 1, width = 384, spp = 16, workers = 4;
  float yaw = 14, shift = 0, rough = .19f, density = 1, tolerance = .12f, aperture = 0;
  unsigned seed = 0;
  bool exportObj = true, marine = false;
  for (int i = 3; i < argc; i += 2) {
    std::string_view k(argv[i]), v(argv[i + 1]);
    if (k == "--width")
      width = number(v, 16, 2048);
    else if (k == "--spp")
      spp = number(v, 1, 512);
    else if (k == "--frames")
      frames = number(v, 1, 360);
    else if (k == "--workers")
      workers = number(v, 1, 128);
    else if (k == "--yaw")
      yaw = number(v, -360.f, 360.f);
    else if (k == "--light")
      shift = number(v, -180.f, 180.f);
    else if (k == "--rough")
      rough = number(v, .01f, .6f);
    else if (k == "--density")
      density = number(v, 0.f, 4.f);
    else if (k == "--aperture")
      aperture = number(v, 0.f, .5f);
    else if (k == "--adaptive")
      tolerance = number(v, 0.f, 1.f);
    else if (k == "--marine")
      marine = number(v, 0, 1);
    else if (k == "--obj")
      exportObj = number(v, 0, 1);
    else if (k == "--seed")
      seed = number(v, 0u, 0xffffffffu);
    else
      throw std::invalid_argument("unknown option: " + std::string(k));
  }
  if (marine && subject != "perfume")
    throw std::invalid_argument("--marine is a perfume variation");
  if (!fs::create_directories(dir))
    throw std::invalid_argument("use a new output directory");
  auto start = Clock::now();
  Mesh mesh = subject == "perfume" ? perfume() : subject == "alloy" ? rings() : sphere();
  double model = ms(start);
  start = Clock::now();
  if (exportObj)
    writeObj(mesh, dir / "model.obj");
  double obj = exportObj ? ms(start) : 0;
  start = Clock::now();
  mesh.build();
  double bvh = ms(start);
  std::ofstream log(dir / "times.csv");
  log.exceptions(std::ios::failbit | std::ios::badbit);
  log << "frame,model_ms,obj_ms,bvh_ms,render_ms,save_ms,samples,triangles\n";
  for (int i = 0; i < frames; ++i) {
    start = Clock::now();
    float angle = rad(std::remainder(yaw + 360.f * i / frames, 360.f));
    Campaign scene(subject, angle, rad(shift), rough, density, marine);
    Lens camera(turn({0, 3.04f, 10}, angle), {0, 1.45f, 0}, 21.6f, aperture);
    auto image = integrate(
        width, spp, workers,
        [&](int x, int y, const Samples &s) {
          Ray r = camera.ray((x + s.at(0)) / width, (y + s.at(1)) / width, s);
          return scene.trace(mesh, r);
        },
        tolerance, seed);
    double renderTime = ms(start);
    start = Clock::now();
    std::ostringstream name;
    name << "frame-" << std::setw(3) << std::setfill('0') << i << ".ppm";
    save(image.linear, width, width, (dir / name.str()).string());
    log << i << ',' << (i ? 0 : model) << ',' << (i ? 0 : obj) << ',' << (i ? 0 : bvh) << ','
        << renderTime << ',' << ms(start) << ',' << image.samples << ',' << mesh.faces.size()
        << std::endl;
  }
  log.close();
  std::cout << subject << ": " << frames << " frame(s) in " << dir << '\n';
} catch (const std::exception &e) {
  std::cerr << "Prisma: " << e.what() << '\n';
  return 1;
}
