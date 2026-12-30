#pragma once
#include <prisma/eyelids.hpp>
#include <prisma/render.hpp>

// A wholly synthetic study, in millimetres. No picture, UV texture atlas,
// projected highlights or captured shadows are inputs to this head.
namespace sol {
using namespace prisma;
using namespace prisma::portrait;

enum Part { Skin, Eye, Lid, Ear, Neck, Collar, Hair, Brow, Lash };
constexpr Section head[] = {
    {2, -4, 4, -9, 5},       {6, -25, 25, -10, 32}, {17, -45, 45, -10, 53},
    {34, -60, 60, -8, 73},   {57, -69, 69, -6, 83}, {84, -72, 72, -3, 86},
    {106, -70, 70, -2, 84},  {125, -70, 70, -2, 84},{143, -66, 66, 1, 80},
    {163, -61, 61, 6, 73},   {181, -54, 54, 16, 62},{198, -40, 40, 36, 44},
    {209, -23, 23, 55, 27},  {215, -11, 11, 64, 13},{216, -2, 2, 65, 3}};
constexpr Section neck[] = {
    {156,-34,34,-4,44}, {204,-36,36,1,40}, {240,-39,39,0,41},
    {253,-50,50,0,45}, {273,-93,93,-3,53}, {322,-124,124,-3,62}};
constexpr Section shirt[] = {
    {232,-43,43,0,44},{234,-44,44,0,45},{247,-48,48,-2,46},
    {260,-88,88,-6,55},{274,-119,119,-10,66},{315,-142,142,-10,71}};
constexpr auto flat = [](float, float) { return 0.f; };
constexpr V aim{0, -123, 32};
constexpr float span = 278;
constexpr Orbit orbit(int side) {
  return {{31.5f * side, -110, 63.75f}, 14.5f, side * .154f};
}

struct Pose {
  float blink, smile, gaze, phase;
  static Pose at(int frame) {
    if (frame < 0 || frame >= 48)
      throw std::invalid_argument("frame must be in 0..47");
    float t = frame / 47.f;
    return {ease(9, 13, frame) * ease(19, 14, frame),
            ease(16, 36, frame), .08f * sinf(tau * t), t};
  }
  float seam(float x) const {
    float a = abs(x), t = a / (22 + 3 * smile);
    return 169 - (1.08f + 3.25f * smile) * t * t + .78f * bell(a / 4.6f);
  }
  float brow(float a) const {
    return 90 + .018f * sq(a - 36) + .11f * (a - 36) - 1.68f * smile;
  }
  float operator()(float x, float y) const {
    float a = abs(x), k = 22 + 3 * smile, line = seam(x);
    auto g = [&](float u, float v, float w, float h) {
      return bell((a - u) / w) * bell((y - v) / h);
    };
    // Orbital rims, recessed sockets, cheek pads and nasolabial folds.
    float z = 4.8f * g(30, brow(a)+3, 20, 10) - 1.55f * g(31,110,21,11) +
              2.2f*g(32,119,20,7) + 1.85f*g(33,101,20,6) -
              5.35f*g(23,110,7.8f,7.6f) + 5.8f*g(45,110,10,11) +
              (6.8f + 2*smile) * g(39,131 - 4*smile,20,17) -
              2.5f * g(47,156,14,16) - smile * g(24+.43f*(y-157),158,3,13);
    // Cartilage, columella, alae and philtrum.
    z += 9.4f*g(0,125,11,24) + 12*g(0,142,10.5f,9) + 6.4f*g(12,145,6.7f,6.4f) -
         2.3f*g(8,148,3.3f,1.8f) + 3*g(0,149,4,5) - 1.3f*g(0,156,3,5);
    // The lip line and its corners move in the geometry, not just in colour.
    z += 5.8f*g(0,166,26,18) + 3.8f*g(6,line-3,13,3.5f) +
         4.4f*g(0,line+4.4f,16,4.3f) - 1.7f*g(0,line,22,1.25f) -
         (1.8f+1.6f*smile)*g(k,line,3.8f,3) -
         2.2f*g(0,184,17,5.3f) + 3.65f*g(0,198,19,11) + 2*g(12,194,14,12);
    return z * ease(65, 54, a);
  }
};

inline float hairline(float angle) {
  float u = cosf(angle);
  return 52 + 13 * sq(1-u) + 39 * ease(.78f,.21f,u) + 23 * ease(.04f,-.75f,u)
         + 3 * sinf(4 * angle + .36f);
}
inline void groom(Mesh &mesh, const Profile &skull, Pose pose, int fibers) {
  Stream random{19371};
  for (int i = 0; i < fibers; ++i) {
    float a = random.between(-pi,pi), y = random.between(6,hairline(a)+random.between(-2.8f,3.4f));
    float fringe = ease(.3f,.85f,cosf(a)) * ease(24,47,y);
    float twist = random.between(.13f,.43f), lift = random.between(3,10) + fringe * 6;
    float rise = random.between(12,32) * (2*ease(-.18f,.67f,cosf(a))-1);
    float wobble = random.between(-1.4f,1.4f);
    Root path[10];
    for (int j = 0; j < 10; ++j) {
      float t = j / 9.f;
      float az = a - twist*t, h = max(3.f, y - rise*t + wobble*sinf(t*tau));
      V p = skull.point(h,az,pose);
      V n = unit(V{sinf(az), (68-h)/55, cosf(az)});
      path[j] = {p + n*(.35f + lift*sinf(2.74f*t)), n};
    }
    ribbon(mesh, path, random.between(.18f,.39f), {Hair,random.between(.56f,1.45f),0});
  }
  for (int side : {-1,1}) {
    for (int i = 0; i < 320; ++i) {
      float t = random.next(), a = 14 + 34*t + random.between(-1.9f,1.9f);
      float y = pose.brow(a) + random.between(-.9f,1) * (2.8f - 1.8f*t);
      Root path[5];
      for (int j = 0; j < 5; ++j) {
        float u = j * .25f, x = a + u * (2 + t * 4);
        float v = y - u*(3.6f - t * 4.7f) + pose.brow(x) - pose.brow(a);
        auto root = skull.attach(x * side,v,pose);
        path[j] = {root.p + root.n * (.3f + .7f*sinf(pi * u)), root.n};
      }
      ribbon(mesh,path,.18f,{Brow,random.between(.68f,1.3f),0});
    }
    for (int i = 0; i < 72; ++i) {
      float u = random.between(-.82f,.93f) * side;
      auto rim = orbit(side).surface(u,true,pose.blink,0);
      Root path[5];
      for (int j = 0; j < 5; ++j) {
        float t = j * .25f;
        V d = {1.7f*side, 3.5f*t - 1.1f - pose.blink*2.9f, 3.8f};
        path[j] = {rim.p + d*t, rim.n};
      }
      ribbon(mesh,path,.116f,{Lash,1,0});
    }
  }
}
inline void model(Mesh &mesh, Pose pose, int fibers = 5500) {
  if (fibers < 0 || fibers > 30000)
    throw std::invalid_argument("invalid fiber count");
  Profile skull(head);
  skull.append(mesh,336,260,pose);
  Profile(neck).append(mesh,112,56,flat,{Neck,0,0});
  Profile(shirt).append(mesh,128,60,flat,{Collar,0,0});
  for (int side : {-1,1}) {
    float a = side * 70;
    const Section ear[] = {{100,a-1,a+1,5,2},{105,a-8,a+8,5,9},
                           {119,a-12,a+12,5,13},{140,a-9,a+9,7,11},
                           {153,a-7,a+7,10,6},{156,a-1,a+1,10,2}};
    Profile(ear).append(mesh,80,56,[](float x,float y) {
      return bell((y-122)/15) * (3*bell((abs(x)-78)/3)-5*bell((abs(x)-72)/3));
    },{Ear,0,0});
    orbit(side).append(mesh,pose.blink,{Eye,float(side),0},{Lid,float(side),0});
  }
  groom(mesh,skull,pose,fibers);
}
} // namespace sol
