# Lab 03 · Espresso

[Prisma Studio](../../docs/studio.md) · [Editable scene](espresso.json) · [Timing data](results.json) · [WebGPU controls](quality.jsonl)

Can an agent change an industrial assembly without writing triangles,
waiting for a compiler or building a separate glTF exporter? This is an
original lever-machine study, not a dimensional replica of a specific
product. Both images below come from the CPU renderer.

| Chrome · walnut | Lacquer · brushed aluminum |
| :---: | :---: |
| [![Chrome boiler, brass gauge and a walnut portafilter](hero.png)](hero.png) | [![Green lacquer with the water gauge visible](lacquer.png)](lacquer.png) |

**150 solid instances**, including the individual dial marks, share **88
local shapes**. There are 16 used materials and 55,626 instanced triangles
per pose. Transform-only groups do not count as solids. The [alternative
take](finish.jsonl) changes materials, light, background and camera. The
viewer build compares all indices, positions and normals of both exported
assemblies by name.

For the separate, opt-in path tracer see [Espresso V2](photo/README.md).
The original recipes, Fast images and timings on this page remain the baseline.

## Reproduce a take

Use a fresh output directory. From the repository root:

```sh
make build/studio
s=benchmarks/espresso/espresso.json
./prisma inspect "$s"
./prisma preview "$s" --out out/draft.png
./prisma live "$s" < benchmarks/espresso/finish.jsonl
./prisma render "$s" --width 1440 --spp 48 --workers 4 --out out/hero.png
./prisma render out/espresso-lacquer.json --width 1440 --spp 48 --workers 4 --out out/lacquer.png
./prisma export "$s" --out out/Espresso.glb
./prisma export "$s" --time 2.5 --out out/lever-down.obj
```

For the 2048 × 2048 stills use `--width 2048 --spp 64` and new output paths.
For a scene-linear image, replace the PNG suffix with `.exr`. A CPU preview
has a smaller default reflection budget than a final render. Use `--depth 1`
on both for a matched comparison to WebGPU.

## What exactly was measured?

[measure.py](measure.py) runs one persistent CLI process on the standard
scene. It times wall-clock round trips from writing a request through reading
the response. File work includes encoding and saving to a new path. Hashing,
compilation and the two warm-ups per series are **outside** the timer.
The single cold launch through the first scene build took **90.926 ms**.
It is not a distribution of cold starts.

| Operation | BVH | Runs | Median ms | p95 ms |
| --- | --- | ---: | ---: | ---: |
| Chrome roughness 0.095 ↔ 0.22 | Reuse | 20 | 1.140 | 1.462 |
| Boiler radius 53 ↔ 52 mm | Refit | 20 | 1.796 | 2.057 |
| Mechanism 0 ↔ 2.5 s | Refit | 20 | 1.872 | 2.117 |
| Tray rows 7 ↔ 6 | Rebuild | 20 | 18.349 | 20.981 |
| PNG 512² · 1 spp | Unchanged | 10 | 86.448 | 90.712 |
| PNG 512² · 4 spp | Unchanged | 10 | 265.097 | 280.337 |
| Animated GLB, editable source included | Unchanged | 10 | 9.624 | 10.221 |

Linux x86-64, AMD EPYC-Milan, GCC 15.2 with the default Makefile flags,
Python 3.12.14 and four rendering threads. Nearest-rank p95 with ten
samples is the maximum. The [archive](results.json) contains timings for
each request, worker-only timings for the edits, source hashes and output
hashes. Every saved result matched its other runs within the same series.
These are observations on one shared runner, not guaranteed service times
or a comparison with another renderer.

```sh
python3 benchmarks/espresso/measure.py build/new-run.json
python3 benchmarks/espresso/report.py build/new-run.json
```

## Geometry checks

The 117 × 63 × 1.8 mm tray has **13 × 7 through-bores** of radius 2.72 mm
at 9 mm pitch. The piece is one solid, not 91 dark discs on a plane.
`make check-studio` checks surface connectivity, positive volume, paired
oriented edges after welding exact positions and Euler characteristic **−180**. It tests five
vertical paths per opening and solid bridges in both directions on the
exported triangles. A deliberately covered opening must fail. Other checks
exercise live rollback, malformed input, reflected parts and a byte-identical
GLB → source → GLB round trip. The [longer edit check](../../tests/studio_edits.py)
compares the persistent worker to 24 independent poses after 120 edits
and 120 rejected transactions. [Optional booleans](../../docs/studio.md#booleans-optional)
have a separate [machined mount](bracket.json) and volume test.

## Offline viewer

Use Node.js 24 and pnpm in addition to the CPU tools:

```sh
pnpm --dir benchmarks/espresso install --frozen-lockfile --ignore-scripts
node benchmarks/espresso/package.mjs build/espresso
```

Open `build/espresso/Prisma-Espresso.html`. It contains both CPU stills,
two downloadable GLBs and a Three.js viewer. The Spanish controls switch
finish, isolate the tray, gauge, cup or lever, separate the assemblies,
scrub a four-second clip and toggle wireframe. Use the arrows to orbit and
+/− to zoom. No requests leave the page. Without WebGL 2 the stills and
downloads remain available.

The packager uses the Khronos validator, Three.js GLTFLoader and esbuild
only for this proof. It rejects validation errors and warnings and checks
the world bounds of each mesh at four times, including between keys.
The [optional Blender check](../../docs/testing.md#optional-blender-import)
[imported both GLBs in Blender 5.2.3 LTS](imports.jsonl). At 0, 3 and 4 s,
the largest absolute difference in any axis-aligned bound relative to the
native worker was below 0.00005 mm. This is a coordinate conversion check,
not an estimate of manufacturing precision.

The validator may report an informational unused tangent for directional
materials. The 3D
view uses Three.js lights and real-time approximations, **not** a live
Prisma CPU or WebGPU render. It does not bake wood grain into a texture.

## Motion

[![Lever pull, moving gauge, extraction and exploded view](motion.webp)](motion.webp)

[The shot script](motion.py) sends camera moves, times and group positions
to the public live interface. The 10-second edit includes a three-quarter
view, gauge close-up, extraction and an exploded view. The animated GLB
contains the mechanism, pointer and liquid level, not the camera edit or
the animated stream or plume. In the film the stream reaches the cup and
breaks before disassembly, the crema changes radius, and the macro shot
uses [a depth-limited vapor field](../../docs/studio.md#output-and-inspection).
These are directed effects, not a mechanical or fluid simulation.

```sh
python3 benchmarks/espresso/motion.py out/proof --proof --width 300 --spp 3
python3 benchmarks/espresso/motion.py out/sequence --width 1080 --spp 12
ffmpeg -framerate 24 -i out/sequence/frame-%03d.png -frames:v 240 -c:v libx264 -preset medium -crf 16 -pix_fmt yuv420p -movflags +faststart -an out/Espresso.mp4
```

The WebP preview above uses every second frame at 384 × 384 and 12 fps.
The proof samples every 12th frame. Each run creates a new directory and
a JSON Lines manifest of frame numbers, BVH modes, hashes and timings.
The [frame hashes](frames.sha256) refer to the **240 source PNGs**, not
to frames decoded from H.264 or WebP. From the root, compare a full take
with `(cd out/sequence && sha256sum -c ../../benchmarks/espresso/frames.sha256)`.
The 20 proof frames rendered on a second Linux worker matched their full-take
counterparts byte for byte. Compiler, math library and PNG compression
differences can change file hashes even when the images appear identical.

## CPU / WebGPU agreement

The [three controls](quality.jsonl) use the same geometry, camera,
128 × 128 pixels, 4 uniform spp and one reflected split. The RGB comparisons
use **Vulkan SwiftShader 5.0.0**, a software implementation.

| Pose | PSNR vs CPU | Mean absolute error (8-bit channel) |
| --- | ---: | ---: |
| Chrome 0 s | 49.0104 dB | 0.0927 |
| Chrome 2.5 s | 49.5494 dB | 0.0831 |
| Lacquer 0 s | 49.4715 dB | 0.0802 |

[Set up WebGPU](../../docs/compute.md#studio) and run
`python3 tests/studio_gpu.py --allow-software` on a software-only host.
The test also compares progressive 1-, 4- and 5-spp results against
independent draws, checks the vapor effect and rejects unrequested software adapters. This validates
a port, **not** hardware acceleration. No Apple Metal timings are claimed.
