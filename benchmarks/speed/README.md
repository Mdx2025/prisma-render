# Same-output CPU comparison and WebGPU validation

[Prisma](../../README.md) · [CPU runs and SHA-256 digests](cpu.json) · [WebGPU pixel checks](quality.json) · [Render on your machine](../../docs/compute.md)

## CPU: time to finished files

How long until the modeled object and the last frame are on disk? We compared
the [previous revision, f073445](https://github.com/Mdx2025/prisma-render/tree/f07344515cd99cd001a8ac2b4f629a60ac960b66)
with the optimized C++ renderer. Both used four workers. **All 53 PPM images
and the six OBJ outputs matched byte for byte**, including each turntable pose.
The change in automatic worker selection is not part of these gains.

![Median wall times before and after with savings on a zero-based scale](times.png)

| Workload | Before | After | Time saved |
| --- | ---: | ---: | ---: |
| Knot | 679.40 ms | 536.63 ms | 21.01% |
| Knot, 48 frames | 6,201.98 ms | 5,413.50 ms | 12.71% |
| Amber | 538.88 ms | 454.13 ms | 15.73% |
| Marine | 606.50 ms | 502.40 ms | 17.16% |
| Alloy | 313.49 ms | 217.79 ms | 30.53% |
| Lens | 423.93 ms | 289.12 ms | 31.80% |

Elapsed time includes process startup, geometry, OBJ, acceleration structure,
rendering, tone mapping and PPM writes. It excludes compilation, checksum
verification and video encoding. For Atelier, the median **render stage alone**
decreased by 12.1–28.2%, and the median OBJ export time decreased by 63.6–66.2%.
Medians of individual stages need not sum to the median of the whole process.

- Linux x86-64, AMD EPYC-Milan, GCC 15.2, Makefile defaults
  (`-O3 -ffp-contract=off`). One untimed warm-up per version and case.
  Four timed pairs in AB, BA, AB, BA order. Each percentage is
  `100 × (1 − median(new) / median(old))`, before rounding.
- Knot: 512 × 512 at 8 uniform samples per pixel (spp). Turn: 48 frames
  of 320 × 320 at 4 uniform spp. Same pose and material functions.
- Atelier: 256 × 256, up to 16 spp, adaptive tolerance 0.12, seed 0.
  Amber is perfume at 19°; Marine is perfume at −26° with the marine palette
  and aperture 0.12. Alloy and Lens use defaults. The sample counts for
  **each** case had to match between versions.
- The [older uniform/adaptive study](../atelier/README.md#sampling-benchmark)
  changed the sampling policy, not the implementation. Its figures cannot
  be added to these percentages. These are observations on a shared machine,
  not guarantees for different hardware, scenes or compiler flags.

### What changed

Each internal BVH node holds the bounds of both children together. SSE2
or NEON tests both children; other builds use scalar arithmetic. Traversal
visits the closer child immediately. Opaque occlusion tests can stop at
the first blocker. The optical path reuses the hit it already found for
reflections. Knot refits the tree after the first frame rather than
re-sorting faces. OBJ coordinates are formatted without per-value stream
overhead; PPM pixels are written in rows.

### Reproduce

From a complete clone with the baseline commit and both versions on the
same machine, use the [setup instructions](../../docs/setup.md) and Python 3.9+.
Keep the same compiler and flags for both. The script refuses to overwrite
its output and stops if the geometry, pixels or sample count changes.

```sh
base=$(mktemp -d)
git archive f07344515cd99cd001a8ac2b4f629a60ac960b66 | tar -x -C "$base"
make -B -C "$base" build/knot build/atelier
make -B build/knot build/atelier
python3 benchmarks/speed/compare.py "$base" result.json
```

## WebGPU output check

This is a separate **image comparison**, not a GPU benchmark. The compute
shaders ran via Dawn with Vulkan SwiftShader 5.0.0 on Linux, a **software**
adapter. We did not time a physical GPU or test a Mac. The comparison
does not measure the speed of an unrelated Metal renderer.

[Raw RGB hashes and metrics](quality.json). Knot uses 512 × 512 at 8 spp.
Atelier uses 256 × 256 at 32 spp, with **uniform sampling on both sides**.
The camera, geometry and sample sequence are matched within each pair.
All five OBJ files matched. The columns are CPU, WebGPU and
`min(255, 16 × abs(CPU − WebGPU))` per RGB channel.

![Knot on the CPU, the WebGPU implementation, and amplified pixel differences](knot.png)

![Four Atelier cases with differences concentrated in the glass](compute.png)

| View | PSNR ↑ | Mean absolute difference ↓ | Largest channel difference | Channels differing by more than 2 |
| --- | ---: | ---: | ---: | ---: |
| Knot | 81.66 dB | 0.00007 | 11 | 3 |
| Amber | 48.48 dB | 0.17496 | 84 | 979 |
| Marine | 44.86 dB | 0.19183 | 84 | 1,737 |
| Alloy | 77.82 dB | 0.00028 | 10 | 4 |
| Lens | 72.96 dB | 0.00231 | 7 | 15 |

PSNR uses the mean squared difference over all displayed RGB channels,
peak 255. It measures agreement, not physical accuracy. A low mean can
hide a large local change: glass near the neck and base is more sensitive
to small differences in ray arithmetic. The [test](../../tests/check_gpu.py)
requires at least 38 dB and at most 0.5 mean absolute error for the two
perfume views, 45 dB and 0.25 for the other three views. The CPU remains the
reference for exact comparisons.

To regenerate five pairs with a compatible adapter, follow
[WebGPU setup](../../docs/compute.md#render-from-the-command-line) and run:

```sh
python3 tests/check_gpu.py --evidence out/pairs
```

For CPU-only validation with a software Vulkan driver, explicitly add
`--allow-software`. To measure a real device, use
`python3 tests/check_gpu.py --benchmark hardware.json` instead. That mode
rejects software adapters and includes process startup and output in
the comparison. Do not compare the browser's warm dispatch time to CPU
process wall time.
