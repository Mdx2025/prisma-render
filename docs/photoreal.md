# Photoreal · Studio CPU rendering

[Studio](studio.md) · [Espresso V2 and the Cycles control](../benchmarks/espresso/photo/README.md)

**Fast** is the default Studio renderer. Use it to frame a shot and try edits.
**Photoreal** is an opt-in CPU path tracer. Pass a second JSON file to
`--photo`; there is no need to convert the scene or recompile between takes.
It also works with your own Studio models.

From the repository root, with the same C++20 and Python toolchain as Studio:

```sh
make build/studio
s=benchmarks/espresso/espresso.json
p=benchmarks/espresso/photo
./prisma preview "$s" --width 512 --out out/fast.png
./prisma render "$s" --photo "$p/studio.json" --width 512 --spp 64 --out out/studio.png
./prisma render "$s" --photo "$p/control.json" --width 384 --spp 64 --out out/linear.exr
```

Use fresh output paths. The first command after compilation uses Fast. The
second and third use the same **original** scene; for the remodeled cup and
the three final takes use [takes.py](../benchmarks/espresso/photo/takes.py).

For a **different model**, try the [brass dial example](../README.md#build-your-own-scene).
Its `--photo examples/studio/tabletop.json` settings use two lights, the
bundled HDR panorama and a marble floor without assuming any material names.
For a neutral comparison, use `--photo benchmarks/espresso/photo/control.json`
or point `--photo` at a file containing `{}`. For the panorama alone, save:

```json
{
  "hdri": "benchmarks/espresso/photo/studio.hdr",
  "rotation": 43,
  "denoise": true
}
```

Only add a `textures` entry for a slot that exists in your model. The
Espresso-specific `studio.json` names six such slots; it isn't a universal preset.

## Live sessions

The `photo` key in a render/preview request is an object, not a filename.
An empty object chooses a neutral environment, one area light and a grey
floor. The camera still comes from the scene. Photoreal replaces the Fast
backdrop and lighting; it does not reuse the Fast contact-shadow heuristic.

```sh
./prisma live benchmarks/espresso/espresso.json <<'JSONL'
{"render":{"width":256,"spp":32,"photo":{"f_stop":8,"focus_mm":854,"ev":-0.3,"denoise":true},"out":"out/focus.png"}}
{"preview":{"width":256,"out":"out/edit.png"}}
JSONL
```

The second request returns to Fast. Photo settings are per render, not
stored in the model, GLB or OBJ. A material name always addresses a palette
slot, not a mesh index. Asset paths are relative to the **process working
directory**, including in settings files. Use local, trusted files. The
model and embedded GLB recipe cannot implicitly request asset reads.

## Settings

All distances below are in millimetres, angles in degrees, colors in linear RGB.

| Key | Meaning |
| --- | --- |
| `hdri` | Local latitude-longitude Radiance RGBE image, standard RLE, -Y +X, width 8–4096, height 1–2048. Not OpenEXR input. |
| `rotation`, `gain` | Panorama yaw about +Y and linear intensity multiplier. Defaults 0 and 1. Without an HDRI the world is 0.16 times gain. |
| `lights` | Up to 16 one-sided rectangles. Each has `pos`, `target`, `size` [width, height] and `radiance` [r, g, b]. With an HDRI an empty list means panorama only. |
| `floor`, `floor_radius`, `floor_rough` | Albedo, radius (0 disables the floor), roughness. Defaults [0.4,0.4,0.4], 10000, 0.55. The floor is at y = 0. |
| `marble`, `sweep` | Optional procedural stone or a continuous studio sweep. The latter takes `angle` (front direction from +Z), `start` (distance behind the origin) and `radius` (bend). With a sweep, floor_radius is half-width and front reach. |
| `focal_mm` | Overrides scene FOV using a 36 mm square film gate. Otherwise the focal length is inferred from the FOV. |
| `f_stop`, `focus_mm` | Thin lens with circular entrance pupil of diameter focal length / f-number. Default pinhole. Focus plane perpendicular to the optical axis, at the target unless overridden. |
| `ev` | Display exposure compensation in stops, −12 to 12. Independent of aperture. |
| `bounces` | 1–32 scattering events, default 7. Not Fast's `--depth`. |
| `denoise` | Optional three-scale variance filter guided by pinhole depth, normals and instance ID. Disabled by default. Display outputs only, above one sample. |
| `textures` | Object keyed by existing material name. Omit unused slots. |

For example, one local texture set:

```json
{
  "textures": {
    "walnut": {"pattern": "wood"},
    "brush": {
      "plane": "xz", "scale_mm": 90,
      "color": "maps/tint.ppm", "roughness": "maps/finish.ppm",
      "normal": "maps/detail.ppm", "height": "maps/height.ppm",
      "displacement_mm": 0.15
    }
  }
}
```

Maps are tiled bilinear binary P6 RGB8 files (255, LF after max value, no
comments), up to 4096 on either axis, 16 Mi texels combined. Color maps are
decoded from sRGB and multiplied by the base color. Roughness uses linear red.
Normal RGB encodes tangent-space XYZ in [0,1] (+green points up the image).
Local `xy`, `xz` (default) or `yz` coordinates project onto a square centered
at the local origin. Vertex displacement uses (linear red − 0.5) times
`displacement_mm` along the remaining positive local axis. It rebuilds a
private BVH, not the live model. There is no automatic subdivision: use a
dense mesh and a modest height to avoid folding it. The procedural patterns
are `plain`, `wood` (local Y grain), `brushed`, `glaze`, `foam` and `liquid`.
The last two are surface models, not fluid simulation. For glass, Studio's
IOR and absorption apply instead of opaque shading maps.

## What is integrated

At opaque hits the worker samples a diffuse and anisotropic GGX mixture,
as well as a uniform choice of area light and a luminance-weighted panorama
direction. A coarse index narrows the panorama CDF search without replacing
its probabilities. Blocked light samples skip the texture lookup. Multiple
importance sampling gives the light and BSDF estimators
complementary power weights. For the diffuse layer, a precomputed 33 × 33
table of GGX directional reflectance accounts for transmission through the
interface in both directions. The floor and paper sweep receive and occlude
the same paths as the geometry.
Specular interfaces use dielectric Fresnel splitting by random selection,
with RGB absorption along the transmitted segment. Indirect transport uses
a finite path budget and Russian roulette at opaque hits from the fourth
scattering step onward. Scrambled Sobol coordinates stratify the ten path dimensions
per bounce. Per-pixel sample order is independent of worker scheduling.

This is a bounded product renderer, not an unbiased reference integrator.
The shared integrator caps each sample at 10 per channel; high-energy paths
can lose intensity. The coating narrows the reflection lobe rather than
tracing a separate film. Glass tracks a single current medium, not a nested
stack. Small caustics and dial details behind glass can be noisy; the
filter can soften fine features and is not temporally stabilized. Vapor is
the existing primary-ray effect. PNG/PPM apply exposure, a fitted filmic
shoulder and sRGB. EXR skips exposure, filtering and tone mapping, but not
the sample cap. There is no Photoreal WebGPU path. Combining `--photo` with
`--webgpu` or `--depth` is rejected instead of silently reverting to Fast.
