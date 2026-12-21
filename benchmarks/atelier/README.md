# Atelier · glass, light and metal

[Prisma](../../README.md) · [Optics guide](../../docs/optics.md) · [C++ scene](main.cpp) · [Recorded data](results/)

What can we change without rebuilding the model? What is the cost of a preview?
Atelier renders three procedural models with the **public C++20 headers**.
There are no imported meshes, photographic textures, AI-generated frames,
denoisers or GPU calls in these CPU measurements. The optional [WebGPU
port](../../docs/compute.md) supports the same models with uniform sampling.

| Amber · 19° | Marine · −26° |
| :---: | :---: |
| [![Gold cap and amber liquid](images/amber.png)](images/amber.png) | [![Silver cap and blue liquid](images/marine.png)](images/marine.png) |

Both images above are synthetic renders at 1080 × 1080, 96 uniform
camera samples per pixel (spp). The bottle, cavity, meniscus and fluted cap
share the same **38,112 triangles**. Marine changes the fluid absorption,
cap finish and studio palette. The front print is a local-space material
mask, with an unprinted reverse. Neither view is a match to a real perfume.

## Run a take

From the repository root, with the [core tools](../../docs/setup.md):

```sh
make build/atelier
./build/atelier --help
./build/atelier perfume out/first --yaw 19
./build/atelier perfume out/relit --yaw 19 --light 35
./build/atelier perfume out/blue --yaw 19 --marine 1
./build/atelier alloy out/soft --rough 0.39
./build/atelier lens out/grid --adaptive 0
```

Use a **new directory** per take. The CLI writes `frame-000.ppm`, `times.csv`
and, unless disabled, `model.obj`. The OBJ has positions, triangles and normals,
not the procedural finish or lights. It is a scene assembly, not a single
watertight manufacturing solid. The intentionally open liquid surface ends
at the cavity. A one-frame preview defaults to 384 × 384 at up to 16 spp.

| Control | Range and meaning |
| --- | --- |
| `--width`, `--spp`, `--workers` | 16–2048 square pixels, 1–512 samples, 1–128 workers (automatic by default; pass 4 for the archived workload) |
| `--frames`, `--yaw` | 1–360 poses over a full turn; start angle −360° to 360°. The camera and studio rotate together. |
| `--light` | −180° to 180° rotation of the panels relative to the camera |
| `--rough` | 0.01–0.6 finish width for the metal study and cap; each metal responds differently |
| `--density`, `--marine` | Fluid absorption multiplier 0–4; switch the perfume palette with 1 |
| `--aperture` | 0–0.5 lens radius; 0 is pinhole |
| `--adaptive` | Contrast tolerance 0–1, default 0.12. Use 0 to disable early stops. |
| `--seed`, `--obj` | Unsigned 32-bit sample scramble, default 0. Skip geometry export with `--obj 0`. |

## Finish controls

| Polished · 0.07 | Satin · 0.39 | Relit · +35° |
| :---: | :---: | :---: |
| ![Crisp reflections](images/polish.png) | ![Broader reflection bands](images/satin.png) | ![Shifted light panels](images/light.png) |

These three images use 540 px and 48 uniform spp. In Alloy, inspect the
rose-colored reflection inside the upper ring. A wider finish spreads the
panel highlights and reduces the sharp secondary reflection. In the perfume
shot, compare the glass shoulder and label with Amber above. To reproduce
the lighting comparison at equal sampling, set `--width 540 --spp 48 --adaptive 0`
on **both** perfume takes. The second pair below uses 864 px and 640 px,
respectively, both at 64 uniform spp.

| Alloy · 64,512 triangles | Lens · 48,768 triangles |
| :---: | :---: |
| ![Three different metal finishes](images/alloy.png) | ![Inverted grid viewed through a glass ball](images/lens.png) |

Lens is a diagnostic, not an artistic target. The central grid reverses
through the sphere and bends toward the silhouette. Fine dark lines expose
sampling mistakes that are difficult to see on a smooth finish.

## Sampling benchmark

**Same renderer, same scene, different sampling.** These archived measurements
are from [f073445](https://github.com/Mdx2025/prisma-render/tree/f07344515cd99cd001a8ac2b4f629a60ac960b66/benchmarks/atelier).
For the subsequent CPU changes see the [same-output comparison](../speed/README.md).

Linux x86-64, AMD EPYC-Milan,
GCC 15.2, `-O3 -ffp-contract=off`, four CPU workers. One warm-up per mode
per case, then four pairs in alternating order (AB, BA, AB, BA). The median
render time includes the camera and lighting setup but excludes model
construction, BVH construction, file output and process startup. No OBJ
export during timing. Full wall times, sample counts, settings and source
hashes are in [stills.json](results/stills.json). These are observations on
shared hardware, not guaranteed speedups.

| Case, 256 × 256 | Uniform 32 spp | Adaptive ≤32 spp | Samples saved | PSNR, uniform / adaptive |
| --- | ---: | ---: | ---: | ---: |
| Amber | 1,481.4 ms | 1,177.1 ms | 54.2% | 37.817 / 37.805 dB |
| Marine, lens radius 0.12 | 1,785.7 ms | 1,426.9 ms | 51.0% | 34.015 / 34.007 dB |
| Alloy | 575.7 ms | 445.6 ms | 51.7% | 45.591 / 45.566 dB |
| Lens | 852.5 ms | 680.4 ms | 40.7% | 38.604 / 38.602 dB |

Each candidate uses seed 0. A uniform 192-spp render with a different
scramble (1835017) supplies the reference for that exact view. PSNR uses
8-bit display RGB, peak 255, over all pixels and channels; higher is closer.
MAE, p99, maximum absolute channel error and center crops are also recorded.
**This measures sampling convergence, not optical accuracy or realism.** A low
mean can hide a large local error: even uniform Amber has a worst channel
error of 170 against its reference.

The adaptive renderer first traces eight samples. It checks both within-pixel
range and differences between horizontal and vertical neighbors, relative
to local brightness with a 0.04 floor. Flagged pixels use the remaining
budget without resampling the pilot. Isolated highlights can still be missed.
The expensive edges keep their full budget, so fewer rays do not translate
one for one into less time.

**Columns, left to right:** 192-spp reference, 32-spp uniform, adaptive,
16× absolute difference between the last two candidates, clipped at 255.
Rows follow the timing table. Open the PNG at native size.

[![RGB sampling comparisons and amplified differences](images/sampling.png)](images/sampling.png)

### Do the highlights survive?

A separate [linear-light control](validation/linear.cpp) excludes the background
using a pinhole visibility ray through each pixel center. It compares both
32-spp modes against a new 512-spp reference (seed 8109743), before display
mapping but after the renderer's per-sample cap. The bright subset is the top
10% of **object** pixels by reference luminance, rounded up. It is not a
segmentation of individual specular paths.

| Adaptive RMSE / uniform RMSE | Object | Brightest 10% |
| --- | ---: | ---: |
| Amber | 1.00040 | 1.00006 |
| Marine | 1.00036 | 1.00030 |
| Alloy | 1.00356 | 1.00905 |
| Lens | 1.00144 | 1.00076 |

Lower is better. The adaptive version has slightly more error in all eight
regions; the largest relative increase is 0.91% in Alloy highlights. For a
final still use uniform sampling. [Raw errors and pixel counts](results/linear.csv).

```sh
mkdir -p build
g++ -std=c++20 -O3 -ffp-contract=off -Iinclude -pthread benchmarks/atelier/validation/linear.cpp -o build/linear
./build/linear
```

## Reproduce or audit

```sh
make check check-atelier
python3 benchmarks/atelier/report.py
python3 benchmarks/atelier/measure.py compare out/pairs
python3 benchmarks/atelier/proof.py out/pairs out/proof.png
python3 benchmarks/atelier/report.py out/pairs/stills.json
```

The first report reads the archive; the second reads fresh measurements.
Use Python 3.9+ with the standard library. The proof script checks RGB hashes
and recalculates image errors before writing the comparison. For new timings,
build in a fresh checkout with the recorded flags. Keep the CPU, workers,
view, image size, output and sample cap fixed across each pair.

## Iterating with an agent

Compile once. Run [seven short commands](iterations.txt) for changes in
lighting, density, palette, surface width and focus. No C++ edits are needed.
In this [seven-command run](results/edits.json) the median launch-to-exit
time was **516 ms** at 256 px, 12 spp maximum, OBJ disabled. This is one
observation per command, not a latency distribution for a single shot.

```sh
python3 benchmarks/atelier/iterations.py
# Optional: with tiktoken 0.12.0 installed, count the literal command strings.
python3 benchmarks/atelier/iterations.py --tokens
```

The replay script now appends `--workers 4` to keep the historical CPU budget.
The token count still measures the original literal lines in `iterations.txt`.
The commands used 24–32 tokens each (median 30; `o200k_base`, excluding
newlines). This counts **only the CLI text**, not reasoning, images, context,
tool results or a model's total bill. A useful edit test is to change just
`--density` and check that `model.obj` remains byte-identical.

## Motion

![96-pose perfume turn, reduced to 12 fps for the preview](images/turn.webp)

[Recorded timeline](results/spin.json) · 96 distinct 480 × 480 frames, 24 spp
maximum, four seconds at 24 fps. The preview above shows every other frame.
On this CPU run the render median was **2.223 s/frame** (p95 2.795 s);
launch to exit was 212.53 s including a single mesh build, OBJ and PPM writes,
excluding the separate controls and video encoding.

The return to the first pose (−341° on one worker versus 19° on four) was
byte-identical in RGB. Frame 95 is **not** a duplicate of frame 0. The
mean absolute channel change at the seam was 7.54, versus 7.76 before
and 7.98 after. Against independent 128-spp renders, frames 0, 24, 48,
72 and 95 measured 37.40–39.42 dB. These checks catch gaps and gross
jumps, not every temporal artifact.


```sh
python3 benchmarks/atelier/measure.py spin out/sequence
python3 benchmarks/atelier/report.py out/sequence/spin.json
ffmpeg -framerate 24 -i out/sequence/turn/frame-%03d.ppm -c:v libx264 -pix_fmt yuv420p -movflags +faststart out/turn.mp4
```

The spin keeps the mesh and BVH fixed and moves the camera and studio.
Reserve at least 160 MiB for the sequence, concatenated PPM stream, OBJ
and controls. No video encoder runs inside Prisma.

## Limits

The room, flags, contact shadow and light pool on the floor are analytic
studio approximations. Metal uses colored normal-incidence reflectance and
a softened view of the light panels. The ray budget is finite; this is not
full global illumination or a physical caustics solution. See [transport
limits](../../docs/optics.md#know-the-limits). The [real-object challenge](../../docs/challenges.md)
still needs dimensions and independent photographs from held-out viewpoints.
