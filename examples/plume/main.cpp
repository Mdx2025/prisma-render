// Usage: build/plume [last frame] [width] [emission] [yaw in degrees] [first frame] > plume.ppm
#include <prisma/plume.hpp>
#include <prisma/render.hpp>
#include <iostream>
#include <string>

using namespace prisma;
using dynamics::Plume;

static double inject(Plume &field, float t) {
  double added = 0;
  for (int z = 22; z < 34; ++z)
    for (int x = 22; x < 34; ++x) {
      float r = sq(x-27.5f-1.6f*sinf(4*t)) + sq(z-27.5f-1.4f*cosf(5*t));
      if (r > 23)
        continue;
      float q = (.63f + .14f*sinf(11*t) + .08f*cosf(19*t)) * bell(r / 12.f);
      field.source(x, 2, z, q, 1);
      added += q;
    }
  return added;
}

static unsigned char display(float x) {
  float y = x * (2.51f*x + .03f) / (x*(2.43f*x + .59f) + .14f);
  return static_cast<unsigned char>(.5f + 255 * powf(sat(y), 1/2.2f));
}

static void render(const Plume &field, int frame, int w, float emission, float yaw) {
  V forward(sinf(yaw), 0, -cosf(yaw)), right(cosf(yaw), 0, sinf(yaw));
  int h = w * 3 / 2;
  std::cout << "P6\n" << w << " " << h << "\n255\n";
  std::vector<unsigned char> rgb(3*w*h);
  detail::parallelRows(h, defaultWorkers(), [&](int j) {
    for (int i = 0; i < w; ++i) {
      float high = 1 - (j+.5f)/h;
      float x = ((i+.5f)/w - .5f) * 49;
      V p = V(27.5f, -9 + high * 73.5f, 27.5f) + right * x;
      V bg = mix(V(.017f, .012f, .018f), V(.003f, .006f, .015f), high);
      // A narrow brass burner below the grid with a raised rounded rim.
      // The coordinate warp is optional *shading* detail in object space;
      // it never feeds back into the transport ledger or the next frame.
      V color;
      float radius = 6.35f + .6f * ease(.25f, .75f, p.y) + .26f * ease(-4, -5, p.y);
      if (p.y < 1.8f && abs(x) < radius) {
        float a = asinf(x/radius);
        float gloss = .06f + .5f*bell((a+.66f)*5) + .9f*bell((a-.77f)*12)
                          + .25f*bell((a-.55f)*4);
        float ridge = .12f*bell((p.y-.2f)*9) + .05f*bell((p.y+4)*7);
        float brushed = .91f + .1f*noise({3*a, p.y*9, .5f});
        color = V(.47f, .24f, .075f) * (brushed * gloss * (.65f + .3f*cosf(p.y*2)))
              + V(1, .7f, .43f) * (ridge + emission*.26f*bell((p.y-1.8f)*1.8f));
      } else {
        float t = frame/24.f;
        auto detail = [&](V sample) {
          V q = sample - V(0, 24*t, 0);
          float a = ease(1.6f, 11, sample.y);
          V warp = cross(::prisma::field(q * V(.116f, .067f, .145f)).grad, V(.8f, .25f, -.74f));
          V fine = ::prisma::field(q * V(.34f, .15f, .28f) + warp * .16f).grad;
          return sample + (warp * 1.72f + fine * .52f) * a;
        };
        color = field.integrate(p - forward*33, p + forward*33, 145, bg, .22f, emission, detail);
      }
      auto pixel = &rgb[3*(j*w+i)];
      pixel[0] = display(color.x);
      pixel[1] = display(color.y);
      pixel[2] = display(color.z);
    }
  });
  std::cout.write(reinterpret_cast<const char *>(rgb.data()), rgb.size());
}

static float argument(const char *arg) {
  size_t end;
  float value = std::stof(arg, &end);
  if (arg[end] || !std::isfinite(value))
    throw std::invalid_argument("invalid plume argument");
  return value;
}

static int whole(const char *arg, int lo, int hi) {
  size_t end;
  int value = std::stoi(arg, &end);
  if (arg[end] || value < lo || value > hi)
    throw std::invalid_argument("plume argument out of range");
  return value;
}

int main(int argc, char **argv) try {
  int last = argc > 1 ? whole(argv[1],0,599) : 63, w = argc > 2 ? whole(argv[2],16,2048) : 256;
  float emission = argc > 3 ? argument(argv[3]) : 4, yaw = argc > 4 ? rad(argument(argv[4])) : 0;
  int first = argc > 5 ? whole(argv[5],0,last) : last;
  if (argc > 6 || emission < 0 || emission > 100 || !std::isfinite(yaw))
    throw std::invalid_argument("plume LAST WIDTH EMISSION YAW [FIRST]");
  Plume field(56, 84, 56);
  double added = 0, lost = 0;
  for (int tick = 0; tick <= last*2; ++tick) {
    float t = tick/48.f;
    added += inject(field, t);
    auto wind = [&](int x, int y, int z) {
      float u = (x-27.5f)*.24f, v = y*.3f, w = (z-27.5f)*.22f;
      // Alternating crosswinds shear the source in all three axes.
      return V(6*sinf(v-5*t) + 8*cosf(w-3*t) + 4*sinf(w+v+9*t),
               13 + 5*sinf(u+w-6*t) + 7*cosf(w+4*t),
               8*sinf(u+2*t) + 5*cosf(v-4*t));
    };
    lost += field.advance(1.f/48, wind, 35, 1.78f);
    if (abs(added-lost-field.mass()) > 1.e-8 * added)
      throw std::runtime_error("density ledger mismatch");
    int frame = tick/2;
    if (tick % 2 == 0 && frame >= first) {
      render(field, frame, w, emission, yaw);
      if (!std::cout)
        throw std::runtime_error("cannot write plume frame");
      std::cerr << "frame " << frame << " injected " << added << " retained " << field.mass()
                << " outflow " << lost << " heat " << field.heat() << '\n';
    }
  }
  return 0;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
