# Render a whole scene from Blender

Prisma renders glTF, GLB and OBJ files as they are: textures, instances,
lights and the camera included. No conversion step, no size budget.

```sh
make build/studio
./prisma render room.glb --out out/room.png --width 1440
```

In Blender use **File > Export > glTF 2.0**. Turn on *Cameras* and *Punctual
Lights* under *Include* if you want them, and *GPU Instances* under *Scene
Graph* when objects are repeated many times. Leave *Compression* off and
images as *Automatic* (PNG and JPEG).

Without a `--photo` file the scene gets Photoreal, 64 samples per pixel (spp),
a clear sky and a sun. A sun in the file sets where that sky's light comes
from. Without a camera in the file, Prisma frames the whole model.

## Sun, sky and haze

Put the light in a [photo file](photoreal.md):

```json
{
  "sky": {"azimuth": 72, "elevation": 52},
  "haze": {"density": 0.02},
  "blue_noise": true,
  "tonemap": "agx",
  "ev": 1
}
```

| Key | Meaning |
| --- | --- |
| `sky` | `true` or an object. A physical clear sky and its sun, instead of `hdri`. |
| `sky.azimuth`, `sky.elevation` | Where the sun is, in degrees. Azimuth runs from +Z towards +X. A low sun turns orange by itself. |
| `sky.sun`, `sky.gain` | Strength of the sun alone, and of sun and sky together. Default 1. |
| `sky.size` | Width of the sun in degrees. Larger gives softer shadows. |
| `sky.haze` | Dust high in the air, 0 to 20. Whitens the horizon. |
| `haze.density` | Dust between the walls: extinction per metre. 0.02 shows light shafts in a 30 m passage. |
| `haze.forward` | −0.95 to 0.95. Higher glows around the sun. Default 0.4. |
| `haze.color` | Share of light that dust scatters instead of absorbing, per channel. |

`haze` fills the bounds of the scene plus a margin, so an open landscape has
clear air beyond its last object. It works with any lighting, also in scenes
made in Studio, and can double the time per sample.

## Change it without touching the file

A document can import a model and edit it by name. The path is relative to the
document.

```json
{
  "version": 1,
  "import": "room.glb",
  "materials": {"Bricks": {"color": [0.6, 0.3, 0.2], "metal": 0, "rough": 0.9}},
  "parts": {"plinth": {"shape": "box", "size": [400, 40, 400], "material": "Bricks"}},
  "camera": {"eye": [0, 1700, 6000], "target": [0, 1500, 0], "fov": 45}
}
```

`materials` replaces a material of the file or adds one. `parts` adds Studio
parts next to the model. One unit of the file is 1000 mm. `./prisma inspect
room.glb` lists names, bounds and `notes` in JSON.

The [editor](studio-editor.md) opens the same files, moves their parts and
renders them with textures.

## Large scenes

An object used many times is stored once. Beyond a million triangles, when
copies would dominate, Prisma keeps one ray index per shape and one for their
placement. Smaller scenes keep the previous single index and the same pixels.

What a scene costs is memory for its distinct triangles and textures. If the
system runs out, the error says so.

| Scene | Triangles drawn / stored | Load | Memory |
| --- | ---: | ---: | ---: |
| Passage, no instances | 838 thousand / 838 thousand | 2.1 to 2.6 s | 588 MB |
| Passage with plants, chains and planks | 29 million / 945 thousand | 0.9 to 2 s | about 800 MB |

Measured on 21 December 2026 with 4 CPU cores at small sizes. The second one
took about 10 minutes at 1440 × 1440, 48 spp and 8 bounces, with haze and Intel
Open Image Denoise, and peaked at 2 GB.

## What is drawn and what is not

Drawn: triangles, strips and fans; base colour, metal, roughness, normal and
emission maps; vertex colours; alpha mask and blend; texture transforms;
transmission, IOR, clearcoat and anisotropy factors; skins and morph targets in
their default pose; sun, point and spot lights; `EXT_mesh_gpu_instancing`; PNG
and JPEG images.

Left out, with a line in `notes`: Draco and meshopt compression, WebP and KTX2
images, points and lines, and animation. One damaged mesh or image does not
stop the rest. `./prisma export` writes Studio parts only, so it does not copy
an imported model into a new file.

Imported models default to CPU. For Photoreal you can also request
[`--device gpu` or `--device auto`](compute.md#studio-photoreal-on-webgpu).
The file reader and preparation still run on CPU. The flattened or instanced
scene packet must fit the adapter's storage binding; a GPU is not an
alternative to RAM for loading a large GLB. Inspect `notes` and `device`.
When calculating a measurement key or resuming a take, Studio also hashes
external buffers, textures and OBJ material files actually read.

`make check-scenes` verifies colours, transforms, instances, damaged files,
sun direction, light conservation in haze and its extinction.

## Large inputs

```sh
gzip -n -c room.glb > room.glb.gz
./prisma render room.glb.gz --width 512 --spp 16 --out out/compressed.png
```

A gzip wrapper is lossless. It does **not** enable Draco or meshopt. The
reader expands a GLB to a private temporary file in bounded chunks, checks
its declared length and gzip trailer and resolves external files beside the
original. Reserve disk for the uncompressed GLB. Studio recipes also accept
`.json.gz`. Use `"instancing":"always"` in a recipe to exercise shared
geometry even for smaller scenes.

On Linux set `PRISMA_SCRATCH_DIR` to an existing writable local directory
to let the OS page large mesh, BVH and texel buffers through private,
preallocated, unlinked files. Buffers below 256 KiB remain on the heap.
Each imported RGBA8 image with at least 65,536 texels and both sides at
least 32 texels is stored as 32×32 pages (4 KiB, zero padded at the edges).
After decoding, the worker flushes the tiles and drops their resident
mapping pages. CPU lookup faults them back on demand. GPU upload repacks
the exact unpadded raster. Disk-backed paging is not a RAM quota, mip
selection or sparse residency on the GPU. File cache, acceleration builds, Python, film and GPU packets
still need RAM. Disk failure is an error; leave space for both the build
and its final buffers. Benchmark a representative take before enabling it.
See the [limited-heap experiment](../benchmarks/advance/README.md#file-backed-geometry-under-a-private-allocation-limit).
While building a large acceleration tree the right branch may run inline
when the system cannot allocate another thread stack.
