#include <prisma/obj.hpp>
#include <cassert>
#include <iterator>
#include <string>

using namespace prisma;

int main() {
  Mesh mesh;
  auto rejected = [&](const char *path) {
    try {
      writeObj(mesh, path);
      return false;
    } catch (const std::invalid_argument &) {
      return true;
    }
  };
  const char *path = "build/triangle.obj";
  assert(rejected(path));
  mesh.put({{0, 0, 0}, {0, 0, 1}});
  mesh.put({{1, 0, 0}});
  mesh.put({{0, 1, 0}});
  mesh.face(0, 1, 2, Solid);
  writeObj(mesh, path);
  mesh.faces[0].a = -1;
  assert(rejected(path));
  mesh.faces[0].a = 0;
  mesh.points[2].p.x = std::numeric_limits<float>::infinity();
  assert(rejected(path));
  std::ifstream in(path);
  std::string data{std::istreambuf_iterator<char>(in), {}};
  assert(data == "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n");
}
