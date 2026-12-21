// Sweep a circle along a trefoil, export the mesh and render a turntable.
#include <prisma/obj.hpp>
#include <prisma/render.hpp>
#include <charconv>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <sstream>

using namespace prisma;
namespace fs = std::filesystem;

static V curve(float t) {
  return {sinf(t) + 2 * sinf(2 * t), cosf(t) - 2 * cosf(2 * t), -sinf(3 * t)};
}

static Mesh knot() {
  constexpr int rings = 256, sides = 48;
  constexpr float radius = .56f;
  Mesh mesh;
  for (int i = 0; i < rings; ++i) {
    float t = tau * i / rings;
    V center = curve(t);
    V tangent = unit(curve(t + .001f) - curve(t - .001f));
    // This curve never points along Z, so the frame closes without a twist.
    V u = unit(cross(tangent, {0, 0, 1})), v = cross(tangent, u);
    for (int j = 0; j < sides; ++j) {
      float a = tau * j / sides;
      V normal = u * cosf(a) + v * sinf(a);
      V p = center + normal * radius;
      mesh.put({p, normal, p});
    }
  }
  for (int i = 0; i < rings; ++i) {
    int row = i * sides, next = (i + 1) % rings * sides;
    for (int j = 0; j < sides; ++j) {
      int k = (j + 1) % sides;
      mesh.quad(row + j, row + k, next + k, next + j, Solid);
    }
  }
  return mesh;
}

static Finish glaze(const Vertex &v, Kind) {
  Finish mat;
  mat.base = mix(V(.012f, .036f, .19f), V(.02f, .52f, .62f), ease(-2.4f, 2.5f, v.local.y));
  mat.rough = .19f;
  return mat;
}

static int number(const char *arg, int limit) {
  int n = 0;
  auto end = arg + std::char_traits<char>::length(arg);
  auto [ptr, error] = std::from_chars(arg, end, n);
  if (error != std::errc{} || ptr != end || n < 1 || n > limit)
    throw std::invalid_argument("expected an integer from 1 to " + std::to_string(limit));
  return n;
}

int main(int argc, char **argv) try {
  if (argc != 5)
    throw std::invalid_argument("usage: knot FRAMES WIDTH SPP NEW_DIRECTORY");
  int frames = number(argv[1], 360), width = number(argv[2], 2048), spp = number(argv[3], 256);
  fs::path dir(argv[4]);
  if (!fs::create_directories(dir))
    throw std::runtime_error("choose a new output directory");
  const Mesh model = knot();
  writeObj(model, dir / "knot.obj");
  for (int i = 0; i < frames; ++i) {
    Mesh pose = model;
    auto rotate = Basis::euler(rad(-8), tau * i / frames, rad(12));
    for (auto &point : pose.points) {
      point.p = rotate(point.p);
      point.n = rotate(point.n);
    }
    pose.build();
    Studio studio(pose, glaze);
    studio.ambient = {.12f, .12f, .22f};
    studio.lights.emplace_back(V(-5, 6, 5), V(), V(1), 5, 2, 85, 1.3f, -.4f);
    studio.lights.emplace_back(V(5, 1, 1), V(), V(.65f, .87f, 1), 1, 6, 23, 2, .3f);
    studio.lights.emplace_back(V(-2, 2, -5), V(), V(1, .55f, .22f), 5, 1, 72, 3, .5f);
    studio.lights.emplace_back(V(1, -5, 1), V(), V(.28f, .55f, 1), 4, 1, 18, 2, -.2f);
    std::ostringstream name;
    name << "frame-" << std::setfill('0') << std::setw(3) << i << ".ppm";
    render(pose, studio, {.004f, .007f, .018f}, 8.f, width, spp, 4, (dir / name.str()).string());
  }
  std::cout << model.faces.size() << " triangles, " << frames << " frame(s) in " << dir << '\n';
} catch (const std::exception &ex) {
  std::cerr << "Prisma: " << ex.what() << '\n';
  return 1;
}
