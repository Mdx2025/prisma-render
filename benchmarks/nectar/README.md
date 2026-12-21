# Néctar · from an empty scene to a PNG

[Prisma Engine](../../README.md) · [Six runs (CSV)](results/benchmark.csv) · [Raw timestamps (JSON)](results/takes.json)

**Question:** How long did each of two specific CPU pipelines take to generate
the same raspberry geometry and save one front view? This is a comparison of
finished workflows, not an equal-error rendering contest.

| Blender Cycles 5.2.3 LTS | Prisma Lab · Néctar |
| :---: | :---: |
| ![Blender Cycles timed frame](results/cycles.png) | ![Prisma Lab timed frame](results/prisma.png) |
| Run 2 · 31.045 s | Run 1 · 12.226 s |

Open the images at full size. Compare the bright upper lobes, the shadows
between them and the fine fibers at the silhouette. Both images were saved
during timed runs. They have different surface and lighting responses.

## Reproduce at three levels

Run commands from the repository root. The [local include tree](include/prisma)
is a frozen research variant, not a replacement for the
[top-level C++ API](../../include/prisma). The two header sets define overlapping
types. Do not mix them in one build.

### 1. Audit the recorded numbers without rendering

Requires only Python 3.9+ and `diff`.

```sh
mkdir -p build
python3 benchmarks/nectar/report.py benchmarks/nectar/results/takes.json > build/recomputed.csv
diff -u benchmarks/nectar/results/benchmark.csv build/recomputed.csv
```

No output from `diff` means all six rows match. The [report script](report.py)
checks run order, a shared geometry digest and timestamp ordering before
selecting the middle total for each engine. JSON takes are zero-based; CSV
runs start at 1. The JSON field `seed` stores three generation timestamps;
the actual random seed is 1924 in [recipe.hpp](recipe.hpp).

### 2. Render just the Prisma frame

On Linux with GCC and C++20 threads, no Blender or Python is required:

```sh
sh benchmarks/nectar/build.sh still
build/nectar/still > build/nectar/prisma.ppm
```

This computes the 1080 × 1080 image at 24 samples per pixel. It does not
produce a comparable timing: the output is PPM, and there are no warm-ups or
paired runs. Do not expect bitwise identity across compilers and CPUs.

### 3. Repeat the paired experiment

Use Linux x86-64 with GCC, Python 3, and Blender 5.2.3 LTS with Cycles,
NumPy and CPU denoising available. The driver reads Linux CPU metadata
from `/proc/cpuinfo`. Run a **new background process**, never an interactive
session: [take.py](take.py) resets Blender to an empty scene on every take.
The build and run replace files in `build/nectar/`; archive earlier runs first.

```sh
sh benchmarks/nectar/build.sh
blender --background --factory-startup --python-exit-code 1 --python build/nectar/take.py
python3 benchmarks/nectar/report.py build/nectar/takes.json > build/nectar/benchmark.csv
```

Look for `TAKES VERIFIED`. The driver writes the raw data, warm-up images,
six timed images and `takes.zip` next to the copied driver. In the ZIP,
`B.png` and `P.png` are the selected Cycles and Prisma frames. Compare the
new CSV with the archive for context, not as a pass/fail speed threshold.

## Clock boundaries

- **Before timing:** start one Blender process, load the native module,
  clear the scene, select the renderer and set resolution and output options.
  Code development, compilation and process startup are excluded.
- **Start:** call the shared [procedural generator](create.cpp). No cached
  mesh, GLB, image or saved Blender scene is loaded. Each run creates 101
  drupelets (136,956 triangles), 91 styles (26,390) and 147,513 triangular
  fibers. The driver checks counts and hashes positions, normals and indices
  after timing. Both paths use the same input arrays; native fibers restore
  their internal winding and retain strand tangents.
- **Assembly:** Blender creates three editable meshes, computes edges,
  installs custom normals and updates the scene. Prisma builds native trace
  structures and its integrated surface rig. These operations are not identical.
- **Render and save:** Cycles uses Principled shading, procedural detail,
  subsurface scattering, up to five bounces and denoising. Prisma uses the
  [Néctar studio](research/second/nectar.hpp) with a fitted skin and light response.
  The clock stops after the RGB PNG write returns, before digest checks and cleanup.

Assembly is the last cumulative assembly timestamp minus generation time.
Render and save is total minus the ready timestamp. The remainder is generation
and other setup, including the Blender material and camera setup outside assembly.
The total is measured directly. Stages come from the selected take, not separate
medians. Display rounding can affect sums.

## Recorded runs

AMD EPYC-Milan, CPU only, four render threads, matched front framing,
1080 × 1080 pixels and 24 samples per pixel. Each path received one untimed
192 × 192 warm-up at two samples per pixel. The three pairs ran sequentially
in Prisma/Cycles, Cycles/Prisma, Prisma/Cycles order.

| Pipeline | Run 1 (s) | Run 2 (s) | Run 3 (s) |
| --- | ---: | ---: | ---: |
| Cycles | 33.521 | **31.045** | 29.704 |
| Prisma | **12.226** | 12.273 | 12.090 |

Three runs describe this scene on this host. They do not establish performance
on other assets, GPUs or hardware. Matching samples per pixel does not match
work per sample, image quality or error.

### Where the time went

Stages from the selected runs, in seconds (not independent stage medians):

| Stage | Blender Cycles 5.2.3 LTS | Prisma Lab |
| --- | ---: | ---: |
| Generation and remaining setup | 0.135 | 0.094 |
| Mesh assembly | 0.923 | 0.130 |
| Render and save | 29.987 | 12.002 |
| **Total** | **31.045** | **12.226** |

## Earlier isolated tests

These measurements used different boundaries. **Do not add them together**
or substitute them for the full runs above.

| Experiment | Cycles | Prisma | Scope |
| --- | ---: | ---: | --- |
| [Base mesh](results/base.json) | Shared | Shared | 629.73 ms median of 11 generations with file output; 163,346 triangles before fibers |
| [Assembly only](results/isolated.json) | 740.58 ms | 96.46 ms | Median of 11 runs per engine, arrays already in memory; editable meshes vs three auxiliary trace structures |
| [Image only](results/isolated.json) | 27.994 s | 11.357 s | Median over five views, 1080² at 24 samples; PNG with denoising vs PPM with separate setup |

In the isolated JSON, B means Cycles and P means Prisma. Values are in
milliseconds. Sum each trial's three group durations before taking the assembly
median. The image angles were 0°, 90°, 180°, 270° and 45°, not five repeats of
one angle. The earlier datasets are historical records; the driver above reruns
only the empty-scene experiment.

### Material portability control

A separate test compared a direct GLB import in Cycles with Prisma's native
material at 0°, 48° and 174°. The upright model had 163,346 body and style
triangles plus 147,207 fibers (310,553 total). It was **not** the tilted
310,859-triangle timing mesh. The GLB carried three 512 × 512 maps
(albedo, roughness and normal), not the procedural shader. The highlight
width, depth of red and fine grain changed on import.

| Pipeline | 0° | 48° | 174° |
| --- | ---: | ---: | ---: |
| [Cycles, imported GLB](results/portability.json) | 5.95 s | 5.87 s | 5.91 s |
| [Prisma, native material](results/native.csv) | 4.12 s | 4.30 s | 3.95 s |

These are 640 × 640 CPU images at 20 samples per pixel. The JSON's
`resolution` describes the texture maps, not frame width. Use the
`portable.glb` entry, not the lighter mesh. The two tests ran on different
machines. Cycles excluded import and wrote denoised PNGs; Prisma excluded
setup and wrote PPMs. **Do not calculate a speed ratio from these rows.**
