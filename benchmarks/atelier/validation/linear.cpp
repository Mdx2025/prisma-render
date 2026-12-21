// High-sample control independent of display mapping, file encoding and backdrop area.
#include "../studio.hpp"
#include <prisma/render.hpp>
#include <iomanip>
#include <iostream>

using namespace atelier;

static void check(std::string_view name, Mesh mesh, float yaw, bool marine = false) {
  constexpr int width = 256;
  mesh.build();
  float angle = rad(yaw);
  Campaign scene(marine ? "perfume" : name, angle, 0, .19f, 1, marine);
  V eye = turn({0, 3.04f, 10}, angle), target{0, 1.45f, 0};
  Lens pinhole(eye, target, 21.6f), lens(eye, target, 21.6f, marine ? .12f : 0);
  auto shade = [&](int x, int y, const Samples &s) {
    return scene.trace(mesh, lens.ray((x + s.at(0)) / width, (y + s.at(1)) / width, s));
  };
  std::vector<int> mask;
  for (int y = 0; y < width; ++y)
    for (int x = 0; x < width; ++x) {
      auto ray = pinhole.ray((x + .5f) / width, (y + .5f) / width, {0, 0});
      if (mesh.trace<true>(ray).id >= 0)
        mask.push_back(y * width + x);
    }
  if (mask.empty())
    throw std::runtime_error("missing subject");
  Frame reference = integrate(width, 512, 4, shade, 0, 8109743);
  Frame fixed = integrate(width, 32, 4, shade);
  Frame fast = integrate(width, 32, 4, shade, .12f);
  auto brightness = [&](int i) { return dot(reference.linear[i], {.2126f, .7152f, .0722f}); };
  std::sort(mask.begin(), mask.end(), [&](int a, int b) {
    float x = brightness(a), y = brightness(b);
    return x == y ? a < b : x > y;
  });
  auto rmse = [&](const Frame &candidate, size_t n) {
    double error = 0;
    for (size_t j = 0; j < n; ++j) {
      int i = mask[j];
      V d = candidate.linear[i] - reference.linear[i];
      error += dot(d, d);
    }
    return std::sqrt(error / (3 * n));
  };
  for (size_t n : {mask.size(), (mask.size() + 9) / 10}) {
    double a = rmse(fixed, n), b = rmse(fast, n);
    if (!(a > 0 && std::isfinite(b)))
      throw std::runtime_error("invalid comparison");
    std::cout << name << ',' << (n == mask.size() ? "object" : "brightest_10pct") << ',' << n << ','
              << a << ',' << b << ',' << b / a << ',' << fixed.samples << ',' << fast.samples
              << std::endl;
  }
}

int main() {
  std::cout
      << std::setprecision(10)
      << "case,region,pixels,uniform_rmse,adaptive_rmse,ratio,uniform_samples,adaptive_samples\n";
  check("perfume", perfume(), 19);
  check("marine", perfume(), -26, true);
  check("alloy", rings(), 14);
  check("lens", sphere(), 14);
}
