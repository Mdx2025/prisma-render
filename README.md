# Prisma Engine

**Create 3D models in code. Render photorealistic stills and animate scenes
on the CPU. No GPU required.**

Prisma is an experimental C++20 renderer for developers and AI coding agents.
Edit a JSON scene without recompiling. Use **Fast** for quick previews
or **Photoreal** for stills and animation with multi-bounce lighting and HDR reflections.

| Italian Morning | Studio | Macro |
| :---: | :---: | :---: |
| [![Chrome lever machine, walnut tamper and two cups on marble](benchmarks/espresso/photo/morning.png)](benchmarks/espresso/photo/morning.png) | [![Lever machine against a seamless grey backdrop](benchmarks/espresso/photo/studio.png)](benchmarks/espresso/photo/studio.png) | [![Espresso pouring into a porcelain cup, with bubbles in the crema](benchmarks/espresso/photo/macro.png)](benchmarks/espresso/photo/macro.png) |

[**Espresso V2**](benchmarks/espresso/photo/README.md) · [Photoreal](docs/photoreal.md) previews at
512 × 512 and 96 samples per pixel. The repo includes the model generator,
HDR panorama, materials, lights and camera settings for all three shots.
Italian Morning has 418 parts and 19 material slots.

In a [separate CPU comparison](#cpu-benchmarks) at 1024 × 1024, Prisma took
**33.54 s** at 128 samples per pixel vs. **36.97 s** for Blender Cycles at 64.
At 384 × 384, Cycles finished first.

[Start](#render-espresso-v2) · [Your scene](#build-your-own-scene) · [Benchmarks](#cpu-benchmarks) · [Changelog](CHANGELOG.md)

<p align="center">
  <a href="benchmarks/espresso/photo/README.md#espresso-v2-in-motion"><img src="benchmarks/espresso/photo/film.webp" width="640" alt="Espresso V2 in window light, the pressure needle rising and coffee pouring into the cup"></a>
</p>

<p align="center">
  <a href="benchmarks/espresso/photo/README.md#espresso-v2-in-motion"><strong>Espresso V2 in motion</strong></a> · Photoreal CPU<br>
  6 seconds · 24 fps · 960 × 960 preview
</p>

## CPU benchmarks

**Espresso V2 vs. Blender Cycles · 1024 × 1024.** Both engines used the same
model, camera and two area lights, not the gallery lighting. Times are medians
of three runs after warm-up on three AMD EPYC-Milan CPU threads.

| Renderer | Time (s) | RGB error ↓ |
| :--- | ---: | ---: |
| Prisma Photoreal · 64 spp | 17.59 | 3.057 |
| Prisma Photoreal · 128 spp | 33.54 | 2.418 |
| Blender Cycles · 64 spp | 36.97 | 2.577 |

At 64 samples per pixel (spp), Prisma finished sooner but had more error.
At 128 spp, Prisma took **9.3% less time** than Cycles at 64 spp and came
closer to the reference. At 384 × 384, the same comparison took
6.62 s for Prisma and 5.22 s for Cycles.

RGB error is the mean absolute difference from a 512-spp Cycles reference
on a 0–255 display scale. It measures agreement with Cycles, not realism.

[Compare images and settings](benchmarks/espresso/photo/README.md#cpu-control) · [Raw 1024 px results](benchmarks/espresso/photo/results-1024.json) · [Recalculate the metrics](docs/testing.md#photoreal)

**Animation · [Knot](docs/knot.md).** On four CPU threads, Prisma generated
the model, exported the OBJ and wrote **48 frames in 5.41 s** (320 × 320,
4 spp). This [separate benchmark](benchmarks/speed/README.md) excludes video encoding.

For a faster preview workflow, see the [original Espresso animation in Fast](benchmarks/espresso/README.md#motion).

## Render Espresso V2

You need Git, GNU Make, a C++20 compiler with thread support, Python 3.9+
and a little-endian CPU.
No GPU, Blender, Node.js or third-party Python packages are needed for these shots.
[Setup for Linux, macOS and Windows (WSL 2)](docs/setup.md).

Run from the repository root after cloning. Use a new directory for each
run of `takes.py` and fresh filenames for individual exports.

```sh
git clone https://github.com/Mdx2025/prisma-render.git
cd prisma-render
make build/studio
python3 benchmarks/espresso/photo/takes.py out/espresso --width 512 --spp 96
```

Open `out/espresso/` to find `morning.png`, `studio.png` and `macro.png`.
For **Italian Morning at 2048 × 2048** and 256 samples per pixel, run:

```sh
python3 benchmarks/espresso/photo/takes.py out/final --width 2048 --spp 256 --shots morning
```

The full-size images are generated locally. To verify just this shot on Linux,
compare `sha256sum out/final/morning.png` to the `morning.png` entry in
[finals.sha256](benchmarks/espresso/photo/finals.sha256). The
[reproduction notes](benchmarks/espresso/photo/README.md#make-and-edit-a-take)
explain why the exact bytes can vary across systems.

## Edit in Prisma Studio without recompiling

The [quick start](#render-espresso-v2) writes two JSON files per shot.
In `out/espresso/`, `studio.json` describes
the model and camera, while `studio-photo.json` sets the lighting, lens and
surface textures. Try making the walnut handles less glossy:

```sh
./prisma set out/espresso/studio.json materials.walnut.rough 0.45 --out out/wood.json
./prisma preview out/wood.json --out out/draft.png
./prisma render out/wood.json --photo out/espresso/studio-photo.json \
  --width 512 --spp 64 --out out/wood.png
./prisma export out/wood.json --out out/wood.glb
```

- **Fast** is the default renderer. Use it for framing and quick edits. Keep the worker
  running with [`prisma live` and JSONL](docs/studio.md#keep-a-worker-alive).
- **[Photoreal](docs/photoreal.md)** is the optional CPU path tracer. Pass
  `--photo` for multi-bounce lighting, HDR reflections, soft shadows, material
  maps and depth of field. Save a PNG or a linear OpenEXR.
- **Animated GLB** carries geometry, basic PBR materials and mechanical motion,
  not the photographic lighting or procedural textures. Keep both JSON files
  and their assets to reproduce the look. [Export formats](docs/studio.md#output-and-inspection)

Inspect exported GLBs in real time with the [Three.js viewer](benchmarks/espresso/README.md#offline-viewer).
It uses its own lighting, not Prisma's offline path tracer.

[Compare Fast and Photoreal on identical geometry](benchmarks/espresso/photo/README.md#same-geometry-two-render-modes)
· [Original Espresso and live editing example](benchmarks/espresso/README.md)

## Build your own scene

**Does Photoreal work on other objects?** Yes. You supply the geometry and
materials. The 91 holes in Espresso's drip tray are real openings in the
mesh. Even the stream of coffee and the bubbles are modeled surfaces.

The [brass dial](examples/studio/dial.json) uses simple shapes and a circular
array of 120 ribs. Both images use the same geometry, camera and 128 samples
per pixel. Look at how the grip reflects in the lacquer.

| Fast · default | Photoreal · tabletop lighting |
| :---: | :---: |
| [![Brass dial in the default Fast studio](examples/studio/dial-fast.png)](examples/studio/dial-fast.png) | [![Brass dial and green lacquer on marble in Photoreal](examples/studio/dial.png)](examples/studio/dial.png) |

```sh
make build/studio
s=examples/studio/dial.json
./prisma render "$s" --width 512 --spp 128 --out out/dial-fast.png
./prisma render "$s" --photo examples/studio/tabletop.json \
  --width 512 --spp 128 --out out/dial.png
```

**To light your own Studio model**, substitute its path for the dial JSON
and choose new output filenames. [Tabletop](examples/studio/tabletop.json)
uses the bundled HDR panorama, two area lights and a marble surface.
It works with any material names. The [Espresso preset](benchmarks/espresso/photo/studio.json)
expects six specific names. [Adjust the lights and focus](docs/photoreal.md)
to suit your object's size.

- **Studio JSON:** start with [six parts](docs/studio.md#a-six-part-model)
  or [turn the dial](docs/studio.md#turn-the-dial). Combine [primitives, lathed profiles, sweeps and arrays](docs/studio.md#shape-reference)
  or use [optional boolean operations (CSG)](docs/studio.md#booleans-optional).
- **C++:** [draw your first triangle](docs/scenes.md) with the
  [header-only library](include/prisma/). No Python required.

Prisma has no visual modeler or built-in text-to-3D model.

## More examples

| [Knot · animation](docs/knot.md) | [Atelier · glass and liquid](benchmarks/atelier/README.md) | [Atelier · metal](docs/optics.md) |
| :---: | :---: | :---: |
| ![Blue glazed trefoil rotating under fixed lights](docs/knot.webp) | ![Amber perfume inside a thick glass bottle](benchmarks/atelier/images/amber.png) | ![Three rings reflecting one another](benchmarks/atelier/images/alloy.png) |

- **[Knot](docs/knot.md)** uses C++ alone. Run `make build/knot`, then
  `./build/knot 48 320 4 out/spin` for an OBJ and 48 frames (one turn in two seconds at 24 fps).
- **[Atelier](benchmarks/atelier/README.md)** changes the glass, liquid and
  lighting without changing the bottle geometry.
- **[Berry POP](docs/berry-pop.md)** pairs procedural fruit with a translucent
  gel material. [Install the example tools](docs/setup.md#optional-example-tools)
  to run `make demo` or open the [interactive viewer](docs/viewer.md).
- **[Experimental WebGPU](docs/compute.md)** supports Knot, Atelier and Studio.
  [Compare the browser output with CPU references](docs/compute.md#render-in-a-browser).
  WebGPU does not run Photoreal.

[Six Knot and Atelier workloads](benchmarks/speed/README.md) took 12.7–31.8%
less time than the previous Prisma CPU implementation. All 53 images and six
OBJ files matched byte for byte. [Tests and troubleshooting](docs/testing.md)

## Research scenes

| [Néctar · fibers](benchmarks/nectar/README.md) | [Coins · glass](benchmarks/lab01/README.md#coins) | [Flow · particles](benchmarks/lab01/README.md#mist-and-flow) |
| :---: | :---: | :---: |
| ![Fine fibers on a raspberry](benchmarks/nectar/results/prisma.png) | ![Three tilted glass discs](benchmarks/lab01/images/prisma-1.png) | ![A flowing sheet of particles](benchmarks/lab01/images/prisma-3.png) |

These experiments use their own rendering code, not Studio presets.
[Néctar](benchmarks/nectar/README.md) compares complete raspberry workflows
with different lighting and materials. [Lab 01](benchmarks/lab01/README.md)
explores glass, shadows, fibers, particles and [water impact](benchmarks/lab01/README.md#water-impact).

[Propose a scene or reproduce a benchmark](docs/challenges.md).
