#include <prisma/transport.hpp>
#include <cassert>
#include <iomanip>
#include <iostream>
#include <limits>

using namespace prisma;
using dynamics::Transport;

int main() {
  Transport cloud(40, 40, 40);
  V origin(12, 16, 24), speed(2, 1, -1.5f);
  for (int z = -4; z <= 4; ++z)
    for (int y = -4; y <= 4; ++y)
      for (int x = -4; x <= 4; ++x) {
        int r2 = x * x + y * y + z * z;
        if (r2 < 16)
          cloud.add(12+x, 16+y, 24+z, 16-r2);
      }
  double initial = cloud.total();
  assert(initial > 0 && length(cloud.centroid() - origin) == 0);
  std::cout << std::setprecision(12);
  for (int i = 1; i <= 120; ++i) {
    double out = cloud.advect(1.f/24, [&](int, int, int) { return speed; });
    V predicted = origin + speed * (i / 24.f);
    V c = cloud.centroid();
    float error = length(c - predicted);
    double m = cloud.total();
    assert(out == 0 && abs(initial-m) <= initial * .03 && error < 1);
    std::cout << "{\"step\":" << i << ",\"mass\":" << m << ",\"center\":["
              << c.x << "," << c.y << "," << c.z << "],\"error_cells\":" << error << "}\n";
  }
  // Distinguish a closed, no-flux boundary from a measured outflow.
  Transport wall(4, 4, 4);
  wall.add(3, 2, 0, 8);
  auto flow = [](int, int, int) { return V(1, 0, 0); };
  auto closedLoss = wall.advect(.5f, flow);
  assert(closedLoss == 0 && wall.at(3, 2, 0) == 8);
  auto openLoss = wall.advect(.5f, flow, true);
  assert(openLoss == 4 && wall.total() == 4);
  try {
    wall.advect(.5f, [](int, int, int) { return V(std::numeric_limits<float>::quiet_NaN()); });
    return 1;
  } catch (const std::invalid_argument &) {
    assert(wall.total() == 4);
  }
  std::cerr << "Cloud: 120 steps, centroid within a cell and mass drift under 3%\n";
}
