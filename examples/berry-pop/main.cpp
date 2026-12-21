#include <prisma/render.hpp>
#include <charconv>
#include <iostream>
#include "geometry.hpp"

using namespace prisma;

static Finish berryFinish(const Vertex &v, Kind kind) {
  Finish mat;
  mat.gloss = .86f;
  mat.gel = 1;
  mat.base = {.537f, .0008f, .0006f};
  mat.tint = {1, .96f, .79f};
  mat.wrap = .36f;
  mat.rough = .154f + .02f * field(v.p * 3).value;
  mat.bump = field(v.p * 5.5f).grad * .018f + field(v.p * 16).grad * .003f;
  if (kind == Accent)
    mat = {{.96f, .35f, .018f}, {}, {1, .8f, .45f}, .105f, 1.05f, .32f, 0, 0};
  if (kind == Solid)
    mat = {{.046f, .279f, .012f}, {}, {.65f, 1, .49f}, .22f, .10f, .14f, 0, 0};
  if (kind == Solid) {
    float leaf = ease(.1f, .79f, length(V(v.p.x, 0, v.p.z)));
    mat.base *= .34f + 1.16f * leaf;
    if (v.attr.x < 2) {
      float mid = bell(v.attr.x / .047f);
      float rib = bell(sinf((v.attr.y - .18f * abs(v.attr.x)) * 27) / .19f);
      mat.base = mat.base * (1 - .26f * abs(v.attr.x) + .52f * mid + .13f * rib);
      mat.base += V(.044f, .084f, .002f) * (leaf + .42f * mid);
    }
  }
  return mat;
}

static void lightStudio(Studio &studio) {
  studio.ambient = {.47, .31, .34};
  auto panel = [&](V p, V rgb, float w, float h, float energy, float shine, float angle) {
    studio.lights.emplace_back(p, V(0), rgb, w, h, energy, shine, angle);
  };
  panel({-2, 4, 4}, {1, .73, .84}, 5, 2.6, 22, .49, -.28);
  panel({4, 1.8, 1}, {1, .86, .9}, .74, 3.4, 16, 1.52, .25);
  panel({-3, -.65, -.38}, {1, .064, 1.13}, .96, 5, 10, 2.51, -.36);
  panel({.8, 3.5, -1.85}, {1, .084, 1.13}, 5, .86, 12, 3.25, .16);
  panel({.7, -3.5, 2}, {1, .36, .32}, 4, 2, 7, 1.16, -.6);
  panel({.24, -.32, 3.32}, {1, .61, .71}, 6.8, 4.9, 6, 7.12, .52);
  studio.lights.back().window = true;
}

template <class T> T number(const char *arg) {
  T value;
  auto end = arg + std::char_traits<char>::length(arg);
  auto [ptr, error] = std::from_chars(arg, end, value);
  if (error != std::errc{} || ptr != end)
    throw std::invalid_argument("invalid numeric argument");
  return value;
}

int main(int argc, char **argv) try {
  bool macro = argc == 7 && std::string(argv[6]) == "--macro";
  if (argc != 6 && !macro)
    throw std::invalid_argument("Usage: prisma FRUIT_ID WIDTH SPP THREADS file.ppm [--macro]");
  int f = number<int>(argv[1]);
  int w = number<int>(argv[2]), s = number<int>(argv[3]);
  int workers = std::string(argv[4]) == "auto" ? defaultWorkers() : number<int>(argv[4]);
  if (!(f >= 0 && f <= 1) || w < 64 || w > 8192 || w % 16 || s < 1 || s > 4096 || workers < 1 ||
      workers > 128)
    throw std::out_of_range("outside render limits");
  Mesh scene;
  loadFruit(scene, "build/" + std::to_string(f) + ".mesh");
  scene.build();
  Studio studio(scene, berryFinish);
  lightStudio(studio);
  render(scene, studio, {1.72f, .33716f, .592f}, macro ? 1.32f : 2.944f, w, s, workers, argv[5]);
  std::cerr << scene.faces.size() << " triangles, " << w << "x" << w << ", " << s << " spp\n";
  return 0;
} catch (const std::exception &ex) {
  std::cerr << "Prisma: " << ex.what() << "\n";
  return 1;
}
