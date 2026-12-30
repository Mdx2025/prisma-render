// Persistent geometry and rendering worker. The public entry point is ./prisma.
#define PRISMA_STUDIO_PAGED
#include "scratch.hpp"
#include "film.hpp"
#include "temporal.hpp"
#include "photo_gpu.hpp"
#include "../examples/compute/stream.hpp"
#include "bake.hpp"
#include <bit>
#include <iomanip>
#include <iostream>
#include <chrono>
using namespace workbench;
using Clock = std::chrono::steady_clock;
static_assert(sizeof(float) == 4 && std::endian::native == std::endian::little);

// One request at a time. These are wall intervals, not thread CPU times.
// The sampling stage includes traversal, shading and adaptive decisions.
struct Profile {
  double sampling = 0, ingest = 0, resolve = 0, temporal = 0, display = 0;
};
static Profile profile;

static double millis(Clock::time_point start) {
  return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

static void send(const std::vector<char> &bytes) {
  std::cout << "data " << bytes.size() << '\n';
  std::cout.write(bytes.data(), bytes.size());
}
static void geometryBytes(const Mesh &m) {
  std::vector<char> data;
  auto put = [&](auto word) {
    auto bytes = std::bit_cast<std::array<char, 4>>(word);
    data.insert(data.end(), bytes.begin(), bytes.end());
  };
  auto vec = [&](V v) {
    put(v.x);
    put(v.y);
    put(v.z);
  };
  data.reserve(32 + m.points.size() * 24 + m.faces.size() * 12);
  put(uint32_t(m.points.size()));
  put(uint32_t(m.faces.size()));
  Box b;
  for (auto &v : m.points)
    b.add(v.p * .001f);
  vec(b.lo);
  vec(b.hi);
  for (auto &v : m.points)
    vec(v.p * .001f);
  for (auto &v : m.points)
    vec(v.n);
  for (auto f : m.faces) {
    put(uint32_t(f.a));
    put(uint32_t(f.b));
    put(uint32_t(f.c));
  }
  send(data);
}
static Vapor vaporSettings(Reader &r) {
  Vapor config{r.vec() * .01f, r.number() * .01f, r.number(), r.number()};
  if (config.height <= 0 || config.density < 0 || config.density > 10)
    throw std::invalid_argument("invalid vapor parameters");
  return config;
}

// The denoiser guide is a pinhole, so its edges ignore the aperture.
static Lens pinhole(const PhotoSet &set, V eye, V target, float fov) {
  return {eye, target, set.focal ? 2 * atanf(18 / set.focal) * 180 / pi : fov};
}

static void sendLinear(const Frame &frame) {
  static_assert(sizeof(V) == 12);
  const auto bytes = frame.linear.size() * sizeof(V);
  std::cout << "data " << bytes << '\n';
  std::cout.write(reinterpret_cast<const char *>(frame.linear.data()), bytes);
}

static void pixels(const Scene &scene, Reader &r, bool linear, bool photographic, int height,
                   std::optional<Film> *shutter = nullptr, int index = 0, int count = 1, uint64_t *spent = nullptr,
                   TakeHistory *history = nullptr) {
  int w = r.count(photographic ? 8192 : 4096), spp = r.count(256), workers = r.count(128), depth = r.count(2);
  const int rows = height ? height : w;
  if (!photographic && rows > 4096)
    throw std::invalid_argument("invalid Fast image height");
  V eye = r.vec(), target = r.vec(), bg = r.vec();
  float fov = r.number(), light = r.number();
  auto vapor = vaporSettings(r);
  std::unique_ptr<PhotoSet> set;
  if (photographic)
    set = std::make_unique<PhotoSet>(scene, r);
  else
    r.end();
  Lens lens =
      set ? set->camera(eye * .01f, target * .01f, fov) : Lens(eye * .01f, target * .01f, fov);
  lens = lens.framed(w, rows);
  workers = workers ? workers : defaultWorkers();
  Frame frame;
  if (set) {
    const Lens guide = pinhole(*set, eye * .01f, target * .01f, fov).framed(w, rows);
    std::optional<Film> single;
    auto &film = shutter ? *shutter : single;
    if (!film)
      film.emplace();
    std::vector<float> uncertainty;
    auto result = film->add(index, count, w, rows, spp, workers, linear, *set, lens, guide, vapor,
                            history ? &uncertainty : nullptr);
    if (!result) {
      std::cout << "ok slice\n";
      return;
    }
    frame = std::move(*result);
    profile = {film->samplingMs, 0, film->resolveMs};
    if (spent)
      *spent = frame.samples;
    film.reset();
    if (history && !linear) {
      auto start = Clock::now();
      history->accumulate(frame, w, workers, *set, guide, std::move(uncertainty));
      profile.temporal = millis(start);
    }
  } else {
    Lighting studio(scene, bg, light);
    frame = integrate(w, spp, workers, [&](int x, int y, const Samples &s) {
      return studio.shade(lens.ray((x + s.at(0)) / w, (y + s.at(1)) / rows, s), s, depth, vapor);
    }, 0, 0, rows);
  }
  if (linear)
    return sendLinear(frame);
  if (set) {
    auto start = Clock::now();
    auto pixels = set->look.develop(std::move(frame.linear), w, workers);
    profile.display = millis(start);
    return send(pixels);
  }
  std::vector<char> data;
  data.reserve(w * rows * 3);
  for (auto v : frame.linear)
    for (int k = 0; k < 3; k++)
      data.push_back(char(printChannel(v[k])));
  send(data);
}

static void gpu(const Scene &scene, Reader &r) {
  V eye = r.vec() * .01f, target = r.vec() * .01f, bg = r.vec();
  float fov = r.number(), angle = r.number();
  auto vapor = vaporSettings(r);
  r.end();
  Lighting set(scene, bg, angle);
  if (!scene.skins.empty())
    throw std::invalid_argument("Fast GPU does not support imported materials");
  const Mesh &mesh = scene.world.merged();
  compute::Stream stream(mesh, set.boxes, 1);
  stream.put(eye, tanf(rad(fov) * .5f) * length(target - eye));
  stream.put(bg, 0);
  // Studio has one pose. Use the three frame vectors for the forward
  // direction and world bounds, then a table indexed by instance ID.
  stream.put(target - eye, 0);
  stream.put(mesh.bounds().lo, 0);
  stream.put(mesh.bounds().hi, 0);
  stream.put(vapor.base, vapor.height);
  stream.put({vapor.density, vapor.seconds, 0}, 0);
  for (auto &o : scene.objects) {
    auto m = scene.palette[o.ink];
    stream.put(m.color, m.metal);
    stream.put({m.rough, m.ior, m.grain}, m.coat);
    stream.put(o.pos, m.anisotropy);
    stream.put(o.axes.x, 0);
    stream.put(o.axes.y, 0);
    stream.put(o.axes.z, 0);
  }
  auto n = stream.words.size() * 4;
  std::cout << "data " << n << '\n';
  std::cout.write(reinterpret_cast<const char *>(stream.words.data()), n);
}

// Denoise and develop float32 sample sums returned by Dawn like a CPU frame.
static void photoDevelop(const Scene &scene, Reader &r, bool guides, bool adaptive, TakeHistory *history,
                         int height, int slices, bool resolved = false) {
  int w = r.count(8192), spp = r.count(256), linear = resolved ? 0 : r.count(1);
  const int rows = height ? height : w;
  if (w < 1 || spp < 1 || slices < 1 || spp % slices)
    throw std::invalid_argument("invalid Photoreal develop parameters");
  // Take the fixed-length body first: a live session must stay in step.
  Film film;
  auto start = Clock::now();
  Frame frame;
  std::vector<float> uncertainty;
  if (resolved) {
    // GPU-resident mode returns linear, spatially filtered RGB and variance
    // of the unfiltered mean. Never apply the spatial filter a second time.
    const size_t count = size_t(w) * rows;
    if (count > 2560 * 1080)
      throw std::invalid_argument("oversized GPU film");
    frame.linear.resize(count);
    if (history)
      uncertainty.resize(count);
    std::array<std::array<float, 4>, 1024> block;
    bool valid = true;
    for (size_t i = 0; i < count;) {
      size_t n = min(count - i, block.size());
      if (!std::cin.read(reinterpret_cast<char *>(block.data()), n * sizeof(block[0])))
        throw std::runtime_error("incomplete resolved film");
      for (size_t j = 0; j < n; ++j, ++i) {
        auto [red, green, blue, variance] = block[j];
        valid &= std::isfinite(red + green + blue + variance) && variance >= 0;
        frame.linear[i] = {red, green, blue};
        if (history)
          uncertainty[i] = variance;
      }
    }
    if (!valid)
      throw std::runtime_error("invalid resolved film");
  } else
    film.ingest(std::cin, w, rows, spp, linear, guides, adaptive, slices);
  profile = {0, millis(start)};
  V eye = r.vec() * .01f, target = r.vec() * .01f;
  (void)r.vec();
  float fov = r.number();
  (void)r.number();
  (void)vaporSettings(r);
  PhotoSet set(scene, r);
  const auto guide = pinhole(set, eye, target, fov).framed(w, rows);
  if (resolved) {
    if (spp == 1 || !set.denoise || !set.detail || set.neural)
      throw std::invalid_argument("incompatible resolved film");
  } else {
    if (adaptive != (set.noise > 0) || set.edgeSamples > spp)
      throw std::invalid_argument("mismatched adaptive sample budget");
    start = Clock::now();
    frame = film.finish(defaultWorkers(), set, guide, history ? &uncertainty : nullptr);
    profile.resolve = millis(start);
  }
  if (history && !linear) {
    start = Clock::now();
    history->accumulate(frame, w, defaultWorkers(), set, guide, std::move(uncertainty));
    profile.temporal = millis(start);
  }
  if (linear)
    return sendLinear(frame);
  start = Clock::now();
  auto data = set.look.develop(std::move(frame.linear), w, defaultWorkers());
  profile.display = millis(start);
  send(data);
}

static void photoGpu(const Scene &scene, Reader &r) {
  V eye = r.vec() * .01f, target = r.vec() * .01f;
  (void)r.vec(); // Fast backdrop, unused by PhotoSet.
  float fov = r.number();
  (void)r.number(); // Fast light angle.
  auto vapor = vaporSettings(r);
  PhotoSet set(scene, r);
  if (set.neural)
    Oidn::shared();
  PhotoPacket packet(set, eye, target, fov, vapor);
  auto n = packet.words.size() * sizeof(uint32_t);
  std::cout << "data " << n << '\n';
  std::cout.write(reinterpret_cast<const char *>(packet.words.data()), n);
}

int main() {
  std::ios::sync_with_stdio(false);
  std::cout << std::setprecision(9);
  Scratch scratch;
  Scene scene;
  uint64_t spent = 0;
  std::optional<Film> shutter;
  std::unique_ptr<TakeHistory> history;
  std::string line;
  while (std::getline(std::cin, line)) {
    try {
      auto start = Clock::now();
      Reader r(line);
      auto command = r.read<std::string>();
      int height = 0;
      if (command == "rect") {
        height = r.count(8192);
        command = r.read<std::string>();
        if (!height || (command != "pixels" && command != "linear" && command != "photo-pixels" &&
                        command != "photo-linear" && command != "photo-slice" &&
                        command != "photo-slice-linear" && command != "photo-develop" &&
                        command != "photo-guides" && command != "photo-resolved" && command != "coverage" &&
                        !command.starts_with("photo-adapt")))
          throw std::invalid_argument("invalid rectangular render");
      }
      if (command == "update" || command == "instances") {
        auto mode = scene.update(r, command == "instances");
        double ms = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
        auto b = scene.world.bounds();
        std::cout << "ok " << mode << " " << ms << " " << scene.world.triangles() << " "
                  << scene.cache.size();
        for (V v : {b.lo, b.hi})
          for (int j = 0; j < 3; j++)
            std::cout << " " << v[j] * 100;
        std::cout << " " << scene.skipped << " " << (scene.world.instanced() ? "instanced" : "flat");
        if (scratch.enabled())
          std::cout << " " << scratch.liveBytes() << " " << scratch.peakBytes();
        std::cout << '\n';
      } else if (command == "scratch") {
        r.end();
        std::cout << "ok " << scratch.liveBytes() << " " << scratch.peakBytes() << '\n';
      } else if (command == "primitive") {
        auto local = makeShape(r);
        r.end();
        geometryBytes(local);
      } else if (command == "lathe-curve") {
        // The liquid has to fit between the rendered rings, not just the
        // control points. Return the same meridian without loading a scene.
        auto sections = latheSections(r);
        r.end();
        auto wall = prisma::geometry::curve(sections);
        std::cout << "ok";
        for (auto s : wall)
          std::cout << ' ' << s.radius << ' ' << s.y;
        std::cout << '\n';
      } else if (command == "photo-history") {
        int enable = r.count(2);
        r.end();
        auto accepted = history ? history->accepted : 0;
        auto moving = history ? history->moving : 0;
        const bool tracked = history && history->tracking();
        auto mapped = history ? history->mapped : 0;
        history = enable ? std::make_unique<TakeHistory>(enable == 2) : nullptr;
        std::cout << "ok " << accepted << ' ' << moving;
        if (tracked)
          std::cout << ' ' << mapped;
        std::cout << '\n';
      } else if (command == "photo-cancel") {
        r.end();
        shutter.reset();
        std::cout << "ok canceled\n";
      } else if (scene.objects.empty()) {
        throw std::invalid_argument("no scene");
      } else if (command == "photo-slice" || command == "photo-slice-linear") {
        int index = r.count(255), count = r.count(256);
        pixels(scene, r, command == "photo-slice-linear", true, height, &shutter, index, count, &spent, history.get());
      } else if (command == "gpu")
        gpu(scene, r);
      else if (command == "photo-gpu")
        photoGpu(scene, r);
      else if (command == "photo-resolved")
        photoDevelop(scene, r, false, false, history.get(), height, 1, true);
      else if (command == "photo-develop" || command == "photo-guides" ||
               command == "photo-adapt" || command == "photo-adapt-guides" ||
               command == "photo-adapt-shutter" || command == "photo-adapt-shutter-guides") {
        const int slices = command.starts_with("photo-adapt-shutter") ? r.count(256) : 1;
        photoDevelop(scene, r, command.ends_with("-guides"), command.starts_with("photo-adapt"),
                     history.get(), height, slices);
      } else if (command == "pixels" || command == "linear")
        pixels(scene, r, command == "linear", false, height);
      else if (command == "photo-linear" || command == "photo-pixels")
        pixels(scene, r, command == "photo-linear", true, height, nullptr, 0, 1, &spent);
      else if (command == "photo-profile") {
        r.end();
        std::cout << "ok " << profile.sampling << ' ' << profile.ingest << ' ' << profile.resolve
                  << ' ' << profile.temporal << ' ' << profile.display << '\n';
      } else if (command == "photo-budget") {
        r.end();
        std::cout << "ok " << spent << '\n';
      } else if (command == "coverage") {
        int w = r.count(1024);
        V eye = r.vec(), target = r.vec();
        Lens lens(eye * .01f, target * .01f, r.number());
        r.end();
        const int rows = height ? height : w;
        if (w < 1 || rows > 1024)
          throw std::invalid_argument("invalid mask dimensions");
        lens = lens.framed(w, rows);
        // Pinhole centre sample, including glass. Zero denotes background.
        // Two bytes per pixel, or four once a scene has more parts than that.
        const int size = scene.objects.size() < 65536 ? 2 : 4;
        std::vector<char> ids(size_t(size) * w * rows);
        for (int y = 0; y < rows; y++)
          for (int x = 0; x < w; x++) {
            auto ray = lens.ray((x + .5f) / w, (y + .5f) / rows, Samples{0, 0});
            auto hit = scene.trace(ray);
            if (hit.id < 0)
              continue;
            const uint32_t id = 1 + uint32_t(scene.world.object(hit));
            for (int k = 0; k < size; ++k)
              ids[size_t(size) * (y * w + x) + k] = char(id >> (8 * k));
          }
        send(ids);
      } else if (command == "ray") {
        // First part along one ray in mm, and how far it is. -1 is a miss.
        V from = r.vec(), to = r.vec();
        r.end();
        auto hit = scene.trace(Ray{from * .01f, unit(to)});
        std::cout << "ok " << (hit.id < 0 ? -1 : int(scene.world.object(hit))) << ' '
                  << (hit.id < 0 ? 0 : hit.t * 100) << '\n';
      } else if (command == "bounds") {
        r.end();
        std::cout << "ok";
        size_t offset = 0, index = 0;
        std::vector<Box> placed;
        if (scene.world.instanced())
          placed = scene.world.boxes(scene.objects.size());
        for (auto &instance : scene.objects) {
          Box bounds;
          if (!placed.empty())
            bounds = placed[index++];
          else
            for (size_t j = 0; j < instance.shape->points.size(); ++j)
              bounds.add(scene.mesh.points[offset++].p);
          for (V v : {bounds.lo, bounds.hi})
            for (int j = 0; j < 3; ++j)
              std::cout << " " << v[j] * 100;
        }
        std::cout << '\n';
      } else if (command == "relief") {
        int i = r.count(int(scene.objects.size()) - 1);
        Maps maps;
        Texture tex(r, maps);
        r.end();
        if (!tex.height)
          throw std::invalid_argument("missing height map");
        geometryBytes(displaced(*scene.objects[i].shape, tex));
      } else if (command == "bake") {
        send(bake(scene, r));
      } else if (command == "mesh") {
        int i = r.count(int(scene.objects.size()) - 1);
        r.end();
        geometryBytes(*scene.objects[i].shape);
      } else
        throw std::invalid_argument("unknown command");
    } catch (const std::exception &e) {
      shutter.reset();
      std::cout << "error " << e.what() << '\n';
    }
    std::cout.flush();
    if (!std::cout)
      return 1;
  }
  return std::cin.eof() ? 0 : 1;
}
