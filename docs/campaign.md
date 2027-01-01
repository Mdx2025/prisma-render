# Product campaigns

Make a short product film without writing a custom renderer. A campaign has
one rigid object, a separately simulated textile sling, optional liquid,
a lighting rig and a shot list. Each frame is rendered from geometry. The
artwork is not a picture of the bottle, and a fold is not painted into the
label. This is an **opt-in CPU** pipeline, not a new default for
[Studio](studio.md), [Photoreal](photoreal.md) or [animate](animation.md).

| Ámbar · silk | Orbit · satin | Wave · organza |
| :---: | :---: | :---: |
| [![Fluted perfume landing in warm silk](../benchmarks/campaign/amber.png)](../examples/campaign/amber.json) | [![Silver print on blue ceramic](../benchmarks/campaign/orbit.png)](../examples/campaign/orbit.json) | [![Particles in backlit glass](../benchmarks/campaign/wave.png)](../examples/campaign/wave.json) |

Select a frame for its recipe. See [the measurements and replay
commands](../benchmarks/campaign/README.md) to compare weight, contact
and recovery. For a side-by-side comparison, [generate eight fabrics
and eight lighting variations](../benchmarks/campaign/README.md#change-one-setting-at-a-time)
of the same jar.

## First take

Use a little-endian machine, Python 3.9+, GNU Make and a C++20 compiler.
Run these commands from the repository root. Always choose a new or empty
output directory.

```sh
make build/campaign
./prisma campaign examples/campaign/wave.json --out out/wave-check \
  --frames 0,7,28,59 --inspect
```

Look at the four PNGs and open `out/wave-check/inspector.html` locally.
Select **Side**, **Contact** and **Lowest point**; hide the cloth and turn
on particles. Compare 0.5× and 1.5×. These are separate simulations, not
a displacement multiplier. For a faster mechanical check, replace
`--frames …` with `--simulate`. The report is still written.

| Start with | What to change first | Edit |
| --- | --- | --- |
| [Ámbar](../examples/campaign/amber.json) | Change the load or support damping; see how far the base falls against a fixed illuminated edge. | 118 frames of fluted glass, 146 of paper and type, 180 of contact, at 60 fps |
| [Orbit](../examples/campaign/orbit.json) | Change the silver print to gold or vary the localized breeze. The ceramic jar can rotate in contact. | 90 frames at 30 fps |
| [Wave](../examples/campaign/wave.json) | Change fill and viscosity, or compare `physical` with `cinematic` in the same camera. | 60 frames at 24 fps |

**Artwork.** Ámbar and Orbit use self-contained SVGs. Install the system
librsvg (2.46+) and Cairo shared libraries for SVG, e.g. `librsvg2-2` and
`libcairo2` on Debian. The CLI loads them via Python's `ctypes`; no Python
packages are required. PNG and scenes without artwork (Wave) do not
need these libraries. Copy the JSON **and its artwork** together when
making a variant. The [lettering credits](../THIRD_PARTY.md) travel with
the Ámbar example.

## Render, review, reproduce

```sh
./prisma campaign examples/campaign/amber.json --out out/amber \
  --width 1200 --height 1697 --samples 4 --refine 2 --inspect --progress
./prisma campaign examples/campaign/amber.json --out out/replay \
  --width 1200 --height 1697 --samples 4 --refine 2 --workers 3 \
  --frames 0,66,117,118,190,263,264,291,325,346,400,443 \
  --compare out/amber/report.json
```

- Omit `--frames` to render the whole film. Indices are zero-based, unique
  and sorted on input. Rendering only the last pose still solves the earlier
  motion. `--simulate` omits all beauty images. `--progress` uses stderr;
  stdout is JSON. Files are written once. An interrupted run can leave
  completed frames; use a fresh directory rather than mixing two runs.
- `--width` defaults to 600; `--height` defaults to the nearest integer
  preserving the 1200:1697 gate. Each dimension is 16–8192 pixels. Memory
  and time increase with pixel count. `--samples` (1–16, default 2) controls
  deterministic subpixel and shutter sampling; 1 is a centre sample.
  `--refine` (1–4, default 2) subdivides the rendered textile only. Changing
  `fabric.quality` changes the **simulation**. `--workers` is the CPU worker
  count (0 = automatic, up to 128); it is not a device selection.
- `frame-0000.png` etc. are display-referred RGB. The CLI does not require
  a codec. For example, to encode the Ámbar sequence with an optional
  local FFmpeg installation, pad the odd height by one row for 4:2:0:

```sh
ffmpeg -n -framerate 60 -i out/amber/frame-%04d.png \
  -vf 'pad=1200:1698:0:0,fillborders=bottom=1:mode=smear,scale=out_color_matrix=bt709,format=yuv420p' \
  -c:v libx264 -crf 13 -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
  -movflags +faststart out/amber.mp4
```

## Make a recipe

A campaign is its own JSON schema, not a Studio scene, GLB or lighting
file. Only `product.type` is required. Unknown keys are errors. Assets are
relative to the recipe, not the working directory. Units: millimetres,
seconds, kg, +Y up, degrees in JSON, radians in the C++ helpers.
Colours are `#RRGGBB`. For example, save this next to `amber.svg`:

```json
{
  "version": 1,
  "product": {
    "type": "bottle", "mass": 0.35, "material": "fluted_glass",
    "label": {"file": "amber.svg", "foil": "gold", "emboss": 0.25}
  },
  "fabric": {
    "material": "silk", "interaction": "two_way",
    "suspension": "elastic", "wind": "gentle"
  },
  "liquid": {"motion": "cinematic", "fill": 0.72},
  "lighting": {"preset": "luxury_perfume", "movement": "orbital"},
  "cinematic": {"shots": ["macro_glass", "macro_label", "low_angle_impact"]},
  "animation": {"duration": 6, "fps": 60}
}
```

### Bring a fitted Studio bottle

You do not have to trace a second outline. With a [Studio bottle
kit](parts-and-sessions.md#clear-bottle), pass the existing native
recipe instead of the photo:

```sh
./prisma campaign out/bottle/scene.json --from-bottle --out out/landing --frames 0,60,179
./prisma campaign out/landing/campaign.json --out out/review --simulate --inspect
```

The first command also accepts the JSON from `fit --mode bottle`. It
writes a standalone editable `campaign.json`, leaving the source alone.
It takes the exterior wall, cap seat and height, top wall gauge, IOR,
liquid height and tint from the fitted bottle. It bridges the cap step
over a small positive height and uses a straight bevel. The original
photo, UVs, internal wall geometry, studio camera and light are not
projected into the film. Add separate print artwork and **set the mass**:
0.35 kg is a starting assumption, not a measurement from a photograph.
The adapter expects the static, aligned four-node template. Use an
explicit campaign profile or closed OBJ for other objects.

### Product, glass and printing

- `product.type`: `bottle`, `jar`, `cylinder`, `sphere`, `box` or `mesh`.
  Set `height` (default 164.4), `radius` (half-width for boxes) and, on
  boxes, `depth`. Spheres derive radius from height. Revolved products
  accept a generated `bevel`, or a custom `profile` of [height, radius]
  pairs in strictly increasing height from 0 to the full height. The
  profile determines the radius. The `cap` is the fractional height
  above which the dark cap finish applies; 1 disables it.
- For `mesh`, supply `"mesh":"part.obj"`. Use a closed, triangulatable +Y
  up solid. Geometry is recentered in X/Z, seated at Y=0 and scaled to
  height; UVs, rigging, OBJ materials and textures are not imported here.
  The renderer uses the triangles. Contact uses a body-local signed grid
  with 80 cells on the longest axis. Features finer than a cell may vanish.
  Revolved solids use their actual meridian for contact instead. For a
  whole imported scene or native materials, see [Import](import.md).
- `material`: `fluted_glass`, `glass`, `ceramic`, `metal`, `matte`.
  `color` overrides the palette. `finish` accepts `ior` (default 1.52),
  `grooves` (integer, 144 by default for fluted glass), `depth` (rib
  strength), `wall` (mm), `variation`, `roughness`, `wear` and
  `absorption` (RGB attenuation weights). Ribs are filtered surface
  detail, not collider geometry. Wall tint, studio reflections, caustic
  highlights and depth blur are art-directed approximations; do not use
  this shader to predict a manufactured optical part.
- `label` is a file name or an object with `file` and optional `width`,
  `height`, `center` (height above base), `angle`, `planar` (box default),
  `stock` colour, `thickness`, `direct`, `foil` (`none`, `gold`, `silver`),
  signed `emboss` (−1 to 1; negative engraves) and `varnish` (0–1).
  Darkness and alpha mask the foil, relief and varnish. Direct print
  omits the paper. Paper fibre, thickness and relief are shading effects.
  Curved wrapping uses the product axis and nominal radius, not arbitrary UVs.
- Use a non-interlaced RGB/RGBA PNG up to 4096 pixels on either axis,
  or a self-contained SVG without a DTD (up to 16 MiB). Convert fonts
  to outlines to avoid machine-dependent substitution. SVG is rasterized
  once at `label.resolution` (long side, 64–4096, default 3072). Artwork
  is filtered with premultiplied mipmaps. Use the same aspect as the stock.

### Motion and suspension

The object and sling start in a pre-settled configuration. The textile has
free hems, pinned ends and constraints for stretch, shear and bending.
It advances at 180 Hz independently of the frame rate. The rails share a
vertical spring and damper. Simulated loads affect the cloth and receive
a reaction; the degree of freedom is explicit:

| `fabric.interaction` | What drives the object |
| --- | --- |
| `two_way` (default) | The sling and gravity determine vertical movement. A guide controls lateral drift and orientation. |
| `free` | Contact impulses and friction act on position and rotation. Off-centre contact can tip the load. |
| `kinematic` | The object follows a prescribed descent and pushes the fabric. Changing mass does **not** change its path. |

- `product.mass` is the total moving load (default 0.35 kg). Set the
  initial `axis`, `release_height`, `drift` and `twist`. The axis should
  point mostly up. `velocity` is [X,Y,Z] in mm/s; lateral components and
  `omega` (degrees/s) require `free`. Kinematic velocity is prescribed.
  Inertia uses a cylindrical estimate, not integration over an imported
  solid. The C++ `RigidBody` accepts a custom centre and principal moments.
- `fabric.material`: `silk`, `organza`, `velvet`, `satin`, `cotton`, `gauze`,
  `lycra` or `leather`. Each changes mechanical weight, stretch, bend,
  damping, wind response, density, fibres and sheen. Longitudinal strain
  affects transmission and highlights. These are artistic starting points,
  not measured textiles. Set `color` to override the palette.
- `fabric.quality` is 1–4. Level 1 uses 25 × 89 nodes, level 2 (default)
  uses 49 × 177. `angle` rotates the sling and its anchors around the
  product axis. Orbit uses −90° to move an opaque fold off the front label
  and 22 mm of slack so the light jar stays supported after landing.
  `passes` is the number of constraint sweeps per tick
  (default 10). Set `spread`, `mass` (base cloth kg scaled by material),
  `friction`, `drag`, `clearance` and optional `thickness` for approximate
  node separation. Contact is discrete, not continuous triangle collision.
  Fast objects, coarse grids, very stiff rails or extreme mass ratios can
  tunnel or become unstable. Check more than the final frame.
- `suspension` is `elastic` or `fixed`. Tune `slack`, `rail_mass`,
  `stiffness` and `damping`. `gravity` defaults to **220 mm/s²**, a
  slow-motion setting shared by the cloth, object and particle vessel.
  It is not Earth gravity. Changing it to 9810 requires retuning support
  stiffness, timing and damping. These are effective position-based
  dynamics (PBD), not engineering measurements.
- `wind` is `still`, `gentle`, `gust`, or an object with `amplitude`,
  `frequency` (rate multiplier), `decay`, and optional world-space
  `center` and `radius` for localized pressure. Radius 0 is global.

### Liquid

Glass supports `liquid.motion` = `off`, `cinematic` or `physical`.
Set `fill` and `viscosity` from 0 to 1. A zero fill disables the liquid.
The cinematic mode uses two damped waves driven by the body's acceleration
plus a tilt-dependent fill line. It has no particle mesh.

Physical mode confines particles to a moving cylindrical cavity with
`radius`, `height` and `resolution` (4–32 across the diameter; default 8).
Use dimensions inside the glass. The cavity is **not** inferred from a
neck or arbitrary OBJ. The solver includes centrifugal, Euler and Coriolis
terms and reconstructs the particle envelope before tracing it. Fill is
quantized to particle layers. This is neither CFD nor a spill model;
the fluid does not push the vessel back. Include its mass in `product.mass`.

### Direction and timing

- `animation` sets `duration` (seconds, up to 120), `fps` (1–180), `release`
  (seconds) and `shutter` (fraction of a frame, 0–1). Frame count is
  `round(duration * fps)`. By default release is 1/15 s before the first
  non-macro shot. Negative release starts the action before frame zero.
- `cinematic.shots` is an ordered list of names or objects. Use
  `{"type":"orbital","frames":90,"span":1.8,"azimuth":0}` for explicit
  timing and framing. Unspecified lengths take their share of the frames
  remaining at that position. For mixed durations, specify all lengths
  or leave only the final one open. The total must match the animation.
  The mechanical clock continues across cuts; shutter samples stay on
  their own side of each cut.
- Inserts `macro_glass`, `macro_label` and `macro_sweep` ride in product
  space and exclude the cloth. Full shots include `hero_reveal`, `orbital`,
  `low_angle` (also `low_angle_impact`), `dolly_in`, `rack_focus`,
  `speed_ramp`, `tracking`, `impact` and `fixed`. A speed ramp changes
  the camera, not gravity. The low angle keeps the camera fixed near the
  contact plane; `impact` places it at zero height. `tracking` follows a
  delayed base. `fixed` is centred at the target height.
- Shot controls: `azimuth`, `elevation`, `distance`, `span` (gate width),
  `target_x`, `target_y`, `eye_y`, `aperture`, `travel` and `ramp`. Full
  shot distances and targets use multiples of product height. Inserts
  adjust offsets and scale relative to their macro framing. Controls
  specific to a motion have no effect on a stationary camera.
  `cinematic.protect_label` optionally reduces foreground fabric over
  print in the beauty pass only. It does not alter the contacts.
- `lighting.preset`: `luxury_perfume`, `dark_premium`, `automotive`,
  `jewelry`, `cosmetics`, `soft_editorial`, `technology` or `golden_hour`.
  Source `movement`: `fixed`, `orbital`, `sweep`, `camera` or `backlight`.
  The light path restarts at each cut. Override `start` and `end` angles,
  `temperature` (1800–12000 K), `intensity`, `softness`, `fill`,
  `background`, `edge` and `edge_height`. The edge is a visual reference,
  not a second collider.

## Read the evidence

`report.json` (`prisma.campaign/1`) has a state for **every** frame:
base pose (origin and three basis vectors), vertical velocity, support
and contact counts, effective vertical reaction in N, spring extension,
mean and peak positive longitudinal strain (fractions), maximum sampled
node intrusion in mm, particle count, camera basis, projected bounds,
near depth and base position in image pixels. Drop is positive down from
release; recovery is the difference between maximum and final drop.

- `first_touch` is the first observed supporting node, including a graze.
  `contact` needs two consecutive supporting frames (or the last sample).
  `bottom` locates maximum drop. For guided products the support test
  looks under the central base; a free body may also rest on its side.
- `metrics.warnings` gives inclusive frame ranges for absent or lost
  support, penetration above 0.05 mm, peak strain over 30%, unusually
  large steps, camera crossing or clipping. Macro crops are intentional.
  These tests sample poses and nodes, not all possible intersections.
- Each rendered frame records an RGB SHA-256 and a mean from a 24 × 24
  luma grid. `temporal` summarizes adjacent rendered pairs within each
  shot. `image_jump` compares changes to the neighbourhood; `flicker`
  tests the second difference of mean luma. Gaps and cuts are never
  compared. No warnings is not a substitute for watching the result.
- `--compare` needs a matching frame count and fps. `same_inputs` checks
  compiled parameters, geometry, decoded art, gate and sampling, not
  paths, worker count or the frame subset. `same_motion` compares pose,
  velocity, mean strain and reaction. `comparison.images` compares only
  overlapping frames, before encoding. An empty overlap is not a pixel
  match. Pin compiler, architecture and artwork libraries for exact
  replays; do not assume cross-machine bit identity.
- `--inspect` adds `variants` and `inspector.html`. Use a recent browser
  with WebGL 2 and gzip `DecompressionStream`. The viewer uses quantized
  technical meshes, not the beauty shader. It skips held inserts and
  subsamples long films (about 480 post-release poses at most); event
  buttons choose the nearest stored pose. The report retains full-rate
  measurements. Toggle the body, cap, fabric, wire grid, contact or
  strain map, and particles in physical mode. Rotate, pan, zoom, scrub
  or play in slow motion. No HTTP server is needed for the downloaded file.

## Reuse outside the command line

- [Local editor](studio-editor.md): `make build/studio build/campaign`,
  then `python3 editor/server.py --port 8765`. Select **Product campaigns**.
  The editor supports the three examples and optional PNG artwork (8 MiB).
  The ZIP contains authored settings, not just a flattened preview. Unzip
  it and run `./prisma campaign path/to/scene.json --out out/my-take`.
  Preview uses a single sample and lower display tessellation; the mesh
  selected in the UI is also the one saved to the recipe.
- [MCP](agent-creation.md#connect-an-mcp-client): `./prisma mcp --campaign`
  enables `prisma_campaign`. Call `tools/list` for the same bounded editing
  controls. Neither client takes arbitrary asset paths. Use the trusted
  local CLI for other files, custom curves or a different shot list.
- C++: include only the headers you need. `prisma/contact.hpp` provides
  body-space projectors; `prisma/suspension.hpp` accepts your own open
  `Cloth`, `RigidBody` and projection, wind and pin callbacks.
  `prisma/textile.hpp` provides the sling builder, preset factors and
  two-sided shader. `prisma/slosh.hpp` has both `Meniscus` and `Vessel`.
  `prisma/cinematography.hpp` and `prisma/finishes.hpp` are independent
  lens, light, glass and artwork helpers. No brand assets are in the
  headers. See [executable examples](../tests/campaign.cpp) and
  [the worker](../studio/campaign/main.cpp) for composition.

Run `make check-campaign` for contact, torque, particle containment, optics,
malformed inputs, sparse replay, inspector decoding, the local adapter,
MCP and Ámbar's timing regression. The test can use a PNG stand-in for the
SVG so the mechanical checks also run on a bare CPU installation.
