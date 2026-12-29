#include <prisma/plume.hpp>
#include <cassert>
#include <iostream>

using namespace prisma;
using dynamics::Plume;

int main() {
  Plume hot(12, 24, 12), cold = hot;
  V a(6, 8, 0), b(6, 8, 11), bg(.013f);
  assert(length(hot.radiance(a, b, 24, bg, .4f, 7) - bg) == 0);
  hot.source(6, 2, 6, 10, 1);
  cold.source(6, 2, 6, 10, 0);
  auto still = [](int, int, int) { return V(); };
  for (int i = 0; i < 6; ++i) {
    double loss = hot.advance(.125f, still, 8, 0, false);
    cold.advance(.125f, still, 8, 0, false);
    assert(!loss && hot.mass() == cold.mass() && hot.mass() == 10);
  }
  assert(hot.centroid().y == 8 && cold.centroid().y == 2);
  V lit = hot.radiance(a, b, 48, bg, .4f, 7);
  V dim = hot.radiance(a, b, 48, bg, .4f, 0);
  assert(lit.x > dim.x + 1 && lit.x > lit.z && dim.x > bg.x);
  assert(length(hot.radiance(a, b, 48, bg, 0, 7) - bg) == 0);
  hot.advance(.25f, still, 0, 4, false);
  assert(abs(hot.heat() - 10 / exp(1.)) < 1.e-6);
  assert(hot.radiance(a, b, 48, bg, .4f, 7).x < lit.x);
  std::cout << "PASS: heat, buoyant drift, extinction, cooling and hot/cold light\n";
}
