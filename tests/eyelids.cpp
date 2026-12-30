#include <prisma/eyelids.hpp>
#include <cassert>
#include <iostream>
using namespace prisma;
using namespace prisma::portrait;

int main() {
  Orbit o{{4,-22,30},13,.27f};
  Mesh empty;
  for (float b : {-1.f,NAN,1.01f}) {
    bool rejected = false;
    try {
      o.append(empty,b,1,2);
    } catch (const std::invalid_argument &) {
      rejected = true;
    }
    assert(rejected && empty.points.empty());
  }
  for (int i = 0; i <= 32; ++i) {
    float b = float(i)/32;
    Mesh mesh;
    o.append(mesh,b,1,2);
    for (int j = -48; j <= 48; ++j) {
      float u = float(j)/48;
      float gap = Orbit::margin(u,true,b) - Orbit::margin(u,false,b);
      assert(gap >= -1.e-7f);
      if (b == 1 || abs(j) == 48)
        assert(abs(gap) < 1.e-7f);
    }
    for (auto f : mesh.faces) {
      V a = mesh.points[f.a].p-o.center, d = mesh.points[f.b].p-o.center,
        c = mesh.points[f.c].p-o.center;
      V axis = unit(a+d+c);
      if (mesh.points[f.a].attr.x == 2) {
        // A single separating plane for all three vertices proves that
        // the entire triangle is outside the convex eyeball.
        assert(min({dot(a,axis),dot(d,axis),dot(c,axis)}) > o.radius);
        assert(dot(axis,cross(d-a,c-a)) > 0);
      } else {
        assert(max({length(a),length(d),length(c)}) <= o.radius+.0001f);
      }
    }
  }
  std::cout << "PASS: aperture, winding and triangle clearance through 33 poses\n";
}
