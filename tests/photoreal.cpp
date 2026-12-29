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

static void compensatedFurnace() {
  V n{0, 0, 1}, t{1, 0, 0};
  constexpr int samples = 65536;
  float worst = 0;
  for (float z : {.0001f, .003f, .03f, .11f, .33f, .88f, 1.f}) {
    V wo{sqrtf(1 - z * z), 0, z};
    for (float rough : {0.f, .05f, .17f, .35f, .5f, .71f, .94f, 1.f}) {
      BSDF b(n, t, wo, 1, 1, rough, 0, 0);
      b.physical(1, 1, true, 0);
      double total = 0;
      for (int i = 0; i < samples; ++i) {
        V wi = b.sample(0, (i + .5f) / samples, fract(.754877666f * i));
        auto f = b.eval(wi);
        if (f.pdf > 0)
          total += f.value.x / f.pdf;
      }
      worst = max(worst, float(abs(total / samples - 1)));
    }
  }
  std::cout << "Compensated metal furnace worst error: " << worst << std::endl;
  assert(worst < .02f);

  // The compensation is per-channel, so it preferentially restores the
  // strongest channel without needing to brighten or desaturate the others.
  V color{.8f, .4f, .05f};
  BSDF b(n, t, n, color, 1, 1, 0, 0);
  b.physical(color, 1, true, 0);
  V a = b.eval<false>(n).value, corrected = b.eval(n).value / a;
  assert(corrected.x > corrected.y && corrected.y > corrected.z && corrected.z > 1);
}

static void metalEdges() {
  V n{0, 0, 1}, t{1, 0, 0};
  constexpr float c82 = .139173101f;
  for (V color : {V(0), V(1), V(.92f, .4f, .03f)}) {
    BSDF b(n, t, n, color, 1, .5f, 0, 0);
    V old = b.fresnel(c82);
    for (float strength : {0.f, .3f, 1.f}) {
      b.physical(color, 1, false, strength);
      assert(length(b.fresnel(c82) - mix(old, color, strength)) < 1e-6f);
      assert(length(b.fresnel(1) - color) < 1e-6f && b.fresnel(0).x == 1);
      for (int i = 0; i <= 1000; ++i) {
        V F = b.fresnel(i / 1000.f);
        for (int k = 0; k < 3; ++k)
          assert(F[k] >= 0 && F[k] <= 1);
      }
    }
  }
}

static void glassEnergy() {
  V n{0, 0, 1};
  constexpr int samples = 32768;
  for (float rough : {.01f, .35f, 1.f}) {
    for (float z : {.07f, .6f, 1.f}) {
      V d{sqrtf(1 - z * z), 0, -z};
      for (float from : {1.f, 1.52f}) {
        float to = from == 1 ? 1.52f : 1.f;
        Stream stream{84103};
        double total = 0;
        for (int i = 0; i < samples; ++i) {
          V u = stream.rnd();
          auto e = sampleGlass(d, n, n, from, to, rough, 0, -1, u.x, u.y, u.z, 0);
          assert(std::isfinite(e.weight.x) && e.weight.x >= 0 && e.weight.x <= 1.00001f);
          total += e.weight.x;
          if (e.weight.x != 0) {
            assert(abs(length(e.direction) - 1) < 1e-5f);
            assert(e.transmitted ? dot(e.direction, n) < 0 : dot(e.direction, n) > 0);
            assert(!e.transmitted || e.nextIor == to);
          }
        }
        assert(total / samples > .1 && total / samples <= 1.00001);
        if (rough == .01f && z > .5f)
          assert(total / samples > .99);
      }
    }
  }
  auto tir = sampleGlass(unit({1, 0, -.4f}), n, n, 1.52f, 1, 0, 0, -1, 0, 0, .9f, 0);
  assert(!tir.transmitted && tir.weight.x == 1 && tir.direction.z > 0);
  // An aggressive shading normal would send a smooth reflection below g.
  auto guarded = sampleGlass(-n, unit({1, 0, .3f}), n, 1, 1.52f, 0, 1, -1, 0, 0, 0, 0);
  assert(!guarded.transmitted && length(guarded.direction - n) < 1e-6f);
}

static void dispersiveGlass() {
  V n{0, 0, 1}, d = unit({1, 0, -.8f});
  constexpr float ior = 1.52f;
  assert(channelIor(ior, 1, 0) < ior && channelIor(ior, 1, 1) == ior &&
         channelIor(ior, 1, 2) > ior);
  assert(channelIor(1, 1, 2) == 1);
  V transmitted[3];
  for (int k = 0; k < 3; ++k) {
    auto e = sampleGlass(d, n, n, 1, ior, 0, 1, -1, 0, 0, .999f, (k + .5f) / 3);
    assert(e.transmitted && e.channel == k && e.nextIor == channelIor(ior, 1, k));
    transmitted[k] = e.direction;
    auto exit = sampleGlass(e.direction, n, n, e.nextIor, 1, 0, 1, k, 0, 0, .999f, .9f);
    assert(exit.transmitted && exit.channel == k && exit.nextIor == 1 && exit.weight.x == 1);
    assert(length(exit.direction - d) < 1e-5f);
  }
  assert(transmitted[0].x > transmitted[1].x && transmitted[1].x > transmitted[2].x);

  // Uniform white radiance on both sides must integrate to white. Verify
  // each reflection and transmission estimator against exact per-band Fresnel.
  constexpr int steps = 1024;
  V reflected, through;
  for (int i = 0; i < steps; ++i) {
    for (int k = 0; k < 3; ++k) {
      auto e = sampleGlass(d, n, n, 1, ior, 0, 1, -1, 0, 0, (i + .5f) / steps, (k + .5f) / 3);
      (e.transmitted ? through : reflected) += e.weight;
    }
  }
  reflected = reflected / (3 * steps);
  through = through / (3 * steps);
  for (int k = 0; k < 3; ++k) {
    float R = dielectric(d, n, 1, channelIor(ior, 1, k)).reflection;
    assert(abs(reflected[k] - R) < .001f && abs(through[k] - (1 - R)) < .001f);
  }
  assert(length(through + reflected - V(1)) < .001f);
}

int main() {
  const Samples base{0, 0};
  for (int spp : {64, 65, 128, 129, 256}) {
    const auto a = base.ordered(0, 0, spp);
    for (auto point : {std::pair{4096, 0}, std::pair{0, 4096}, std::pair{4096, 4096}}) {
      const auto b = base.ordered(point.first, point.second, spp);
      assert(a.order != b.order || a.seed != b.seed);
      assert(a.at(0) != b.at(0) || a.at(1) != b.at(1));
    }
    assert(base.ordered(4095, 4095, spp, 7).seed == 7);
  }
  paths();
  whiteFurnace();
  compensatedFurnace();
  metalEdges();
  glassEnergy();
  dispersiveGlass();
  // SCHOTT N-BK7 d and F lines. This is a two-coefficient fit, not Sellmeier.
  const double nd = 1.51680, vd = 64.17;
  auto index = [&](double nm) { return nd + (nd - 1) * cauchyShift(nm, vd); };
  assert(index(587.6) == nd && std::abs(index(486.1) - 1.52238) < .00015);
  assert(std::abs((nd - 1) / (index(486.1) - index(656.3)) - vd) < 1e-10);
  V white;
  float prior = 2;
  for (auto band : spectrum(float(vd))) {
    assert(band.index(float(nd)) < prior && band.index(1) == 1);
    prior = band.index(float(nd));
    white += band.response;
  }
  assert(length(white - V(12)) < 1.e-5f);
  panorama();
  scattering();
  std::cout << "PASS HDR, direction PDF, GGX energy, metal edge, rough and dispersive glass, "
               "display response\n";
}
