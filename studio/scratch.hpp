#pragma once
// Studio is one translation unit. The public default Mesh layout is unaffected.
#include <atomic>
#include <cstdlib>
#include <memory_resource>
#include <stdexcept>
#include <string>
#include <system_error>
#if defined(__linux__)
#include <cerrno>
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
#endif

namespace workbench {
// Allocate large arrays on preallocated, unlinked files. The kernel pages
// geometry, BVHs and texture texels on demand. No separate cache index or
// stale file reuse. Small vectors stay on the usual C++ heap.
class Scratch final : public std::pmr::memory_resource {
  static constexpr size_t threshold = 256 << 10;
  std::string folder;
  std::pmr::memory_resource *heap;
  std::atomic<size_t> current{}, peak{};
  bool do_is_equal(const std::pmr::memory_resource &other) const noexcept override {
    return this == &other;
  }

  void *do_allocate(size_t bytes, size_t alignment) override {
    if (bytes < threshold || alignment > 4096)
      return heap->allocate(bytes, alignment);
#if defined(__linux__)
    std::string path = folder + "/prisma-XXXXXX";
    int fd = mkostemp(path.data(), O_CLOEXEC);
    if (fd < 0)
      throw std::system_error(errno, std::generic_category(), "cannot create scratch file");
    // Reserve space first. A sparse mapping on a full disk can SIGBUS later.
    int error = unlink(path.c_str()) ? errno : 0;
    if (!error)
      do {
        error = posix_fallocate(fd, 0, off_t(bytes));
      } while (error == EINTR);
    void *p = MAP_FAILED;
    if (!error) {
      p = mmap(nullptr, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
      if (p == MAP_FAILED)
        error = errno;
    }
    close(fd);
    if (error)
      throw std::system_error(error, std::generic_category(), "cannot reserve scratch storage");
    size_t used = current.fetch_add(bytes) + bytes;
    size_t before = peak.load();
    while (used > before && !peak.compare_exchange_weak(before, used)) {
    }
    return p;
#else
    throw std::runtime_error("file-backed Studio buffers require Linux");
#endif
  }
  void do_deallocate(void *p, size_t bytes, size_t alignment) override {
    if (bytes < threshold || alignment > 4096) {
      heap->deallocate(p, bytes, alignment);
      return;
    }
#if defined(__linux__)
    munmap(p, bytes);
    current.fetch_sub(bytes);
#endif
  }

public:
  Scratch() : heap(std::pmr::get_default_resource()) {
    if (const char *dir = std::getenv("PRISMA_SCRATCH_DIR"); dir && *dir) {
      folder = dir;
      std::pmr::set_default_resource(this);
    }
  }
  ~Scratch() override {
    if (enabled())
      std::pmr::set_default_resource(heap);
  }
  bool enabled() const { return !folder.empty(); }
  size_t liveBytes() const { return current.load(); }
  size_t peakBytes() const { return peak.load(); }
};
} // namespace workbench
