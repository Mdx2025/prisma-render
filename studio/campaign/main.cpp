#include "film.hpp"
#include <prisma/geometry.hpp>
#include <bit>
#include <iostream>
#include <iomanip>

namespace campaign {
struct Job {
  int frames, fps, width, height, samples, refine, workers;
  float release, shutter;
  bool inspect;
  std::vector<bool> render;
  Stage stage;
  Look look;
  std::vector<Shot> shots;
  Mesh product;
  std::vector<Ring> rings;
  explicit Job(std::istream &in) {
    in.exceptions(std::ios::failbit | std::ios::badbit);
    auto vec = [&](V &v) { in >> v.x >> v.y >> v.z; };
    int selected;
    float factor;
    in >> frames >> fps >> release >> width >> height >> samples >> refine >> workers >> factor >>
        inspect >> selected;
    check(frames >= 1 && frames <= 21600 && fps >= 1 && fps <= 180 && width >= 16 &&
              width <= 8192 && height >= 16 && height <= 8192 && samples >= 1 && samples <= 16 &&
              refine >= 1 && refine <= 4 && workers >= 0 && workers <= 128 && selected >= 0 &&
              selected <= frames,
          "invalid film dimensions");
    if (!workers)
      workers = defaultWorkers();
    render.resize(frames);
    for (int i = 0; i < selected; i++) {
      int k;
      in >> k;
      render.at(k) = true;
    }
    auto &s = stage;
    in >> s.height >> s.radius >> s.mass >> s.releaseHeight >> s.drift >> s.twist;
    vec(s.axis);
    vec(s.velocity);
    vec(s.omega);
    s.mass *= factor;
    std::string fabric, coupling, support, motion;
    auto &p = s.settings;
    in >> fabric >> coupling >> s.quality >> support >> s.spread >> s.slingAngle >> p.gravity >>
        p.clothMass >> p.friction >> p.contactDamping >> p.clearance >> p.slack >> p.stiffness >>
        p.damping >> p.railMass >> p.thickness >> p.passes;
    p.elastic = support == "elastic";
    p.mode = coupling == "free"      ? Coupling::Free
             : coupling == "two_way" ? Coupling::Vertical
                                     : Coupling::Kinematic;
    s.weave = textile::fabric(fabric);
    in >> s.breeze.amplitude >> s.breeze.frequency >> s.breeze.decay;
    vec(s.breeze.center);
    in >> s.breeze.radius >> motion >> s.fill >> s.viscosity >> s.innerRadius >> s.innerHeight >>
        s.across;
    s.liquid = motion == "off" || s.fill == 0 ? Stage::Dry
               : motion == "physical"         ? Stage::Physical
                                              : Stage::Cinematic;
    auto &g = look.glass;
    in >> look.material;
    vec(look.tint);
    vec(look.cloth);
    in >> look.cap >> g.ior >> g.grooves >> g.depth >> g.wall >> g.variation >> g.roughness >>
        g.wear;
    vec(g.absorption);
    auto &l = look.label;
    int w, h;
    in >> l.width >> l.height >> l.center >> l.angle >> l.thickness >> l.emboss >> l.varnish >>
        l.foil;
    vec(l.paper);
    in >> l.direct >> l.planar >> w >> h;
    vec(look.sky);
    auto &r = look.rig;
    in >> look.movement >> r.start >> r.end >> r.temperature >> r.intensity >> r.softness >>
        r.fill >> look.edge >> look.edgeHeight >> shutter >> look.protectLabel;
    r.movement = look.movement;
    int cuts;
    in >> cuts;
    check(cuts > 0 && cuts <= frames, "invalid shots");
    shots.resize(cuts);
    int end = 0;
    for (auto &shot : shots) {
      auto &c = shot.camera;
      in >> shot.name >> shot.begin >> shot.end >> c.azimuth >> c.elevation >> c.distance >>
          c.span >> c.targetX >> c.targetY >> c.eyeY >> c.aperture >> c.travel >> c.ramp;
      check(shot.begin == end && shot.end > shot.begin, "invalid shot range");
      end = shot.end;
      c.type = shot.name;
    }
    check(end == frames, "incomplete edit");
    int profiles, points, faces;
    in >> profiles >> points >> faces;
    check(profiles >= 0 && profiles <= 512 && points >= 0 && faces >= 0, "invalid geometry counts");
    if (profiles) {
      std::vector<geometry::Section> shape;
      rings.resize(profiles);
      for (auto &ring : rings) {
        in >> ring.height >> ring.radius;
        shape.push_back({ring.radius, ring.height});
      }
      product = geometry::lathe(shape, 160, false, true);
    } else {
      for (int i = 0; i < points; i++) {
        V v;
        vec(v);
        product.put(v);
      }
      for (int i = 0; i < faces; i++) {
        int a, b, c;
        in >> a >> b >> c;
        check(min({a, b, c}) >= 0 && max({a, b, c}) < points, "invalid face");
        product.face(a, b, c, Solid);
      }
    }
    product.build();
    check(in.get() == '\n' && w >= 0 && h >= 0 && w <= 4096 && h <= 4096, "invalid label header");
    if (w && h) {
      std::vector<uint8_t> rgba(size_t(w) * h * 4);
      in.read(reinterpret_cast<char *>(rgba.data()), rgba.size());
      l.artwork.set(w, h, rgba);
    }
  }
};

template <class T> void send(const std::vector<T> &buffer) {
  std::cout.write(reinterpret_cast<const char *>(buffer.data()), sizeof(T) * buffer.size());
}
void geometryPacket(const Job &job, const StageState &state) {
  auto &cloth = state.rig.cloth;
  auto &m = job.product;
  std::cout << "mesh " << cloth.columns << " " << cloth.rows << " " << m.points.size() << " "
            << m.faces.size() << "\n";
  std::vector<float> points;
  std::vector<uint32_t> faces;
  for (auto v : m.points)
    points.insert(points.end(), {v.p.x, v.p.y, v.p.z});
  for (auto f : m.faces)
    for (int k : {f.a, f.b, f.c})
      faces.push_back(k);
  send(points);
  send(faces);
}
void statePacket(const Job &job, const StageState &state, int frame, const Shot &shot, V delayed,
                 std::vector<uint16_t> &previous) {
  auto &rig = state.rig;
  auto &body = rig.body;
  auto &p = body.pose;
  float aspect = float(job.height) / job.width;
  auto camera = lensAt(shot, frame, state, job.look, delayed, aspect);
  Box bounds;
  float nearDepth = 1.e15f;
  auto origin = camera.project(shot.camera.macro() ? V() : p.origin);
  for (auto &v : job.product.points) {
    V q = camera.project(shot.camera.macro() ? v.p : p.world(v.p));
    nearDepth = min(nearDepth, q.z);
    if (q.z > eps)
      bounds.add({q.x + .5f, q.y / aspect + .5f, q.z});
  }
  auto vec = [](V v) { std::cout << ' ' << v.x << ' ' << v.y << ' ' << v.z; };
  std::cout << "state " << frame << ' ' << state.startY - p.origin.y << ' ' << body.velocity.y
            << ' ' << state.support << ' ' << rig.stats.contacts << ' ' << rig.stats.penetration
            << ' ' << rig.stats.meanStrain << ' ' << rig.stats.peakStrain << ' ' << rig.extension
            << ' ' << rig.stats.reaction.y * .001f << ' ' << bounds.lo.x << ' ' << bounds.lo.y
            << ' ' << bounds.hi.x << ' ' << bounds.hi.y << ' '
            << (state.particles ? state.particles->liquid.p.size() : 0);
  vec(p.origin);
  vec(p.basis.x);
  vec(p.basis.y);
  vec(p.basis.z);
  vec(camera.eye);
  vec(camera.right);
  vec(camera.down);
  vec(camera.forward);
  std::cout << ' ' << nearDepth << ' ' << (origin.x + .5f) * job.width << ' '
            << (origin.y / aspect + .5f) * job.height;
  bool bake =
      job.inspect && (frame == 0 || frame + 1 == job.frames ||
                      (frame >= job.release * job.fps && frame % ((job.frames + 479) / 480) == 0));
  float scale = state.config.height / 4096;
  if (bake)
    for (V v : rig.cloth.p)
      scale = max(scale, max({abs(v.x), abs(v.y), abs(v.z)}) / 32760);
  std::cout << ' ' << camera.width << ' ' << camera.distance << ' ' << camera.shift << ' '
            << (bake ? scale : 0) << "\n";
  if (bake) {
    std::vector<uint16_t> grid;
    previous.resize(rig.cloth.p.size() * 4);
    auto append = [&](float value) {
      uint16_t next = uint16_t(std::lround(value));
      auto &old = previous[grid.size()];
      grid.push_back(uint16_t(next - old));
      old = next;
    };
    for (size_t i = 0; i < rig.cloth.p.size(); i++) {
      V v = rig.cloth.p[i] / scale;
      append(v.x);
      append(v.y);
      append(v.z);
      float strain = sat(rig.strain[i]) * 32767;
      append(rig.touching[i] ? -1 - strain : strain);
    }
    send(grid);
    if (state.particles) {
      std::vector<int16_t> particles;
      for (auto p : state.particles->liquid.p)
        for (float k : {p.x, p.y, p.z})
          particles.push_back(int16_t(std::lround(k / scale)));
      send(particles);
    }
  }
}

template <class Project> void run(const Job &job, const Project &project) {
  StageState state(job.stage);
  if (job.inspect)
    geometryPacket(job, state);
  int w = job.width, h = job.height;
  V delayed = state.rig.body.pose.origin;
  std::vector<uint16_t> previous;
  for (auto &shot : job.shots)
    for (int f = shot.begin; f < shot.end; f++) {
      bool draw = job.render[f];
      int count = draw ? job.samples : 0;
      std::vector<V> sum(draw ? w * h : 0);
      std::vector<float> focus(draw ? w * h : 0);
      auto advance = [&](float frame) {
        float t = max(0.f, frame / job.fps - job.release);
        state.advance(t, project);
        return t - state.tick * state.config.settings.dt;
      };
      auto center = [&] {
        advance(f);
        delayed = mix(delayed, state.rig.body.pose.origin, 1 - expf(-10.f / job.fps));
        statePacket(job, state, f, shot, delayed, previous);
      };
      // Evaluate in increasing time. Include the exact frame centre even
      // when only the inspector (or a sparse frame list) was requested.
      for (int i = 0; i <= count; i++) {
        if (i == count / 2)
          center();
        if (i == count)
          break;
        float offset = ((i + .5f) / count - .5f) * job.shutter;
        float frame = std::clamp(f + offset, float(shot.begin), float(shot.end - 1));
        float dt = advance(frame);
        Mesh fluid;
        if (state.particles) {
          fluid = state.particles->surface();
          fluid.build();
        }
        Exposure exposure(state, job.look, job.product, shot, state.particles ? &fluid : nullptr,
                          frame, delayed, w, h, job.refine, dt);
        int stride = count == 1 ? 1 : count % 2 ? 2 : count - 1;
        float dx = (i + .5f) / count, dy = ((i * stride + count / 2) % count + .5f) / count;
        auto pixels = integrate(
            w, 1, job.workers,
            [&](int x, int y, Samples) {
              float blur = 0;
              V c = exposure.shade((x + dx - .5f * w) / w, (y + dy - .5f * h) / w, blur);
              focus[y * w + x] += blur / count;
              return c;
            },
            0, 0, h);
        for (int k = 0; k < w * h; k++)
          sum[k] += pixels.linear[k] / count;
      }
      if (draw) {
        focusFilm(sum, focus, w, h);
        std::vector<uint8_t> rgb;
        rgb.reserve(3 * w * h);
        for (auto c : sum)
          for (float value : {c.x, c.y, c.z})
            rgb.push_back(uint8_t(sat(value) * 255 + .5f));
        std::cout << "image " << f << "\n";
        send(rgb);
      }
      std::cout.flush();
      if (!std::cout)
        throw std::runtime_error("film output interrupted");
    }
  std::cout << "end\n";
}
} // namespace campaign

int main() {
  try {
    static_assert(std::endian::native == std::endian::little && sizeof(float) == 4);
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::cout << std::setprecision(9);
    campaign::Job job(std::cin);
    if (job.rings.empty()) {
      float band = job.stage.settings.clearance + .001f * job.stage.radius;
      campaign::run(job, prisma::dynamics::MeshContact(job.product, 80, band));
    } else
      campaign::run(job, prisma::dynamics::RevolvedContact(job.rings));
    return 0;
  } catch (const std::exception &e) {
    std::cerr << "campaign: " << e.what() << "\n";
    return 1;
  }
}
