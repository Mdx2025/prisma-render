#include "lighting.hpp"
#include <iostream>

namespace {
int number(const char *arg, int lo, int hi) {
  size_t end = 0;
  int value = std::stoi(arg, &end);
  if (arg[end] || value < lo || value > hi)
    throw std::invalid_argument("portrait argument out of range");
  return value;
}
} // namespace

int main(int argc, char **argv) try {
  using namespace sol;
  if (argc != 8)
    throw std::invalid_argument("sol output.ppm frame width spp yaw left|right workers");
  Pose pose = Pose::at(number(argv[2],0,47));
  int width = number(argv[3],32,4096), spp = number(argv[4],1,256);
  float yaw = rad(number(argv[5],-30,30));
  std::string light = argv[6];
  if (light != "left" && light != "right")
    throw std::invalid_argument("expected left or right");
  int workers = number(argv[7],1,128);
  Mesh mesh;
  model(mesh,pose);
  mesh.build();
  auto result = integrate(width,spp,workers,Shot{mesh,pose,width,yaw,light=="right"});
  save(result.linear,width,width,argv[1]);
  std::cout << "{\"triangles\":" << mesh.faces.size() << ",\"blink\":" << pose.blink
            << ",\"smile\":" << pose.smile << ",\"samples\":" << result.samples << "}\n";
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
