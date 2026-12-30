#pragma once
#include "math.hpp"
#include <stdexcept>
#include <vector>

// Cell-centred, conservative scalar transport. No hidden emitter or
// renormalization. Caller velocities use cells/second and +Y points up.
namespace prisma::dynamics {
class Transport {
  int nx, ny, nz;
  std::vector<double> mass, next;
  int index(int x, int y, int z) const { return (z * ny + y) * nx + x; }
  static void require(bool ok) {
    if (!ok)
      throw std::invalid_argument("invalid transport grid, source or velocity");
  }

public:
  Transport(int x, int y, int z) : nx(x), ny(y), nz(z) {
    require(x >= 2 && y >= 2 && z >= 2 && x <= 512 && y <= 512 && z <= 512 &&
            x * y * z <= 16777216);
    mass.resize(x * y * z);
    next.resize(mass.size());
  }
  double at(int x, int y, int z) const {
    return (x >= 0 && y >= 0 && z >= 0 && x < nx && y < ny && z < nz)
               ? mass[index(x, y, z)] : 0;
  }
  void add(int x, int y, int z, double amount) {
    require(x >= 0 && y >= 0 && z >= 0 && x < nx && y < ny && z < nz && amount >= 0);
    double &cell = mass[index(x, y, z)];
    require(std::isfinite(cell + amount));
    cell += amount;
  }
  void scale(double factor) {
    require(factor >= 0 && factor <= 1);
    for (double &v : mass)
      v *= factor;
  }
  double sample(V p) const {
    if (!(p.x > -1 && p.y > -1 && p.z > -1 && p.x < nx && p.y < ny && p.z < nz))
      return 0;
    int x = int(floorf(p.x)), y = int(floorf(p.y)), z = int(floorf(p.z));
    double u = p.x - x, v = p.y - y, w = p.z - z;
    double s = 0;
    for (int b = 0; b < 8; ++b)
      s += at(x+(b&1), y+((b>>1)&1), z+(b>>2)) *
           (b&1 ? u : 1-u) * (b&2 ? v : 1-v) * (b&4 ? w : 1-w);
    return s;
  }
  double total() const {
    double sum = 0;
    for (double v : mass)
      sum += v;
    return sum;
  }
  V centroid() const {
    double sum = 0, x = 0, y = 0, z = 0;
    for (int k = 0; k < nz; ++k)
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) {
          double m = mass[index(i, j, k)];
          sum += m;
          x += m * i;
          y += m * j;
          z += m * k;
        }
    require(sum > 0 && std::isfinite(sum));
    return {float(x / sum), float(y / sum), float(z / sum)};
  }
  // Forward remap (cloud in cell). In a closed box the part of the
  // footprint beyond a face stays in the boundary cell. Optional open
  // faces debit the outgoing mass, which is returned to the caller.
  template <class Flow> double advect(float dt, Flow velocity, bool open = false) {
    require(dt > 0 && dt <= 1);
    std::fill(next.begin(), next.end(), 0.);
    double loss = 0;
    for (int k = 0; k < nz; ++k)
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) {
          double m = mass[index(i, j, k)];
          if (!m)
            continue;
          V d = velocity(i, j, k) * dt;
          require(dot(d, d) <= 3.e8f);
          int x = int(floorf(d.x)), y = int(floorf(d.y)), z = int(floorf(d.z));
          double u = double(d.x) - x, v = double(d.y) - y, w = double(d.z) - z;
          for (int b = 0; b < 8; ++b) {
            double share = m * (b & 1 ? u : 1-u) * (b & 2 ? v : 1-v) * (b & 4 ? w : 1-w);
            int ix = i + x + (b & 1), iy = j + y + ((b >> 1) & 1), iz = k + z + (b >> 2);
            if (open && (ix < 0 || iy < 0 || iz < 0 || ix >= nx || iy >= ny || iz >= nz)) {
              loss += share;
              continue;
            }
            double &dest = next[index(std::clamp(ix, 0, nx-1), std::clamp(iy, 0, ny-1),
                                      std::clamp(iz, 0, nz-1))];
            dest += share;
            require(std::isfinite(dest));
          }
        }
    mass.swap(next);
    return loss;
  }
};
} // namespace prisma::dynamics
