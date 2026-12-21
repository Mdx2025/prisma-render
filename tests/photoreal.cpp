#include <prisma/photoreal.hpp>
#include <cassert>
#include <iostream>

using namespace prisma;
using namespace prisma::photo;

static void panorama() {
  std::string header = "#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 4 +X 8\n";
  std::string data = header;
  for (int i = 0; i < 4; i++) {
    for (int k : {2, 2, 0, 8, 136, 128, 136, 64, 136, 32, 136, 129})
      data.push_back(char(k));
  }
  std::istringstream input(data);
  Panorama constant(input, rad(74));
  assert(abs(constant.mean - luma({1, .5f, .25f})) < 1e-6f);
  Stream random{6992};
  V average;
  for (int i = 0; i < 40000; ++i) {
    V u = random.rnd();
    float a, b;
    auto d = constant.sample(u.x, u.y, u.z, a);
    auto light = constant.lookup(d, b);
    assert(abs(length(d) - 1) < 1e-5f);
    assert(abs(a - b) < 1e-7f && abs(a * 4 * pi - 1) < 1e-5f);
    assert(length(light - V(1, .5f, .25f)) < 1e-5f);
    average += d;
  }
  assert(length(average / 40000) < .016f);
  // Uniform solid angles in a single row. Four nonzero columns have
  // probability 1/8, 1/8, 4/8 and 2/8, with zero plateaus on both sides.
  // Check interval boundaries as well as interiors of the inverse CDF.
  std::string row = "#?RGBE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 8\n";
  for (int i : {2, 2, 0, 8})
    row.push_back(char(i));
  for (int i = 0; i < 3; ++i)
    for (int k : {8, 0, 1, 1, 0, 4, 2, 0, 0})
      row.push_back(char(k));
  row.append(2, char(136));
  std::istringstream strip(row);
  Panorama sparse(strip);
  int columns[] = {1, 2, 4, 4, 4, 4, 5, 5};
  for (int i = 0; i <= 32768; ++i) {
    float pdf;
    auto d = sparse.sample(i / 32768.f, .5f, .5f, pdf);
    int x = columns[min(i / 4096, 7)];
    float phi = ((x + .5f) / 8 - .5f) * tau;
    assert(length(d - V(sinf(phi), 0, cosf(phi))) < 1e-6f);
    assert(abs(pdf * 4 * pi - (x == 4 ? 4 : x == 5 ? 2 : 1)) < 1e-5f);
  }
  for (auto broken : {header, header + "xx", data.substr(0, data.size() - 1),
                      header + std::string("\2\2\0\10\0", 5)}) {
    std::istringstream src(broken);
    try {
      Panorama p(src);
      assert(false);
    } catch (const std::runtime_error &) {
    }
  }
}

static void scattering() {
  V n{0, 0, 1}, t{1, 0, 0};
  for (float metal : {0.f, 1.f}) {
    for (float angle : {0.f, .8f}) {
      V view = unit({angle, 0, 1});
      BSDF bsdf(n, t, view, .68f, metal, .52f, .46f, 0);
      Stream random{2305};
      double cosine = 0, importance = 0;
      int runs = 120000;
      for (int i = 0; i < runs; ++i) {
        auto u = random.rnd();
        float r = sqrtf(u.x);
        V d = {r * sinf(tau * u.y), r * cosf(tau * u.y), sqrtf(1 - u.x)};
        cosine += bsdf.eval(d).value.x * pi / d.z;
        V next = bsdf.sample(u.z, u.x, u.y);
        assert(abs(length(next) - 1) < 1e-4f);
        auto f = bsdf.eval(next);
        if (f.pdf > 0)
          importance += f.value.x / f.pdf;
      }
      assert(importance / runs > .45 && importance / runs < .75);
      assert(abs(importance - cosine) / runs < .018);
    }
  }
  assert(abs(powerWeight(7, 3) + powerWeight(3, 7) - 1) < 1.e-6f);
  assert(film(0) == 0 && film(.01f) < film(.18f) && film(.18f) < film(1) && film(1) < film(5));
}
static void paths() {
  for (int depth : {0, 1, 3, 12, 32}) {
    for (int n : {8, 32, 64, 128, 256}) {
      for (int dim = 4; dim < 14; ++dim) {
        bool used[256]{};
        for (int i = 0; i < n; ++i) {
          PathSamples s({45713u, i}, depth);
          float value = s.at(dim);
          int bin = int(value * n);
          assert(value >= 0 && value < 1 && !used[bin]);
          used[bin] = true;
        }
      }
    }
  }
  try {
    PathSamples invalid({0u, 256}, 0);
    assert(false);
  } catch (const std::out_of_range &) {
  }
}

// A uniform white field must not brighten a white opaque surface at
// grazing angles. No pixel clamping, lights or display transform here.
static void whiteFurnace() {
  float worst = 0;
  V n{0, 0, 1}, tangent{1, 0, 0}, incoming = unit({-.33f, .16f, 1});
  for (float z : {.11f, .33f, .88f, 1.f}) {
    for (float rough : {.2f, .5f, .88f}) {
      V view{sqrtf(1 - z * z), 0, z};
      BSDF b(n, tangent, view, 1, 0, rough, 0, 0), reverse(n, tangent, incoming, 1, 0, rough, 0, 0);
      float a = b.eval(incoming).value.x / incoming.z;
      float r = reverse.eval(view).value.x / view.z;
      assert(abs(a - r) < 1e-4f * max(1.f, a));
      Stream stream{52429};
      double energy = 0;
      constexpr int samples = 90000;
      for (int i = 0; i < samples; ++i) {
        auto u = stream.rnd();
        auto f = b.eval(b.sample(u.x, u.y, u.z));
        if (f.pdf > 0)
          energy += f.value.x / f.pdf;
      }
      worst = max(worst, float(abs(energy / samples - 1)));
    }
  }
  std::cout << "White furnace worst error: " << worst << std::endl;
  assert(worst < .025f);
}

int main() {
  paths();
  whiteFurnace();
  panorama();
  scattering();
  std::cout << "PASS HDR, direction PDF, GGX energy and display response\n";
}
