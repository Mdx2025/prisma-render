// Export just Mira's geometry using Studio's local mesh wire format. No pigment.
#include "../../examples/portrait/mira.hpp"
#include "textures.hpp"
#include <fstream>

using namespace prisma;
using namespace prisma::portrait;

int main(int argc, char **argv) {
  if (argc != 3)
    return 2;
  workbench::Map chart(argv[1], true);
  if (chart.w != 1254 || chart.h != 1254)
    return 2;
  std::vector<V> texels;
  for (int i = 0; i < chart.w * chart.h; ++i)
    texels.push_back(chart.texel(i));
  Reference ref(texels, chart.w, chart.h);
  Mesh m;
  Profile skull(mira::head);
  mira::bust(m, skull);
  mira::groom(m, skull, ref, 9000);
  std::ofstream out(argv[2], std::ios::binary);
  auto put = [&](auto v) { out.write(reinterpret_cast<const char *>(&v), sizeof v); };
  auto vector = [&](V v) {
    put(v.x);
    put(v.y);
    put(v.z);
  };
  put(uint32_t(m.points.size()));
  put(uint32_t(m.faces.size()));
  Box box;
  for (auto &v : m.points)
    box.add(v.p * .001f);
  vector(box.lo);
  vector(box.hi);
  for (auto &v : m.points)
    vector(v.p * .001f);
  for (auto &v : m.points)
    vector(v.n);
  for (auto f : m.faces) {
    put(uint32_t(f.a));
    put(uint32_t(f.b));
    put(uint32_t(f.c));
  }
  out.close();
  return !out;
}
