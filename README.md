# Prisma Engine

**Model a 3D object in code, light it, and render a still or a sequence of frames.**

Prisma is an experimental C++20 rendering library for developers and AI coding agents.
You define the geometry, materials and motion in a program that runs offline
on the CPU. **Knot, Atelier and Studio** also have an experimental [WebGPU renderer](docs/compute.md).
The Node command requests Metal on macOS and Vulkan on Linux. The CPU library
needs neither Node nor a GPU.

| [Néctar · macro detail](benchmarks/nectar/README.md) | [Knot · model and animate](docs/knot.md) | [Coins · glass](benchmarks/lab01/README.md#coins) |
| :---: | :---: | :---: |
| [<img src="benchmarks/nectar/results/prisma.png" width="300" alt="Fine fibers along the edge of a raspberry">](benchmarks/nectar/results/prisma.png) | [<img src="docs/knot.webp" width="300" alt="A blue glazed trefoil rotating under fixed studio lights">](docs/knot.md) | [<img src="benchmarks/lab01/images/prisma-1.png" width="300" alt="Three tilted glass discs with narrow bands of color along their rims">](benchmarks/lab01/images/glass.png) |

Knot runs on the **core library**. Néctar and Coins are **research scenes** with
their own rendering code. Their specialized materials are not built-in presets.

## First render

You'll need Git, GNU Make and a C++20 compiler with thread support.
[Setup for Linux, macOS and Windows (WSL 2)](docs/setup.md).

```sh
git clone --branch dev https://github.com/Mdx2025/prisma-render.git
cd prisma-render
make build/knot
./build/knot 1 512 8 out/still
```

Open `out/still/knot.obj` in a 3D editor to inspect the **24,576 triangles**.
Open `out/still/frame-000.ppm` in a PPM viewer to see the glaze and reflections.
The OBJ contains geometry and normals, not the shader or lights.

The CPU examples select a worker count automatically. To cap Knot at four
workers, run `./build/knot 1 512 8 out/four 4`. For a quick **draft**, try
`./build/knot 1 256 2 out/draft`; that is a smaller workload, not a speed comparison.
In [six matched CPU tests](benchmarks/speed/README.md), end-to-end time fell by
12.7–31.8% with identical images and OBJ files. Those numbers are not GPU timings.

To render a turntable, change the frame count and use a new output directory:

```sh
./build/knot 48 320 4 out/spin
```

That's one full turn in 48 frames, or two seconds at 24 fps.
[Edit the model, change the finish and encode an MP4](docs/knot.md).

## Prisma Studio · edit without recompiling

| [Chrome · right view](benchmarks/espresso/hero.png) | [Green lacquer · left view](benchmarks/espresso/lacquer.png) |
| :---: | :---: |
| [![A chrome lever espresso machine, gauge, walnut handles and coffee cup](benchmarks/espresso/hero.png)](benchmarks/espresso/README.md) | [![The same geometry in green lacquer under warmer light](benchmarks/espresso/lacquer.png)](benchmarks/espresso/README.md) |

With Python 3.9+ and the same C++ toolchain, edit an actual product scene,
render it and export an animated GLB. No mesh editor or package install is
needed for these commands.

```sh
make build/studio
s=benchmarks/espresso/espresso.json
./prisma preview "$s" --out out/espresso.png
./prisma live "$s" < benchmarks/espresso/finish.jsonl
./prisma export out/espresso-lacquer.json --out out/lacquer.glb
```

[Lab 03 · Espresso](benchmarks/espresso/README.md) uses 150 solid instances,
16 materials and a plate with 91 through-bores. The alternative changes the
finishes, camera and light, **not** the geometry. Try the [JSONL editing
session, shape reference and agent commands](docs/studio.md).

### Photoreal · final CPU frames

| [Studio](benchmarks/espresso/photo/studio.png) | [Italian Morning](benchmarks/espresso/photo/morning.png) | [Macro](benchmarks/espresso/photo/macro.png) |
| :---: | :---: | :---: |
| [![Espresso against a neutral paper sweep](benchmarks/espresso/photo/studio.png)](benchmarks/espresso/photo/README.md) | [![Morning light across walnut, chrome and marble](benchmarks/espresso/photo/morning.png)](benchmarks/espresso/photo/README.md) | [![Espresso hitting the crema in a porcelain demitasse](benchmarks/espresso/photo/macro.png)](benchmarks/espresso/photo/README.md) |

Fast remains the default. For softer shadows, HDR reflections, textured
materials and lens blur, try [Photoreal](docs/photoreal.md) on the same model:

```sh
./prisma render benchmarks/espresso/espresso.json --photo benchmarks/espresso/photo/studio.json --width 512 --spp 64 --out out/photo.png
```

[Espresso V2](benchmarks/espresso/photo/README.md) includes three editable
takes and a separate CPU control against Cycles. More samples cost more time;
the speed numbers for Fast do not apply to these final frames.

## Try WebGPU

For a local comparison with no server, build a single HTML file using Node.js 24:

```sh
make build/gpu-scene build/knot build/atelier
node examples/compute/preview.mjs build/prisma.html
```

Open `build/prisma.html` in a WebGPU-capable browser. Choose a scene and
**Render with WebGPU**. Compare the result to the embedded CPU reference or
inspect the amplified difference. [Command-line benchmarks](docs/compute.md)
include process startup and file output; the browser experiment does not.

## Glass, liquid and metal

| [Amber · glass and liquid](benchmarks/atelier/README.md) | [Marine · same geometry](benchmarks/atelier/README.md) | [Alloy · reflected light](benchmarks/atelier/README.md) |
| :---: | :---: | :---: |
| ![Amber perfume in a thick glass bottle with a ribbed gold cap](benchmarks/atelier/images/amber.png) | ![Blue liquid and a silver cap at a different angle](benchmarks/atelier/images/marine.png) | ![Three rings reflecting each other against a dark blue studio](benchmarks/atelier/images/alloy.png) |

Atelier uses the public C++ headers. Try a material change without rebuilding:

```sh
make build/atelier
./build/atelier perfume out/amber --yaw 19
./build/atelier perfume out/blue --yaw 19 --marine 1
```

Compare the two `frame-000.ppm` files. The OBJ is identical; the liquid,
metal and studio colors change. [Lens and material guide](docs/optics.md)
· [CPU timings, image errors and a 96-frame turn](benchmarks/atelier/README.md).

## Build your own scene

| Goal | Start here |
| --- | --- |
| Draw your first triangle | [A minimal scene](docs/scenes.md) walks through vertices, faces, the camera and sampling. |
| Edit an assembly | [Studio](docs/studio.md) validates scenes, previews edits, measures frame time and exports GLB, OBJ, PNG or linear EXR. |
| Create a model | [Knot](examples/knot/scene.hpp) sweeps a circle along a curve, joins the seams and [exports OBJ](include/prisma/obj.hpp). |
| Light a product | [Berry POP](docs/berry-pop.md) uses area lights and a translucent gel material to render PNGs. |
| Animate an object | [Knot's turntable](docs/knot.md) rotates vertices and normals together while the lights stay still. |
| Check a change | [Tests and troubleshooting](docs/testing.md) covers geometry, image comparisons and repeatability. |

The [header-only core](include/prisma/) traces triangle meshes with orthographic
or perspective cameras. It does not include a visual modeler, a timeline or a text-to-3D model.
For example, ask an agent to narrow the tube in Knot without moving the camera,
then compare the first frame of each take.

## Néctar · one raspberry, two renderers

How long does it take to generate the geometry, assemble the scene and save a PNG?

| Blender Cycles · 31.045 s | Prisma Lab · 12.226 s |
| :---: | :---: |
| [![Cycles raspberry with a glossy upper rim and visible fibers](benchmarks/nectar/results/cycles.png)](benchmarks/nectar/results/cycles.png) | [![Prisma Lab raspberry with granular highlights and deep red shadows](benchmarks/nectar/results/prisma.png)](benchmarks/nectar/results/prisma.png) |

These are the **median runs out of three per renderer**. Both used the same
310,859 triangles, 1080 × 1080 pixels, 24 samples per pixel and four CPU threads
on the same AMD EPYC-Milan. The materials and lighting differ. This measures
two workflows, not speed at equal image quality.

[Reproduce Néctar](benchmarks/nectar/README.md) · [Inspect all six runs](benchmarks/nectar/results/benchmark.csv)

## More rendering tests

| [Mist · shadows](benchmarks/lab01/README.md#mist-and-flow) | [Flow · motion](benchmarks/lab01/README.md#mist-and-flow) | [Velvet · fibers](benchmarks/lab01/README.md#ruby-and-fibers) |
| :---: | :---: | :---: |
| <img src="benchmarks/lab01/images/prisma-2.png" width="300" alt="A dense cloud with a shadowed center"> | <img src="benchmarks/lab01/images/prisma-3.png" width="300" alt="A flowing sheet of fine particles"> | <img src="benchmarks/lab01/images/velvet.png" width="300" alt="Close-up of a raspberry covered in fine fibers"> |

[Lab 01](benchmarks/lab01/README.md) includes glass, two studies with 85,000 particles,
a [water simulation](benchmarks/lab01/README.md#water-impact) and a
[96-frame rendering exercise](benchmarks/lab01/README.md#run-the-studies).

## Where Prisma is heading

The goal is to create detailed models and cinematic animation from reusable scene
descriptions. The next tests should answer three questions: does the model
match its reference from multiple angles, do its materials hold up under new
lighting, and do those details stay stable in motion?

[Propose a scene or reproduce a benchmark](docs/challenges.md).
