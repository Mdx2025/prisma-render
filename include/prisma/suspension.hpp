#pragma once
#include "contact.hpp"
#include "dynamics.hpp"

// Coupled, fixed-step cloth and one rigid load. Y up, mm, seconds, kg.
// Constraint forces are effective PBD reactions, not instrument readings.
namespace prisma::dynamics {
enum class Coupling { Kinematic, Vertical, Free };

struct SuspensionSettings {
  float dt = 1.f / 180, gravity = 9810, clothMass = .13f, clearance = 1, friction = .18f;
  float railMass = .11f, stiffness = 4.65f, damping = 2.71f, slack = 0;
  float contactDamping = 8.2f, airLoss = .013f, thickness = 0;
  int passes = 10;
  bool elastic = true;
  Coupling mode = Coupling::Free;
};

struct ContactStats {
  int contacts = 0;
  float penetration = 0, peakStrain = 0, meanStrain = 0;
  V reaction;
};

struct Suspension {
  Cloth cloth;
  RigidBody body;
  SuspensionSettings settings;
  std::vector<V> anchor;
  std::vector<float> strain;
  std::vector<bool> touching;
  float extension = 0, railSpeed = 0, preload = 0;
  ContactStats stats;
  V acceleration;
  Pose previous;

  Suspension(Cloth sheet, RigidBody load, SuspensionSettings config)
      : cloth(std::move(sheet)), body(load), settings(config), anchor(cloth.p),
        strain(cloth.p.size()), previous(body.pose) {
    body.validate();
    auto &s = settings;
    check(!cloth.loop && s.passes > 0 && s.passes <= 64 && s.dt > 0 && s.dt <= .05f &&
              s.gravity >= 0 && s.gravity <= 100000 && s.clothMass > 0 && s.clearance >= 0 &&
              s.friction >= 0 && s.friction <= 2 && s.railMass > 0 && s.stiffness >= 0 &&
              s.damping >= 0 && s.contactDamping >= 0 && s.airLoss >= 0 && s.airLoss < 1 &&
              s.thickness >= 0 && s.slack >= 0,
          "invalid open sheet or suspension parameters");
  }

  // Caller owns time, obstacle shape, motion of pins and the local wind field.
  // A held load pre-tensions the sheet without acquiring launch velocity.
  template <class Project, class Wind, class Pin>
  void step(bool released, const Project &project, const Wind &wind, const Pin &pin) {
    auto &p = cloth.p;
    auto &prev = cloth.prev;
    const auto &s = settings;
    const bool free = s.mode == Coupling::Free, live = released && s.mode != Coupling::Kinematic;
    const float dt = s.dt, nodeMass = s.clothMass / p.size();
    const V gravity(0, -s.gravity, 0);
    V v0 = body.velocity, com0 = body.com();
    stats = {};
    if (live) {
      if (!free)
        body.velocity = {0, body.velocity.y, 0};
      body.move((body.velocity + gravity * dt) * (dt / (1 + .16f * dt)),
                free ? body.omega * dt : V());
    }
    int cols = cloth.columns, n = int(p.size());
    for (int i = 0; i < n; i++) {
      V r = p[i], v = (r - prev[i]) * (1 - s.airLoss);
      prev[i] = r;
      if (cloth.fixed[i]) {
        p[i] = pin(i, anchor[i]) - V(0, s.slack + extension, 0);
        continue;
      }
      V x = p[i + (i % cols < cols - 1)] - prev[i - (i % cols > 0)];
      V y = p[min(n - 1, i + cols)] - prev[max(0, i - cols)];
      p[i] += v + (gravity + wind(i, r, unit(cross(x, y)), v / dt)) * (dt * dt);
    }

    double pull = 0;
    V angle;
    for (int pass = 0; pass < s.passes; pass++) {
      for (size_t k = 0; k < cloth.links.size(); k++) {
        auto [a, b, l, w] = cloth.links[pass % 2 ? cloth.links.size() - 1 - k : k];
        if (cloth.fixed[a] && cloth.fixed[b])
          continue;
        V d = p[a] - p[b];
        d *= w * (1 - l / max(.00001f, length(d))) * (cloth.fixed[a] || cloth.fixed[b] ? 1 : .5f);
        if (!cloth.fixed[a])
          p[a] = p[a] - d;
        else
          pull += d.y;
        if (!cloth.fixed[b])
          p[b] += d;
        else
          pull -= d.y;
      }
      if (s.thickness > 0 && (pass == s.passes / 2 || pass == s.passes - 1))
        cloth.separate(s.thickness);
      V impulse, torque;
      V com = body.com();
      for (int i = 0; i < n; i++) {
        if (cloth.fixed[i])
          continue;
        V local = body.pose.local(p[i]), delta = project(local, s.clearance);
        if (dot(delta, delta) < 1e-16f)
          continue;
        V correction = body.pose.basis(delta);
        if (s.friction > 0) {
          V relative = previous.world(local) - prev[i];
          V normal = unit(correction);
          V slide = relative - normal * dot(relative, normal);
          correction =
              correction - slide * min(1.f, s.friction * length(delta) / max(eps, length(slide)));
        }
        // Apply equal and opposite impulses at the contact point. The guide
        // absorbs the off-axis components when a free rigid motion isn't wanted.
        V lever = p[i] - com;
        if (free && live) {
          V normal = unit(correction), arm = cross(lever, normal);
          correction *= 1 / (1 + nodeMass * (1 / body.mass + dot(arm, body.inverseInertia(arm))));
          torque += cross(lever, -correction);
        }
        p[i] += correction;
        impulse += -correction;
      }
      if (!free)
        impulse = {0, impulse.y, 0};
      if (live) {
        V twist = body.inverseInertia(torque * nodeMass);
        body.move(impulse * (nodeMass / body.mass), twist);
        angle += twist;
      }
      stats.reaction += impulse * (nodeMass / (dt * dt));
    }
    float loss = 0;
    if (live) {
      body.velocity = (body.com() - com0) / dt;
      body.omega = free ? (body.omega + angle / dt) / (1 + dt * .6f) : V();
      float lift = stats.reaction.y / body.mass;
      // A passive guide may dissipate the relative vertical motion; no adhesion.
      if (lift > 0) {
        loss = max(-lift, s.contactDamping * (-body.velocity.y - railSpeed) *
                              ease(.03f, .88f, lift / max(.01f, s.gravity)));
        body.velocity.y += loss * dt;
        stats.reaction.y += loss * body.mass;
      }
    }
    float load = float(pull) * nodeMass / (dt * dt) + loss * body.mass;
    if (!released)
      preload += .06f * (load - preload);
    else if (s.elastic) {
      railSpeed = (railSpeed + dt * (load - preload - s.stiffness * extension) / s.railMass) /
                  (1 + dt * s.damping / s.railMass);
      extension += railSpeed * dt;
    }
    acceleration = (body.velocity - v0) / dt;
    previous = body.pose;
    check(
        std::isfinite(dot(body.velocity, body.velocity) + dot(body.omega, body.omega) + extension),
        "unstable suspension; reduce step or increase load mass");
  }

  template <class Project> void measure(const Project &project, float tolerance) {
    stats.contacts = 0;
    stats.penetration = stats.peakStrain = stats.meanStrain = 0;
    std::fill(strain.begin(), strain.end(), 0);
    touching.clear();
    for (auto v : cloth.p) {
      check(std::isfinite(v.x + v.y + v.z), "non-finite cloth position");
      V q = body.pose.local(v);
      stats.penetration = max(stats.penetration, length(project(q, 0)));
      touching.push_back(length(project(q, settings.clearance + tolerance)) > 0);
      if (touching.back())
        ++stats.contacts;
    }
    int count = 0;
    for (auto [a, b, l, w] : cloth.links)
      if (abs(a - b) == cloth.columns && l > eps) {
        float ext = max(0.f, length(cloth.p[a] - cloth.p[b]) / l - 1);
        strain[a] += .5f * ext;
        strain[b] += .5f * ext;
        stats.peakStrain = max(stats.peakStrain, ext);
        stats.meanStrain += ext;
        ++count;
      }
    stats.meanStrain /= max(1, count);
  }

  // Catmull-Rom interpolation affects display only. Vertex.local carries
  // material UV and the longitudinal strain of the physical links.
  Mesh surface(int refine = 1, float timeOffset = 0) const {
    check(refine >= 1 && refine <= 6 && abs(timeOffset) <= settings.dt, "invalid cloth sample");
    int cols = cloth.columns, rows = cloth.rows;
    int w = (cols - 1) * refine + 1, h = (rows - 1) * refine + 1;
    auto cubic = [](V a, V b, V c, V d, float t) {
      return b + ((c - a) + ((a * 2 - b * 5 + c * 4 - d) + (b * 3 - c * 3 + d - a) * t) * t) *
                     (.5f * t);
    };
    Mesh m;
    m.points.reserve(size_t(w) * h);
    for (int j = 0; j < h; j++)
      for (int i = 0; i < w; i++) {
        V a[4];
        float u = float(i % refine) / refine, v = float(j % refine) / refine;
        for (int k = -1; k <= 2; k++) {
          auto pt = [&](int o) {
            int n = std::clamp(j / refine + k, 0, rows - 1) * cols +
                    std::clamp(i / refine + o, 0, cols - 1);
            return cloth.p[n] + (cloth.p[n] - cloth.prev[n]) * (timeOffset / settings.dt);
          };
          a[k + 1] = cubic(pt(-1), pt(0), pt(1), pt(2), u);
        }
        int x = min(i / refine, cols - 2), y = min(j / refine, rows - 2), idx = y * cols + x;
        float tx = float(i) / refine - x, ty = float(j) / refine - y;
        float warp = mix(mix(strain[idx], strain[idx + 1], tx),
                         mix(strain[idx + cols], strain[idx + cols + 1], tx), ty);
        int k = m.put({cubic(a[0], a[1], a[2], a[3], v),
                       {},
                       V(float(i) / (w - 1), float(j) / (h - 1), warp)});
        if (i && j)
          m.quad(k - w - 1, k - w, k, k - 1, Gel);
      }
    for (int j = 0; j < h; j++)
      for (int i = 0; i < w; i++) {
        int k = j * w + i;
        V du = m.points[k + (i < w - 1)].p - m.points[k - (i > 0)].p;
        V dv = m.points[k + w * (j < h - 1)].p - m.points[k - w * (j > 0)].p;
        m.points[k].n = unit(cross(du, dv));
      }
    return m;
  }
};
} // namespace prisma::dynamics
