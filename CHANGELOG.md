# Changelog

## Unreleased

- Add [GPU process reuse](docs/compute.md#reuse-a-gpu-for-live-edits)
  for explicit Photoreal renders in JSONL and MCP sessions. Retry once only
  after a confirmed device loss before submission. Add [optional AVX2
  denoising and mixed GCC training](docs/setup.md#optional-studio-builds).
- Add [Product campaigns](docs/campaign.md), an opt-in CPU renderer for
  product films. Couple one rigid load to an elastic sling, animate a
  meniscus or confined particles, and combine glass, textile, foil and
  printed finishes with timed cameras and light paths. Include three
  editable examples, an offline WebGL inspector with independent mass
  simulations, motion and image diagnostics, replay comparison, local
  editor controls and an opt-in `prisma_campaign` MCP tool. Adapt
  a fitted Studio bottle to an editable film with `--from-bottle`.
  [Generate a swatch book](benchmarks/campaign/README.md#change-one-setting-at-a-time)
  with separate textile and lighting series and a shared control.
- Add opt-in [product parts](docs/parts-and-sessions.md): fit a hollow
  bottle, liquid and cap from one studio view, edit the height without
  moving the seat, or supply a measured depth or side view for a carton.
  Include container and visible-handle mug templates. Keep the generic
  fit as the default. Expose local, revision-checked edits and undo over
  JSON lines and MCP. Read a page of dimensions and finishes without
  copying large arrays. Fit a front photo locally in the editor, optionally
  mark the cap and liquid lines, adjust a piece, then undo or export.
  Report manually supplied rows separately from detected edges. Keep
  the liquid below the stopper and within the curved wall of the
  exported mesh, even when the two parts use different polygon counts.
- Add rectangular Studio cameras, stills, animation, calibration and
  frame lanes. Support a per-pose adaptive shutter, primary-ray lighting
  panel visibility, stage profiles, batched WebGPU submissions and an
  optional [resident film](docs/compute.md#resident-film). Match the CPU
  distance bound when the glass and floor meet. Offer opt-in
  [vertex motion](docs/animation.md) for cloth, membranes
  and magnetic surfaces. Keep CPU and
  square dimensions as CLI defaults. Frame and download a native HD or
  Full HD PNG in the [editor](docs/studio-editor.md).
- Add a finite liquid inlet and mesh volume control, CPU grid transport,
  a stylized emissive plume and a [procedural face](docs/portrait.md#sol-a-separate-procedural-control)
  with a tracked blink. See [measured limits](benchmarks/next/README.md).

- Extend Studio Photoreal to imported WebGPU scenes and multi-slice animation.
  Add paged readback, hardware calibration for stills and sequences,
  explicit CPU recovery, optional temporal filtering, resumable CPU takes
  and independent frame lanes. Include explicitly configured OIDN
  libraries in the CPU take and calibration keys.
- Reduce rounding differences on thin geometry in the WebGPU shader.
  Report optional per-card memory snapshots in `prisma devices` and record
  [hardware and software checks](benchmarks/advance/README.md#device-checks).
  A physical T4 passed the image limits on all five original 1080² frames;
  use the same CPU build if you need byte identity.
- Add opt-in dielectric transport, local haze, microdisplacement, refracted
  light proposals and edge-aware adaptive sampling. Keep CPU as the default.
- Add three-view fitting, opt-in studio contours and the `product` kit command,
  interrupted-write recovery, editable dynamics, pressure and viscosity
  controls, involute gears, LOD helpers, compressed
  recipes and GLBs, and optional file-backed scene storage. Dense spheres
  and tori now use their own rings above the editable profile limit.
  [Reproduce the studies](benchmarks/advance/README.md).

- 2026-12-28 · Convert quantized and unlit glTF files to GLB again. Unknown required
  extensions and missing texture coordinates now give a warning instead of an error.
- 2026-12-22 · `"smooth": true` now draws a curve through the points of a `lathe`
  instead of only blending its shading, and works on `sweep`. Sharp corners stay
  sharp. Redraw the Photoreal `wood` pattern with growth rings, fibres and pores,
  add `scale_mm` to it, and make the `walnut` preset less orange. Scenes that use
  any of these look different from earlier versions.
- 2026-12-22 · Extend CPU, GPU and Auto selection to Studio previews, the
  Photoreal editor, Python and MCP. Add `prisma devices`, device-aware
  benchmarks and [matched render comparisons](benchmarks/device/README.md).
  Reduce direction error in WebGPU sampling: the existing 72 px Espresso
  control on SwiftShader went from 2.201 to 0.160 RGB RMSE, without changing
  the CPU reference or the 1.5 limit. Keep the Dawn instance alive until the
  persistent device is destroyed. No physical GPU speedup inferred.

- 2026-12-21 · Render whole glTF, GLB and OBJ scenes with `./prisma render room.glb`:
  textures, instances, lights and camera, [straight from Blender](docs/import.md).
  Repeated objects are stored once and the size budgets are gone. Damaged or
  unsupported parts are named in `notes` instead of stopping the scene. The editor
  uses the same importer, keeps the real size and accepts uploads of any size.
- 2026-12-21 · Add `sky` and `haze` to Photoreal: a physical clear sky with its sun
  and dust that shows light shafts. Scenes without them render byte for byte as before.
- Build and review native CPU scenes from Python, JSON, CLI or local MCP tools.
  [Create, fit and measure](docs/agent-creation.md) with lofts, silhouette hulls,
  sculpt brushes, articulated figures, cloth, liquid, procedural surface finishes
  and optional cloth morph targets in GLB. Add eight reproducible CPU studies.
- Open a study in the [editor](docs/studio-editor.md), preview motion and
  orbit on a CPU without WebGL or WebGPU, save the Photoreal PNG and export
  a native scene or GLB. Release old simulation meshes as the timeline moves.
- 2026-12-21 · Add opt-in [textured GLB export and relocatable lighting kits](docs/portable-assets.md). Keep occlusion, secondary UVs and punctual lights in glTF round trips. Keep the Node WebGPU instance alive until teardown, and fix the editor check on macOS. Contributed by Michael Giraldo.

- 2026-12-21 · Add a [product guide](docs/create-a-product.md) for coding agents, a pepper mill example and `studio/views.py`, which frames a scene from four sides and writes matching light files.

- 2026-12-21 · License Prisma under [Apache 2.0](LICENSE) and credit the [bundled third-party assets](THIRD_PARTY.md).

- Trace rays through an eight-wide BVH on x86-64 and arm64, with the same hits as the binary tree. Add `make tuned`, a profile-guided worker. Same pixels, less time: see [benchmarks/v3](benchmarks/v3/README.md).
- Add opt-in Photoreal settings: blue-noise sampling, Intel Open Image Denoise at run time, albedo-aware filtering, a noise target, AgX and Khronos Neutral curves, glare, metal energy compensation and edge tint, rough glass and dispersion.
- Add `prisma animate`: PNG sequences with motion blur and camera paths.
- Add `--device auto|cpu|gpu`: Photoreal on Metal, Vulkan or D3D12 through WebGPU, with HDR environments. The CPU stays the default. Checked against the CPU on a software adapter; not yet timed on a physical GPU.
- Fix the WGSL noise hash (sum instead of xor) and an out-of-lifetime sample reference.

- 2026-12-21 · C++ library and examples: add [Prisma Portrait](docs/portrait.md): optional C++20 profiles, reference projection, skin finish, guided ribbon hair and coverage diagnostics. The synthetic Mira example includes CPU checks and a matched benchmark.

- Add opt-in Studio CPU path tracing via `--photo` and JSONL: sampled area lights and HDR panoramas, indirect illumination, GGX shading, local texture maps, vertex displacement, thin-lens focus and optional guided filtering. Keep Fast as the default.
- Add three Espresso V2 takes, an unchanged-geometry control with Cycles, and `make check-photo`.

- Add Prisma Studio: C++ procedural solids, named JSON parts and transforms, transactional live edits, bounds inspection and warm preview timings. Optional Manifold booleans are isolated from the core.
- Export animated GLB with recoverable Studio source, grouped OBJ, PNG and linear float OpenEXR. Add nine material presets, directional highlights and a thin clearcoat.
- Add Lab 03 Espresso with two finishes, verified through-bores, a mechanical sequence, an offline 3D viewer, CPU measurements and progressive WebGPU checks.

- Pack sibling BVH bounds for SSE2/NEON or scalar traversal, reuse reflection hits, refit animated geometry and buffer OBJ/PPM output. CPU examples select workers automatically; explicit overrides remain available.
- Add optional WebGPU rendering for Knot and Atelier, a self-contained browser demo, a hardware benchmark and paired CPU timings with output checksums.
- Add a perspective lens, RGB absorption, dielectric interfaces, bounded reflections and optional adaptive sampling. The original orthographic API is unchanged.
- Fix vertical softboxes, detect unbuilt meshes and invalid framebuffers, and propagate shader failures across worker threads.
- Add Atelier: a perfume bottle, metal finishes, a refraction grid, CLI edits, paired timing runs and a 96-frame motion study.

### 2026-12-20

- Added a standalone OBJ writer for triangle meshes and a procedural trefoil example with studio lighting and turntable output.
- Added checks for OBJ validity, mesh seams and frame sequences. Updated the quick start for anonymous cloning and separated library examples from research features.
- Documented a proposed multi-view modeling, material and animation benchmark.

### Earlier changes

- Document setup, scene authoring and test coverage in English. Add a standalone triangle and English viewer controls.
- Archive the isolated Néctar renderer, measured frames, timing data and reproduction harness.

- Add a reusable damped camera and an interactive Berry POP preview with switchable procedural HDR studio lighting. Share both fruit meshes with the CPU exporter.

- Extract the Prisma CPU renderer as a C++20 library with mesh traversal, softboxes, gel shading, orthographic sampling and PPM output.
- Add the Berry POP example and deterministic CPU tests.
