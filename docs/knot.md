# Knot · from a curve to a turntable

[Prisma](../README.md) · [Setup](setup.md) · [C++ source](../examples/knot/main.cpp)

![A glazed trefoil rotates under fixed lights](knot.webp)

The model, lighting and motion in this example use only the public C++ headers.
The preview above is a reduced animation of 96 rendered frames at 640 × 640,
32 samples per pixel. Start smaller while editing.

## Render the model

Run from the repository root. Give each take a **new directory** so a shorter
take cannot pick up leftover frames from a longer one.

```sh
make build/knot
./build/knot 1 512 8 out/still
./build/knot 48 320 4 out/spin
```

The arguments are `FRAMES WIDTH SPP NEW_DIRECTORY [WORKERS]`. The example accepts 1–360
frames, 1–2048 pixels per side and 1–256 samples per pixel. The default is the
number of available logical CPUs (Linux affinity and visible cgroup v2 quotas where available,
otherwise the hardware concurrency hint, clamped to 1–128). Use an explicit
worker count for shared machines or when running several jobs. Append
`4` for the previous four-worker default. After the first pose, `Mesh::refit()`
updates triangle data and bounding boxes without re-sorting faces. Use
`build()` instead after changing topology. Doubling the width quadruples the pixel
count. Allow about 14 MiB for the 48 raw frames at 320 × 320, plus the OBJ.

- `knot.obj` is the unposed mesh, with one normal per vertex. The first rendered
  frame adds a tilt. Importing the OBJ alone will not reproduce the studio.
- `frame-000.ppm` through `frame-047.ppm` are binary RGB images in the spin
  directory. A still uses the same first pose. No video encoder runs in Prisma.

With FFmpeg installed, convert the still to PNG and encode the two-second spin:

```sh
ffmpeg -i out/still/frame-000.ppm out/still.png
ffmpeg -framerate 24 -i out/spin/frame-%03d.ppm -c:v libx264 -pix_fmt yuv420p -movflags +faststart out/spin.mp4
```

Use an even width for this encoding. To reproduce the longer take, run
`./build/knot 96 640 32 out/long` and use `out/long` instead of `out/spin` in
the input and output paths.

## WebGPU

The [optional WebGPU renderer](compute.md) traces the same trefoil on
a compute device. It shares [the model, pose and lights](../examples/knot/scene.hpp)
with the CPU example. It transforms rays into object space, so the mesh
and acceleration structure need only one upload per turn.

## Make one change at a time

1. **Shape.** In [knot()](../examples/knot/scene.hpp), set `radius` to `.40f`.
   The tube gets thinner but the centerline stays put. The model has 256 rings
   of 48 vertices each. Adjacent rings share edges, including the last and first.
2. **Finish.** In `glaze()`, increase `mat.rough` from `.19f` to `.38f`.
   Watch the reflected light panels soften. The gradient uses `v.local.y`,
   so the color follows the object rather than the screen.
3. **Motion.** The angle is `tau * i / frames`. Negate it to reverse the turn.
   The loop stops one step before 360° to avoid holding the first pose twice.
   Each frame starts from the original mesh, rotates positions and normals,
   then rebuilds the acceleration structure before tracing.

After each change, rebuild with `make build/knot` and render into a fresh folder.
For a coding agent, a useful first task is: *Make the tube thinner, keep the
lights and camera unchanged, and compare the same frame before and after.*

## Export another mesh

Include `<prisma/obj.hpp>` and call `prisma::writeObj(mesh, "model.obj");`
after adding faces. No `build()` is required for export. The destination's parent
must exist. The writer replaces the named file, writes all triangles and positions,
and includes normalized vertex normals only if the mesh supplies a complete set.
It does not export UVs, materials, rigs or animation. Empty meshes, invalid face
indices and non-finite positions are rejected before the file is opened.

[Check the mesh and sequence](testing.md#knot) · [Write a scene from scratch](scenes.md)
