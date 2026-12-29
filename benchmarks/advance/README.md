# Studio controls: speed, fidelity and scale

Run from the repository root. Use a fresh directory for each output. C++20,
Python 3.9+ and Make suffice for Studio. The matched renderer control also
needs Blender, the device tests need [Dawn](../../docs/compute.md), and the
scale test reads peak RSS on Linux. Nothing here needs a GPU to build the
native scenes.

The names are deliberate. **Field** (originals) is a static analytic surface;
**field** (studies) evolves a field over time. The two dandelions and the two
forests are also distinct. Do not time one and show another.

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
| Chocolate | 698 | 1,106 | 0.9998 |
| Raspberry | 1,033 | 1,707 | 0.9996 |
| Forest | 3,479 | 3,024 | 0.9997 |
| Dandelion | 1,762 | 2,914 | 0.9911 |
| Portrait | 1,050 | 1,477 | 0.9995 |

[512 × 512, 32 spp](results/neutral-512.json): five-run medians, Blender
5.2.3 LTS, AMD EPYC Milan, four threads each. Cycles was quicker in the
forest. [192 × 192, 16 spp](results/neutral-192.json) was a separate
three-repeat smoke test. Mask IoU is coverage inferred by distance from
the background, **not** a pixel or colour match. Each engine's last
measured frame is also compared with its own 128-sample reference; cross
RMSE compares the two references. The mask and error tests cannot establish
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
linear luminance differed by 0.093% between 48 and 256 spp at 640 square.
That is not a bound on per-pixel error or temporal flicker. `coherence.py`
compares 12 consecutive RGB8 frames with a matched high-sample sequence.
Its temporal diagnostic is the RMS of each change in the residual image,
not the difference between consecutive moving frames.

[Frame residuals](results/coherence.json) at 160 square and 16 spp vs
128 spp, two shutter slices. Median error in RGB8 units, smaller is better:

| Subject | Single | Reprojected | Residual change, single | Residual change, reprojected |
| --- | ---: | ---: | ---: | ---: |
| Clock | 10.19 | 9.94 | 13.80 | 13.26 |
| Seed flight | 18.94 | 17.73 | 26.08 | 24.34 |
| Field | 20.31 | 20.31 | 19.67 | 19.67 |

This is a small moving crop in time, not a flicker-free claim. The
deforming field sees almost no advantage, as there is no reliable rigid
correspondence. For the five-second flight, the camera tracks the tuft
of seed 50 and shifts its focal plane as the seed leaves the flower.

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
