# Studio controls: speed, fidelity and scale

Run from the repository root. Use a fresh directory for each output. C++20,
Python 3.9+ and Make suffice for Studio. The matched renderer control also
needs Blender, the device tests need [Dawn](../../docs/compute.md), and the
scale test reads peak RSS on Linux. Nothing here needs a GPU to build the
native scenes.

The names are deliberate. **Field** (originals) is a static analytic surface;
**field** (studies) evolves a field over time. The two dandelions and the two
forests are also distinct. Do not time one and show another.

For a quick independent replay of the **arithmetic** in the records, run
`python3 benchmarks/advance/audit.py`. This verifies repeated-image hashes,
trial ordering, medians, and error thresholds. It does not rerender the
images. It reports time reductions for this build even when they are
negative. Performance measurements are for the named test systems.

## Reconstruct the five original controls

```sh
make build/studio
python3 benchmarks/advance/originals.py
```

For a same-host comparison, build the reference from the same machine and
compiler. Use the **same** Python frontend for both workers. The old revision
below understands the original settings, not the new transport extensions.

```bash
set -eo pipefail
base=0120ca410642b7a448cd37db126dc7c11bc44dc4
mkdir build/reference
git archive "$base" Makefile include studio examples/compute/stream.hpp | tar xf - -C build/reference
make -C build/reference build/studio
jobs=()
for case in Lens Wish Bloom Tide Field; do
  jobs+=(--job "build/originals/$case.json" "build/originals/$case-lit.json")
done
for format in png exr; do
  runs=6
  if [ "$format" = exr ]; then runs=4; fi
  python3 benchmarks/advance/paired.py --base build/reference/build/studio \
    "${jobs[@]}" --format "$format" --out "build/paired-$format" \
    --width 224 --spp 32 --workers 4 --runs "$runs" | tee "build/$format.jsonl"
done
python3 benchmarks/advance/quality.py "${jobs[@]}" --out build/budgets \
  --workers 4 --width 1080 --spp 192 --noise .06 --edge-samples 64 | tee build/budgets.jsonl
```

The paired script loads each scene in two persistent workers, warms each
once, then reverses the order on every pair. Each encoded image must have
the **same file hash** as the other worker and all repeats. Medians use
`render_ms`, excluding file encoding and writing. `wall_s` includes both.
Repeat on an idle host; differences of a few percent may be scheduling noise.
GCC users can repeat in a fresh tree after `make tuned` to study PGO separately.

On one AMD EPYC Milan host, 224², 32 spp and four threads, the
[PNG](results/paired-png.jsonl) and [linear EXR](results/paired-exr.jsonl)
file hashes agreed in all 50 measured pairs. These are hot worker
medians (ms), **not** the cost of a full-resolution render.

| Case | Base PNG | New PNG | Base EXR | New EXR |
| --- | ---: | ---: | ---: | ---: |
| Lens | 696.2 | 621.7 | 679.4 | 625.9 |
| Wish | 906.7 | 790.2 | 913.3 | 811.4 |
| Bloom | 929.4 | 855.0 | 845.6 | 779.7 |
| Tide | 974.8 | 872.3 | 917.2 | 802.9 |
| Field | 660.8 | 610.9 | 676.3 | 593.5 |

### Full-size revision comparison

A separate [1080 × 1080 PNG run](results/paired-1080.jsonl) used the same
four CPU threads, fixed 192 spp, GCC 15.2 and one AMD EPYC Milan machine
for both builds. The baseline was the worker at `a2fbb7c` (#33). Build
both with the repository defaults on the same machine. The candidate
includes the rendering changes to `68e2c67`; the later dense-ring geometry
and low-memory fixes were not timed here. Both binaries used the same
current frontend. The order was **base, candidate, candidate, base** per
scene, without a discarded warm-up. These are medians of **two** per
side, not independent sessions. All ten pairs reproduced the earlier
fixed PNG hashes. All five medians improved. None reached the first
target with four threads here.

| Scene | Base (s) | Updated (s) | Time saved |
| --- | ---: | ---: | ---: |
| Lens | 89.00 | 78.74 | 11.53% |
| Wish | 112.88 | 101.71 | 9.90% |
| Bloom | 111.85 | 102.08 | 8.74% |
| Tide | 119.08 | 105.33 | 11.54% |
| Field | 79.51 | 73.96 | 6.97% |

Repeat the `git archive` step above for `a2fbb7c` in a clean tree. With
the same five `jobs`, run:

```bash
python3 benchmarks/advance/paired.py --base build/reference/build/studio \
  "${jobs[@]}" --out build/paired-full --width 1080 --spp 192 \
  --workers 4 --runs 2 --warmup 0 --format png | tee build/paired-1080.jsonl
```

Do not compare these absolute times to another VM or to the adaptive run
below. Machine load, virtual CPU quotas and build environment matter. The
correct contrast is always the two columns from the **same** control.

### Image cost, not a speed guarantee

The quality script renders one fixed then one adaptive image per case.
Add `--reference path/to/old-png` to also compare the fixed result with
`Lens.png`, `Wish.png`, etc. The original fixed PNG hashes are recorded
in [the measurements](results/quality.jsonl). The following are individual
CPU observations, not medians, with four render threads on an AMD EPYC Milan
VM. Neither variant changes the camera, resolution or materials. The
**adaptive** variant uses *fewer* samples. It is optional and not equivalent
to fixed sampling.

| Case | Fixed 192 spp (s) | Adaptive, up to 192 (s) | RGB8 RMSE, 0–255 | First target (s) |
| --- | ---: | ---: | ---: | ---: |
| Lens | 175.02 | 91.28 | 0.86 | 45 |
| Wish | 209.12 | 126.76 | 0.40 | 75 |
| Bloom | 223.77 | 50.74 | 1.02 | 60 |
| Tide | 228.07 | 80.75 | 1.47 | 70 |
| Field | 145.94 | 48.66 | 1.21 | 40 |

Only Bloom met that time target in the adaptive pass. Inspect peaks and
edges, not just the mean. `within_two` is a **channel** fraction. The
contrast ratio divides the sums of absolute horizontal and vertical RGB
differences. A ratio close to one does not rule out local blur or shimmer.

### Working-set and thread controls

Run the original controls first to create `build/originals`. To vary the
worker count while keeping the same executable, use:

```sh
python3 benchmarks/advance/threads.py --out build/thread-study --workers 4 16
```

Pick counts the host can actually sustain. Each fixed pair uses the same
sample budget. The test alternates the first count between scenes and
stops on any file mismatch. Finally, it runs a separate adaptive render
with the **second** count. The reported image error is relative to the
fixed image on the same machine. Single observations are not medians;
background load, throttling and virtual CPU placement can change times.
A change of hardware or math library can change floating-point results.
Do not compare hashes from one host and timings from another.

On one AMD EPYC 7413 with GCC profile-guided optimization (`make tuned`),
[one run per setting](results/threads.jsonl) produced identical fixed PNGs
at both counts. All five fixed images met the first time target with 16
workers on this host. **This is a concurrency result**, not a comparison
of engine versions or evidence that four workers meet those targets.
The adaptive column is a separate budget (`noise=.06`, `edge_samples=64`).

| Scene, 1080² | Fixed 4 (s) | Fixed 16 (s) | 4 / 16 | Adaptive 16 (s) | RGB8 RMSE |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lens | 114.98 | 43.16 | 2.66× | 27.81 | 0.86 |
| Wish | 140.48 | 54.21 | 2.59× | 34.02 | 0.40 |
| Bloom | 161.91 | 46.05 | 3.52× | 13.20 | 1.02 |
| Tide | 186.93 | 56.51 | 3.31× | 21.46 | 1.47 |
| Field | 127.40 | 39.42 | 3.23× | 13.63 | 1.21 |

[Across the two test environments](results/host-variation.json) the fixed
PNGs were **not** byte identical. Decoded RGB8 differed by at most one level
in any channel. The machines, system libraries and build settings were not
controlled individually, so this cannot be attributed to one cause.

### Repeating the compiler comparison

[Four pairs per scene](results/pgo-1080.jsonl) on an EPYC 7413 compared
two builds of the **same code** with 16 workers. We timed 1080² and
192 fixed samples, alternating the first build with no discarded warm-up.
All **20** PNG pairs were byte-identical on this host. The 16-thread
times in the preceding single-run table are not stable predictions:
three of the five scenes met their initial time goal at the median in
this repeat. Profile-guided optimization helped two scenes and cost
time on the others, notably Tide. Use measured results for your mix.

| Scene | Standard (s) | Profile-guided (s) |
| --- | ---: | ---: |
| Lens | 61.36 | 54.50 |
| Wish | 34.04 | 34.30 |
| Bloom | 46.44 | 48.39 |
| Tide | 72.04 | 83.09 |
| Field | 31.18 | 27.94 |

To repeat, set up the `jobs` array above. Copy a fresh default
`build/studio` to `build/standard`, run `make tuned`, then:

```bash
python3 benchmarks/advance/paired.py --base build/standard \
  "${jobs[@]}" --out build/pgoprobe --width 1080 --spp 192 \
  --workers 16 --runs 4 --warmup 0 --format png | tee build/pgo-1080.jsonl
```

## Matched CPU rendering, not a comparison of final artwork

```sh
make build/studio build/bust
python3 benchmarks/advance/control.py --out build/neutral --width 512 --spp 32 --repeat 5 --reference 128 --threads 4
mkdir build/cycles-run
cp benchmarks/advance/cycles.py build/neutral/controls.zip build/cycles-run/
blender --background --factory-startup -t 4 --python-exit-code 1 --python build/cycles-run/cycles.py
python3 benchmarks/advance/report.py build/neutral/prisma.zip build/cycles-run/cycles.zip --previews build/neutral-png > build/neutral.json
```

Use a clean directory containing just `cycles.py` and `controls.zip` for the
Blender pass. On a host with an isolated Blender runner, stage those files
there and retrieve `cycles.zip`. Do both passes on the **same machine** and
avoid concurrent workloads. `report.py` checks matching camera, geometry
hash, triangle counts, settings, repeat counts and medians. It reads
32-bit scene-linear EXRs. PNG previews use the same sRGB transfer on
both sides, not either renderer's default display transform.

Each renderer imports the same static GLB with a single neutral finish
(linear RGB 0.35, roughness 0.55, metallic 0), no Studio extras and no
animation tracks. Constant environment 0.15625, matched pinhole view,
four bounces, box reconstruction, no adaptive sampling or denoising.
The test measures the render call **through EXR writing**, after import
and one warm-up. It excludes building the model, simulation, process
startup and assembling the GLB. The engines do not share an integrator,
random numbers or all internal scene caches. The two passes ran in
separate batches, not interleaved.

| Shared geometry | Prisma (ms) | Cycles (ms) | Mask IoU |
| --- | ---: | ---: | ---: |
| Clock | 1,757 | 3,207 | 1.0000 |
| Field | 1,418 | 2,148 | 1.0000 |
| Bubble | 738 | 1,124 | 0.9998 |
| Chocolate | 698 | 1,106 | 0.9997 |
| Raspberry | 1,033 | 1,707 | 0.9996 |
| Forest | 3,479 | 3,024 | 0.9997 |
| Dandelion | 1,762 | 2,914 | 0.9913 |
| Portrait | 1,050 | 1,477 | 0.9996 |

[512 × 512, 32 spp](results/neutral-512.json): five-run medians, Blender
5.2.3 LTS, AMD EPYC Milan, four threads each. Cycles was quicker in the
forest. [192 × 192, 16 spp](results/neutral-192.json) was a separate
three-repeat smoke test. Mask IoU is coverage inferred by distance from
the background, **not** a pixel or colour match. Each engine's last
measured frame is also compared with its own 128-sample reference. Both
engines change the seed to 229 for the reference only, so neither is
rewarded for reusing its own lower-sample prefix. The same seed number
does not mean the same random sequence across renderers. Cross RMSE
compares the two references. The mask and error tests cannot establish
equivalent glass, skin, thin film, authoring speed or animation quality.

## Art studies and motion

```sh
python3 benchmarks/advance/studies.py --out build/art --width 1080 --spp 192 --workers 4 --cases field wish dew bubble clock forest chocolate pressure city melt shards canopy
make build/portrait
python3 examples/portrait/render.py --out build/mira --width 1080 --spp 32
python3 benchmarks/advance/motion.py --out build/motion --cases field clock --width 720 --spp 48 --seconds 2 --fps 24
python3 benchmarks/advance/motion.py --out build/seeds --cases micro --width 640 --spp 48 --seconds 5 --fps 24
python3 benchmarks/advance/filaments.py --out build/fibres
python3 benchmarks/advance/coherence.py --out build/history
```

The first command writes editable models and lights. Replay using
`./prisma render build/art/field.json --time 1.25 --photo build/art/field-light.json --width 1080 --spp 192 --out build/field.png`.
Use the **pose** in the record for each study. The portrait uses the
separate [Mira pipeline](../../docs/portrait.md), not a claim that Studio
inferred a human from photographs. In the neutral control only the geometry
travels. `chocolate` is viscous flow; `melt` adds an energy and phase model.
The effect models and their bounds are documented in
[agent creation](../../docs/agent-creation.md#local-dynamics-and-scale).

Motion defaults to two shutter slices and opt-in temporal history.
`--no-history` runs a separate control. The harness checks every frame
and stores ordinary PNGs, a concatenated PNG stream and timing/hash records.
The filament test tracks seed groups, not visibility of every fibre. For
the isolated 16 µm hairs, [the measured](results/filaments.json) aggregate
linear luminance differed by 0.124% between 48 and 256 spp at 640 square.
That is not a bound on per-pixel error or temporal flicker. `coherence.py`
compares 12 consecutive RGB8 frames with a matched high-sample sequence.
Both the filament and motion checks use a separate seed (229) for the
higher-sample reference. This affects the error measurement, not the
generated artwork or the shipped animation.
Its temporal diagnostic is the RMS of each change in the residual image,
not the difference between consecutive moving frames.

[Frame residuals](results/coherence.json) at 160 square and 16 spp vs
128 spp, two shutter slices. Median error in RGB8 units, smaller is better:

| Subject | Single | Reprojected | Residual change, single | Residual change, reprojected |
| --- | ---: | ---: | ---: | ---: |
| Clock | 10.22 | 9.96 | 13.76 | 13.27 |
| Seed flight | 18.93 | 17.69 | 26.06 | 24.31 |
| Field | 20.30 | 20.30 | 19.84 | 19.84 |

This is a small moving crop in time, not a flicker-free claim. The
deforming field sees almost no advantage, as there is no reliable rigid
correspondence. For the five-second flight, the camera tracks the tuft
of seed 50 and shifts its focal plane as the seed leaves the flower.

### Same 48 frames at two budgets

```sh
for samples in 192 48; do
  python3 benchmarks/advance/motion.py --out "build/take-$samples" --cases field \
    --width 1080 --workers 16 --seconds 2 --fps 24 --slices 2 --spp "$samples"
done
python3 benchmarks/advance/take_quality.py build/take-192 build/take-48
```

[Two full CPU takes](results/take-1080.json) of the new dynamic field,
not the static Field model. One AMD EPYC 7413, 16 render threads, GCC
13.3.0, 1080 × 1080, 24 fps, 0.42 shutter, two slices and temporal history.
Each take has 48 distinct PNGs. Render the 192-spp take first, then the
48-spp preview, **not** alternating. These are medians across different
poses, not repeated timings of one pose.

| Samples per pixel | Median frame (s) | Slowest frame (s) | Sum of render (s) | Take (s) |
| --- | ---: | ---: | ---: | ---: |
| 192 | 30.18 | 74.80 | 1628.47 | 1634.23 |
| 48 | 11.68 | 23.99 | 525.73 | 531.78 |

The lower budget **changes the image**, not just the time. The median
RGB8 RMSE was 6.090 (worst 6.648, zero-based frame 30);
the median share of channels within two levels was
84.69%. Median RMS change in the frame residual was
7.796. These are decoded source PNGs, before video compression.
The two takes use the same seed, unlike the independent reference in the
small control above. The higher budget is not noise-free ground truth.
No 10-second median was reached at either budget.

### Fine-strand filters

```sh
# To include OIDN, point PRISMA_OIDN at an installed OIDN 2.x library.
python3 benchmarks/advance/filters.py build/denoised --oidn
```

[One 384² crop](results/filters.json) of the 15,048-strand flight, four
CPU threads on EPYC Milan. A separate, unfiltered 256-spp render (seed
229) fixes the edge mask. We selected 68,988 horizontal/vertical adjacent
pixel pairs differing by at least 16 display-luma levels. The edge columns
are the mean absolute error of the gradient magnitude, and the ratio of
summed magnitudes to the reference. Noise can inflate the latter. The
reference is noisy too: neither statistic identifies all true edges.

| 48 spp, seed 0 | RGB8 RMSE | Edge MAE | Edge ratio |
| --- | ---: | ---: | ---: |
| Unfiltered | 22.37 | 25.43 | 1.15 |
| Spatial | 17.66 | 24.16 | 0.52 |
| Detail | 15.47 | 19.23 | 0.78 |
| OIDN 2.5.1 CPU | 11.66 | 20.75 | 0.45 |

OIDN lowered global error, but the detail filter better preserved these
contrasts at 48 spp. At 16 spp OIDN had lower error on both measures.
OIDN gave identical hashes at 4, 1 and 4 workers for both budgets.
It is an optional library, not a change to Studio's default output.
Without `--oidn` the command compares just the three built-in options.

## Authoring and memory

```sh
python3 benchmarks/advance/kit.py build/vase --width 448 --spp 32 --frames 3
python3 benchmarks/advance/kit.py build/flask --style flask
python3 benchmarks/advance/kit.py build/carton --style carton
python3 benchmarks/advance/scale.py --out build/scale > build/scale.jsonl
```

The synthetic product test supplies three masks, reconstructs without
access to the source geometry, checks hashes and evaluates a fourth view
at 45°. [Measured silhouette IoU](results/kits.json) at that angle was
99.03% for the vase (smoothed loft), 98.92% for the bottle (raw loft)
and 97.58% for a box (visual hull). The first two shapes informed the
selector: a hull squared off their unseen contours. Only the input masks
are used during fitting. This is not a blind photographic benchmark,
proof of interior topology or a material reconstruction score.

[Scale data](results/scale.jsonl) reports the Python process separately
from worker peak RSS. At 160 square, 8 spp, 6,400 native tree instances
represent 32,716,800 triangles from 12 shapes. Projected detail represents
4,845,640 from 51 shapes. Median render times were 458 and 428 ms. This is
a geometry change, not an exact optimization. Neither count is a measure
of distinct triangles loaded into RAM. The separate `canopy` study uses
a different generator. For file-backed geometry and compressed imports see
[storage](../../docs/import.md).

### File-backed geometry under a private allocation limit

On Linux, make a new folder on a local filesystem with 2 GiB free:

```sh
python3 benchmarks/advance/paging.py --sides 768 --out build/mapped-768
python3 benchmarks/advance/paging.py --sides 1152 --out build/mapped-1152
```

[Recorded runs](results/paging.json): three fresh workers build **the same
non-instanced geometry** in each run. Under the inherited limit the
reference rendered normally. With `RLIMIT_DATA` set to 96 MiB on the child,
both heap-only workers declined the build. Applying the *same limit*
and enabling file-backed storage reproduced both reference PNGs byte for
byte. For 1,324,800 triangles the file mappings peaked at 397 MiB and
private data after the render was 35 MiB. Peak RSS was **354 MiB** including
file-backed pages, not 96 MiB. This tests Linux allocation pressure, not
running on a 96 MiB computer. Other systems can give different results
depending on allocator, thread stacks and available disk.

## Device checks

```sh
make check-advance check-photo check-animation check-create check-device
./prisma devices
# Install the optional WebGPU dependencies first:
pnpm --dir examples/compute install --frozen-lockfile --ignore-scripts
python3 tests/check_advance.py --gpu
python3 tests/check_photo_gpu.py
python3 tests/check_large_photo.py --width 4096 --guided
# After creating build/originals above, compare real scene inputs too:
python3 benchmarks/advance/devices.py build/devices
```

For the last four Python commands, `--allow-software` permits a software
adapter for **correctness**, not timing. The optional large job checks
one sample on a simple scene. At 8192 square a guided readback carries
3 GiB before display processing. Allow enough RAM, scratch and timeout.
The WebGPU adapter limit is not free VRAM. Do not extrapolate CPU or
SwiftShader timing to physical GPU hardware. Use the target machine's
[paired calibration](../../docs/compute.md#choose-by-measurement).

### NVIDIA T4 on Vulkan

[Measure on a physical adapter](hardware.py), not on an emulator. On one
Google Colab session we used an Intel Xeon at 2.00 GHz (2 vCPU) and an
NVIDIA T4 (15 GiB), Ubuntu 24.04.5, Vulkan 580.82.07, Node.js 22.23.5
and Dawn via `webgpu` 0.6.2. The [records](results/t4.json) include the
build, worker and shader hashes, warm medians' inputs, calibration cost
and both fresh-process replays. This compares the devices **on this
machine**, not a T4 against four or sixteen AMD cores. The worker was
built with GCC 13.3 and `ARCH=` (portable x86-64, SSE2), **not** the
default `-march=native`. Both devices used that same worker.

```sh
# Use new output folders. No --allow-software in this test.
python3 benchmarks/advance/hardware.py build/t4-field --case field --width 512 --spp 32
python3 benchmarks/advance/hardware.py build/t4-small --case field --width 192 --spp 24
python3 benchmarks/advance/hardware.py build/t4-wish --case wish --width 256 --spp 24
python3 benchmarks/advance/hardware.py build/t4-clock --case clock --width 96 --spp 12 --take --temporal
python3 benchmarks/advance/hardware.py build/t4-bubble --case bubble --width 64 --spp 8 --runs 5
```

After one warm-up pair each case alternated device order for three measured
pairs (five for the bubble). Times are medians in seconds for one render,
or **all six frames** for the clock with three shutter slices and history.
The script then replays `auto` with the measured profile and explicitly
requests the other device. It checks the decoded RGB of each against its
own pilot. The two rightmost columns report the **worst** frame of each
pair, using 8-bit channel values.

| Study | Size, spp | CPU | T4 | Profile | RGB RMSE | Within two |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Dynamic field | 512², 32 | 20.164 | 2.325 | GPU | 0.005 | 100% |
| Dynamic field | 192², 24 | 2.114 | 1.306 | GPU | 0.003 | 100% |
| Dandelion | 256², 24 | 6.201 | 2.344 | GPU | 0.559 | 99.834% |
| Clock, six frames | 96², 12 | 2.305 | 2.706 | CPU | 0.296 | 99.964% |
| Bubble | 64², 8 | 0.071 | 0.826 | CPU | 0.009 | 100% |

The 512² field had an **8.67×** render-time ratio. The fresh CLI processes
took 22.42 s and 3.49 s respectively, and calibration itself took 94.23 s.
The clock's single cold replays reversed the warm ranking (4.79 s CPU,
3.51 s GPU). Choose a profile for repeated work, not to save time on a
one-off command. Unprofiled `auto` used the GPU for the 512² field and CPU
for the bubble; both PNGs matched the corresponding explicit device.

On the previous shader, automatic routing rejected the dandelion despite
the lower GPU time: only 84.688% of channels were within two and RMSE was
6.216. The clock also missed the image limits. Rounding at ray-generation,
intersection and scattering steps, including corrections near powers of
two, improved both with the same scenes and samples. The CPU reference
hashes did not change. The corrected dandelion still has a **98-level**
outlier at 256². A passing mean and threshold are not a maximum-error
guarantee. Other platforms may round differently.

#### Original shots on hardware

```sh
# First run originals.py and the quality.py command above.
python3 benchmarks/advance/full_gpu.py build/physical --shoot build/originals
python3 benchmarks/advance/full_gpu.py build/physical --reference build/budgets
```

[One T4 render per original](results/full-t4.json), 1080 × 1080, 192 fixed
samples per pixel. The CPU **images** here come from the AMD Milan run.
They are suitable for checking output, **not** a same-host speed ratio.
The worker and shader hashes attached to this first album come from the
calibration session, not individual image receipts. New `--shoot` runs
record both on each image and reject build changes during capture.

| Original | T4 seconds | RGB RMSE | Peak channel error |
| --- | ---: | ---: | ---: |
| Field | 24.749 | 0.014 | 5 |
| Lens | 25.039 | 0.024 | 6 |
| Wish | 86.050 | 0.209 | 31 |
| Tide | 94.077 | 0.047 | 13 |
| Bloom | 85.551 | 0.004 | 1 |

All five met the RGB limits; none matched the CPU byte for byte. At
least 99.91% of channels were within two on each shot. Keep the CPU path
and the same build for exact references.

#### Repeat on a second T4 allocation

A [second free Colab session](results/repeat-t4.json) used the same shader,
NVIDIA driver, Dawn version and two-vCPU Xeon class, but a fresh Studio
worker built with GCC 13.3 for x86-64-v3 (AVX2). This is a replication,
**not** a controlled benchmark of AVX2 versus SSE2 or a second GPU model.
No `-march=native` build was used in either session. Repeat the 512² field
and 256² dandelion commands above, with three pairs per case:

| Scene | CPU median (s) | T4 median (s) | CPU / T4 | Profile |
| --- | ---: | ---: | ---: | --- |
| Field, 32 spp | 20.804 | 2.393 | 8.69× | GPU |
| Dandelion, 24 spp | 5.727 | 2.345 | 2.44× | GPU |

The four replay PNG hashes (two devices × two scenes) matched the
corresponding files from the first allocation. Running
`node tests/trajectory.mjs` with the physical adapter passed all 390
boundary inputs. The five original scenes were also re-rendered, with
per-shot shader and worker hashes. All five 1080² PNGs matched the
first **T4** shots byte for byte (not the CPU references). Single render
times in seconds: Field 24.470, Lens 23.730, Wish 88.704, Tide 95.009 and
Bloom 88.065. This checks replay on the same class of device and software
stack, not determinism across vendors.

#### Transfer and interleaving

[Routing and paging records](results/routing-t4.json) include two simple
one-bounce, one-sample box tests using `tests/check_large_photo.py` with
`--guided` and the default 64 MiB device page limit. At 4096² and 8192² the
T4 read back 13 and 49 pages. Respectively 6 of 50,331,648 and 9 of
201,326,592 RGB channels differed by more than two; peak errors were 202
and 119. These measure the transfer path, **not** production scene speed.

```sh
# Use the clock recipes made by hardware.py. Independent frames, no history.
python3 studio/farm.py run build/t4-clock/scene.json --photo build/t4-clock/photo.json \
  --width 144 --spp 12 --fps 8 --start 0 --end 1 --slices 3 --shutter .5 \
  --devices cpu gpu --workers 1 --out build/mixed
```

The eight frames alternated four per device. Each matched the PNG from a
full `./prisma animate` run of the same settings on its own device. End to
end, one CPU-only sequence took 9.03 s, interleaving took 8.23 s and GPU
alone took 5.18 s. The CPU lane in the mixed run had one worker. This is
not automatic load balancing or a guarantee that mixing devices is faster.

### Software WebGPU vs the CPU image

[Small-image test](results/software.jsonl): 64 × 64 with 4 and 32 spp
using the recipes from `originals.py`. These numbers apply to the Vulkan
**SwiftShader** software adapter only. No GPU acceleration was measured.

| Scene | RMSE at 4 spp | RMSE at 32 spp | Channels within two, 32 spp |
| --- | ---: | ---: | ---: |
| Lens | 0.000 | 0.009 | 100% |
| Wish | 0.018 | 0.306 | 99.93% |
| Bloom | 0.016 | 0.020 | 100% |
| Tide | 0.020 | 0.016 | 100% |
| Field | 0.058 | 0.035 | 100% |

All ten pairs met the *image* thresholds for calibration (not exact
identity). [Before the angular correction](results/software-before.jsonl),
Wish missed both budgets. Four samples exceeded the RMSE limit of 1 and
32 samples fell short of 99.5% of channels within two. Secondary rays near
filaments are sensitive to small changes in direction. A compensated
angle reduction in the WGSL sampling code improved agreement without
removing any filaments or reducing depth. [Three extra runs](results/software-wish.jsonl)
at 96 square also passed; the largest RMSE was 0.418. Reproduce with:

```sh
python3 benchmarks/advance/devices.py build/more --cases Wish --width 96 --spp 8 16 48 --allow-software
```

These are separate sample budgets. They do not validate every pixel at
full size, predict other drivers or qualify software for a hardware profile.
Keep CPU for strict reference images.

### Compare the same art and animation on two devices

```sh
python3 benchmarks/advance/devices.py build/still-controls --studies --require-agreement
python3 benchmarks/advance/devices.py build/detail --studies --cases wish field bubble dew clock pressure --width 352 --spp 32 --require-agreement
python3 benchmarks/advance/shutter.py build/shutter
python3 benchmarks/advance/shutter.py build/history-shutter --temporal
```

The first command builds the 13 Studio studies in memory at 64 square,
8 spp. The ray-traced strand macro and the complete dandelion are separate
cases. Mira is a different application. Use `--studies --cases wish` for
the new dandelion or `--cases Wish` for the original fixed control. You
may select several budgets with `--spp 4 32`. The original controls need
`build/originals`; the art studies do not.

The animation controls render the first second of a gear pair, a field,
a pressurized membrane and a seed flight. Each of six frames uses 12 spp,
a half-frame shutter and three slices. `--temporal` tests a second,
history-dependent path. The script compares the complete RGB8 images.
`delta_rmse` is the RMS difference between the two engines' changes since
the previous frame, in 8-bit channel levels. It is null on the first frame.
This catches transient disagreements but cannot detect flicker common to
both engines. Keep each command's output in a new folder.

All four commands require a hardware adapter by default. Pass
`--allow-software` for functional checks, never hardware performance.
`--require-agreement` keeps **all** observations and then fails if any
image misses the RGB8 tolerance. It never authorizes GPU routing; that
also needs the local calibration and timing checks.

The following tests used **Vulkan SwiftShader 5.0.0**, not a GPU. All 67
images met both RGB8 tolerances (RMSE ≤ 1, at least 99.5% of channels within
two). This is not a per-pixel guarantee. A single isolated channel differed
by as much as 37 levels in the shutter tests.

| Workload | Images | Max RMSE | Min share within two | Max change RMSE |
| --- | ---: | ---: | ---: | ---: |
| [64² stills](results/study-images.jsonl) | 13 | 0.405 | 99.919% | n/a |
| [352² stills, 32 spp](results/detail.jsonl) | 6 | 0.458 | 99.871% | n/a |
| [96² shutter](results/shutter-single.jsonl) | 24 | 0.297 | 99.913% | 0.301 |
| [96² shutter with history](results/shutter-temporal.jsonl) | 24 | 0.297 | 99.942% | 0.322 |

### Optional static translation check

```sh
mkdir -p build/naga
printf '%s\n' '{}' > build/naga/package.json
pnpm --dir build/naga add --save-exact --ignore-scripts naga-wasi-cli@0.1.0
python3 benchmarks/advance/translate.py build/naga/node_modules/.bin/naga build/shaders
```

[Translation record](results/translation.json). On Linux, Naga generated
MSL 2.4, HLSL and SPIR-V with compute entry points. The probe makes float
literals explicit in a separate WGSL copy for Naga's type inference. It
records both source hashes. It does not change the measured runtime
source, run the generated code or validate a native API, device or driver.
Neither the optional translator nor its output is needed by Prisma.

### Full-size paging check

```sh
export PRISMA_WEBGPU_PAGE_KIB=32768
export PRISMA_WEBGPU_TIMEOUT_SECONDS=1800
python3 tests/check_large_photo.py --width 4096 --guided --allow-software
python3 tests/check_large_photo.py --width 8192 --guided --allow-software
```

[The two final runs](results/large-images.json) exercised a box with a
single sample, a single bounce and guides. At 4096 square, 6 of 50,331,648
RGB8 channels differed by more than two from CPU. At 8192 square, it was
9 of 201,326,592. With 32 MiB pages the former took 25 pages, the latter
100 pages in four software-only bands. These are counts of **channels**
after CPU development, not pixels, and not a test of heavy production
scenes or memory use on a specific graphics card.

### Unmasked product images

[Two known, synthetic products](results/contours.json) were supplied as
RGB PNGs without a mask. The alignment is fixed. Fit from the PNG only;
the tool receives the original scene for **evaluation**, not for fitting.
These are development controls, not blind tests of real photographs.

| Product | Corner mask IoU | Studio contour IoU | 45° view IoU |
| --- | ---: | ---: | ---: |
| Perfume (rotation assumed) | 37.30% | 95.72% | 89.11% |
| Vase (elliptical loft) | 79.11% | 99.01% | 88.65% |

The first two columns use the original camera. The last compares
normalized silhouettes of the original and fitted geometry from a new
camera. It does not measure texture, material recovery, size or hidden
details. To run on another product with its own matching recipe:

```sh
python3 benchmarks/advance/contour.py bottle.png bottle.json build/contour --revolve
```
