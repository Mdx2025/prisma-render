// A geometry/visibility test, not an estimator of real facial landmarks.
// Truth lives in the continuous head chart. Observations come from the
// first visible surface at pixel centres, not from projecting mesh vertices.
#include "../../examples/portrait/lighting.hpp"
#include <filesystem>
#include <iostream>

namespace {
using namespace sol;
constexpr int width = 288;

void require(bool ok, const char *why) {
  if (!ok)
    throw std::runtime_error(why);
}

float clearance(const Mesh &mesh) {
  int triangles = 0;
  float gap = 1.e6f;
  for (auto f : mesh.faces) {
    auto v = mesh.points[f.a];
    if (v.attr.x != float(Lid))
      continue;
    auto o = orbit(int(v.attr.y));
    V a = v.p - o.center, b = mesh.points[f.b].p - o.center, c = mesh.points[f.c].p - o.center;
    // The whole triangle is on the outside of a supporting plane of the
    // analytical sphere, which encloses the entire tessellated eye.
    V n = unit(a+b+c);
    gap = min(gap,min({dot(n,a),dot(n,b),dot(n,c)}) - o.radius);
    ++triangles;
  }
  require(triangles > 0 && gap > 0, "eyelid collision");
  return gap;
}

void observe(const Mesh &m, Pose pose, int frame, int yaw, float gap, std::string folder) {
  Profile skull(head);
  float a = rad(float(yaw));
  auto project = [&](V p) {
    V d = p - aim;
    return V(d.x*cosf(a)-d.z*sinf(a),-d.y,0) * (width/span) + V(.5f*width,.5f*width,0);
  };
  V look = turn({0,0,orbit(1).radius},pose.gaze);
  float scale = length(project(orbit(1).center+look)-project(orbit(-1).center+look));
  float w = 22 + 3*pose.smile;
  // Philtrum, bridge, tip, alae, lip centre and corners, chin.
  V chart[] = {{0,156,0}, {0,123,0}, {0,142,0}, {-12,145,0}, {12,145,0},
               {0,pose.seam(0)+4,0}, {-w,pose.seam(-w),0}, {w,pose.seam(w),0}, {0,199,0}};
  struct Match {
    float distance = 1.e9f;
    V observed;
  };
  std::array<Match,std::size(chart)> best;
  int hair = 0, eyes[2]{}, pupils[2]{};
  std::vector<int> fibers, visibleEye;
  for (int y = 0; y < width; ++y)
    for (int x = 0; x < width; ++x) {
      V pixel(x+.5f,y+.5f,0);
      auto h = m.trace(camera(pixel.x/width-.5f,pixel.y/width-.5f,a));
      if (!m.contains(h))
        continue;
      auto v = m.sample(h);
      int part = int(v.attr.x+.5f);
      if (part == Hair) {
        ++hair;
        fibers.push_back(y * width + x);
      }
      if (part == Eye) {
        visibleEye.push_back(y * width + x);
        int index = v.attr.y > 0;
        ++eyes[index];
        pupils[index] += dot(v.n,unit(look)) > .99f;
      }
      if (part != Skin || v.local.z <= 0)
        continue;
      for (size_t i = 0; i < best.size(); ++i) {
        float dist = sq(v.local.x-chart[i].x) + sq(v.local.y-chart[i].y);
        if (dist < best[i].distance)
          best[i] = {dist,pixel};
      }
    }
  std::vector<float> errors;
  int missed = 0;
  for (size_t i = 0; i < best.size(); ++i) {
    V target = project(skull.attach(chart[i].x,chart[i].y,pose).p);
    // Count missing points as one full IPD instead of dropping them.
    bool missing = best[i].distance > 9;
    missed += missing;
    errors.push_back(missing ? 1.f : length(best[i].observed-target)/scale);
  }
  std::sort(errors.begin(),errors.end());
  float median = errors[errors.size()/2];
  double lightDiff = 0, hairDiff = 0, eyeDiff = 0;
  Frame prior;
  for (int key : {0,1}) {
    int samples = folder.empty() ? 1 : 8;
    Frame f = integrate(width,samples,defaultWorkers(),Shot{m,pose,width,a,bool(key)});
    if (!folder.empty()) {
      auto name = folder+"/"+std::to_string(yaw)+"-"+std::to_string(key)+"-"+std::to_string(frame)+".ppm";
      save(f.linear,width,width,name);
    }
    if (key == 0)
      prior = std::move(f);
    else {
      for (size_t k = 0; k < f.linear.size(); ++k)
        lightDiff += length(f.linear[k]-prior.linear[k]);
      lightDiff /= f.linear.size();
      for (int k : fibers)
        hairDiff += length(f.linear[k] - prior.linear[k]);
      hairDiff /= max(size_t(1), fibers.size());
      for (int k : visibleEye)
        eyeDiff += length(f.linear[k] - prior.linear[k]);
      eyeDiff /= max(size_t(1), visibleEye.size());
    }
  }
  std::cout << "{\"frame\":" << frame << ",\"yaw\":" << yaw << ",\"gap_min_mm\":" << gap
            << ",\"blink\":" << pose.blink << ",\"smile\":" << pose.smile
            << ",\"visible_eye_px\":[" << eyes[0] << "," << eyes[1] << "]"
            << ",\"pupil_px\":[" << pupils[0] << "," << pupils[1] << "]"
            << ",\"hair_px\":" << hair << ",\"lights_mean_delta\":" << lightDiff
            << ",\"eye_delta\":" << eyeDiff << ",\"fiber_delta\":" << hairDiff
            << ",\"misses\":" << missed << ",\"ipd_px\":" << scale
            << ",\"median_fraction\":" << median << ",\"max_fraction\":" << errors.back()
            << "}\n" << std::flush;
  require(median <= .03f && hair > 500 && lightDiff > .015, "landmarks, hair or light response");
  if (pose.blink == 0)
    require(eyeDiff > .01 && hairDiff > .002 && pupils[0] > 0 && pupils[1] > 0, "pupil not visible in open pose");
  if (pose.blink == 1)
    require(eyes[0] == 0 && eyes[1] == 0, "incomplete blink");
}
} // namespace

int main(int argc, char **argv) try {
  std::string folder = argc == 2 ? argv[1] : "";
  require(argc <= 2, "expected zero arguments or one fresh output directory");
  if (!folder.empty())
    require(std::filesystem::create_directory(folder), "output already exists");
  for (int i = 0; i < 48; ++i) {
    auto p = sol::Pose::at(i);
    prisma::Mesh m;
    sol::model(m,p);
    float gap = clearance(m);
    m.build();
    for (int yaw : {-30,30})
      observe(m,p,i,yaw,gap,folder);
  }
  std::cerr << "PASS: 48 poses, two yaws, two moving keys, triangle clearance, blink and expression\n";
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
