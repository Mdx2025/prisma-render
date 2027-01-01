# WebGPU · Knot, Atelier and Studio

[Overview](../README.md) · [Results and images](../benchmarks/speed/README.md) · [CPU Atelier](../benchmarks/atelier/README.md)

This experimental renderer implements **Knot, perfume, alloy, lens and Studio scenes** in
[WGSL](../examples/compute/). It is not an automatic converter for arbitrary
C++ shaders. It does not port Berry POP, Lab 01 or Néctar. The C++ library
still works without Node, WebGPU or a graphics driver.

## Render in a browser

From the repository root, with the [C++ toolchain](setup.md) and Node.js 24:

```sh
make build/gpu-scene build/knot build/atelier
node examples/compute/preview.mjs build/prisma.html
```

Open the new file locally. It contains five CPU references, the corresponding
scene data, the shaders and the Atelier gallery. No server or npm packages are
needed. Choose a model, click **Render with WebGPU** and switch between CPU,
WebGPU and the 16× absolute difference. Save PNG exports the selected view.

The browser chooses the adapter. When WebGPU is unavailable the CPU gallery
is still useful. An identified software adapter needs a second click and
will not produce hardware timings. The browser times device setup, compilation
and upload separately from dispatch through pixel readback. A repeat render
reuses the pipeline. **The CPU reference is precomputed**, not a live CPU
measurement or a basis for a speedup claim.

## Render from the command line

For offline frames, the optional [Dawn binding](https://github.com/dawn-gpu/node-webgpu)
provides WebGPU in Node.js. The command requests **Metal on macOS** or
**Vulkan on Linux**. It fails on an unavailable adapter rather than timing
a different renderer. Use a fresh output directory for each take.

```sh
make build/gpu-scene build/knot build/atelier
pnpm --dir examples/compute install --frozen-lockfile --ignore-scripts
node examples/compute/render.mjs knot 1 512 8 out/knot-gpu
node examples/compute/render.mjs perfume 1 256 32 out/amber-gpu --yaw 19
node examples/compute/render.mjs perfume 1 256 32 out/marine-gpu --yaw -26 --marine 1 --aperture .12
node examples/compute/render.mjs alloy 1 256 32 out/alloy-gpu --rough .39
node examples/compute/render.mjs lens 1 256 32 out/lens-gpu
```

Arguments: `SCENE FRAMES WIDTH SPP NEW_DIRECTORY`. Use 1–360 frames, 1–2048
square pixels per side and 1–256 **uniform** camera samples per pixel. The
sample seed is zero. For Atelier, use the same `--yaw`, `--light`, `--rough`,
`--density`, `--aperture` and `--marine` controls as the [CPU version](../benchmarks/atelier/README.md#run-a-take).
Marine is a perfume option. Use at least 16 px for comparison with Atelier CPU.

Each invocation writes an OBJ and one P6 PPM per frame. The adapter and
phase times are in `timings.json`. Setup starts after module imports;
`scene_obj_ms` covers the C++ exporter and reading its stream.
`compute_readback_ms` measures wall time until buffer mapping, **not** GPU
cycles. Frame wall time also includes RGB packing and PPM output. For a
sequence, render multiple frames in one invocation to share the pipeline,
mesh upload and output buffers.

## Studio

With the same Node setup above, build the Studio worker. The CLI passes the
assembled mesh, flattened BVH, material table, transforms and camera to Dawn
without writing an intermediate scene. Use a new path for each output.

```sh
make build/studio
s=benchmarks/espresso/espresso.json
./prisma preview "$s" --webgpu --width 512 --spp 16 --progressive out/stages --out out/gpu.png
./prisma preview "$s" --width 512 --spp 16 --workers 4 --depth 1 --out out/cpu.png
python3 tests/studio_gpu.py
```

Optional `--progressive NEW_DIRECTORY` reuses the device's **linear sums**
and saves intermediate P6 PPMs after 1, 4, 16 and 64 samples when below the
requested total. A 16-spp job writes 1- and 4-spp previews, not 21 samples.
No recomputation is needed. The final PNG or PPM is a separate file.
The intermediate readbacks and file I/O invalidate compute-only timing.
Fast Studio rendering shares the CPU geometry worker across live requests, not the Node
process or GPU pipeline. Compare identical sample counts and **depth 1**:
WebGPU supports a maximum width of 2048, one reflected split, no CPU
worker override and no linear EXR output.

On a software-only Vulkan host, add `--allow-software` to the WebGPU
command and to the test, **not** to the CPU command. Software timings are
suppressed. The [Espresso controls](../benchmarks/espresso/README.md) compare
both poses and an alternate finish and check the intermediate outputs
against independent draws. Studio is separate from the five-view browser demo.

## Compare like for like

Use Python 3.9+ after the Node setup. The first command checks three Knot
poses with partial workgroups and a partial sample batch, the four Atelier
views, geometry identity and CLI guards. The second saves full-size pairs,
the adapter identity and image errors, without reporting speed.

```sh
python3 tests/check_gpu.py
python3 tests/check_gpu.py --evidence out/pairs
```

On a machine with only a software Vulkan implementation, add
`--allow-software` to either of these commands or to the Node renderer.
Do not interpret those numbers as physical GPU performance.

To measure an actual device, run:

```sh
python3 tests/check_gpu.py --benchmark hardware.json
```

The benchmark rejects a software adapter. It warms each mode once per case,
then times four pairs in alternating order. Both commands start a new process,
render one view with **the same samples**, export OBJ and save PPM. It uses
four CPU workers, 512 px at 8 spp for Knot and 256 px at 32 spp for Atelier.
CPU adaptive sampling is disabled. The JSON includes all measured runs,
median wall times and their CPU/GPU ratio. Report the chip, OS, power mode
and toolchain alongside it. A short take can spend more time starting Node
and compiling the shader than rendering.

For an animation, compare entire turns separately, with fresh output paths:

```sh
time ./build/knot 48 320 4 out/cpu-turn 4
time node examples/compute/render.mjs knot 48 320 4 out/gpu-turn
```

## Implementation and limits

The [exporter](../examples/compute/export.cpp) emits little-endian triangles,
a flattened BVH with subtree skips, studio lights and rotations. Knot traces
object-space rays; Atelier keeps the mesh fixed and rotates the camera and
studio. The [shared kernel](../examples/compute/kernel.mjs) accumulates batches
of up to four samples on the device, with one final readback per frame.
The WGSL shaders evaluate materials and lighting, not the reference images.
Keep changes to C++ shading and WGSL in sync. The gallery is illustrative;
it is not used as a texture or as shader input.

GPU arithmetic, ray ties and refraction near a boundary can produce different
pixels. The checks use identical OBJ bytes and compare display RGB, not
physical realism. See [validation limits and measured differences](../benchmarks/speed/README.md#webgpu-output-check).
There is no native Apple GPU timing in the archive.

## Studio Photoreal on WebGPU

Use the optional Dawn runtime for Studio renders and animations on Metal (macOS), Vulkan
(Linux), or D3D12 (Windows where supported by the binding). For example:

```sh
./prisma render scene.json --photo photo.json --device auto --width 512 --spp 32 --out frame.png
./prisma render scene.json --photo photo.json --device gpu --width 64 --spp 8 --out linear.exr
```

Run `./prisma devices` to check the worker build and adapter discovery.
Discovery is not a scene compatibility test. The CLI accepts `--device` for
`preview`, `render`, `animate` and `benchmark`. JSONL `preview` and `render` accept
the same `device` key. Compare `requested_device` with `device`.
[Measure paired frames](../benchmarks/device/README.md) before choosing a device for speed.

`cpu` is the default
and does not probe for an adapter. Without a profile, `auto` tries WebGPU only for supported
scenes, on a non-software adapter, and at or above 4,194,304 pixel-samples
(`width * height * spp`; height defaults to width). This cutoff is a policy, not a measured speed claim.
If the probe fails or times out, or GPU rendering fails or exceeds its
timeout (300 seconds by default; set `PRISMA_WEBGPU_TIMEOUT_SECONDS` for Photoreal), `auto` renders the frame on CPU. Read `device`
for the actual choice and `device_fallback` for the reason when `auto` uses
CPU. Explicit `gpu` errors rather than silently changing renderer; add
`--allow-software` to that mode for validation only. Software timings are
suppressed. Existing Fast `--webgpu` remains available; with Fast `render`,
`auto` requires `--depth 1` instead of reducing the CPU default depth.

The `photo-gpu` worker sends the displaced acceleration structure, lens,
materials, textures, lamps and sampling tables. A flat scene sends one BVH.
An instanced scene sends each unique shape once, a top-level hierarchy and
affine placements. The shader intersects unnormalized local rays so their
distance stays comparable across instances. The packet must still fit in a
single scene storage binding. Animation keeps a Dawn device and pipeline
alive. The 192-byte header is uploaded each time. A byte comparison keeps
unchanged buffer ranges on the device even for moving instances. The
`scene_upload_bytes` counter measures the last packet, not the full frame
or the CPU-to-Node stream. Changing packet size requires a full upload. CPU work still
includes solving, scene preparation, optional displacement, developing
the image and writing it. This is WebGPU, not a custom CUDA or Metal kernel.

| Studio path | Limits and differences |
| --- | --- |
| Fast | WebGPU up to 2048 per dimension and 256 spp, depth 1, RGB only. |
| Photoreal | Up to 8192 per dimension, 1–256 spp, subject to RAM, adapter limits and the timeout. CPU reference, not guaranteed bit-identical across devices. |
| Sampling | Up to four samples per GPU dispatch. Seeded blue noise, energy compensation, conductor edges, rough glass, dispersion, thin film, random walks, nested media, sky, haze and punctual lights. HDR CDF rounded onto the shared random grid. |
| Imports | Surface colour, vertex tints, packed metal/roughness, UV transforms, normals and MASK/BLEND, emissive maps and sampling of luminous triangles. Check import notes for unsupported source data. |
| Error budget | `noise` with an optional `edge_samples` minimum at contrasting edges. Per-pixel prefixes for each shutter pose. Adaptive decisions use host memory by default or GPU storage with `--resident`. |
| CPU-only controls | CPU worker overrides and resumable animation receipts. Progressive checkpoint output remains Fast-only. |
| Image development | Linear EXR does not use display effects. By default RGB uses the same CPU denoiser, exposure, tone, glare and optional OIDN library. Pixel-level ray ties and transcendental arithmetic can still differ. |

The default accumulation page uses at most 64 MiB of storage on the device.
For the paged path set `PRISMA_WEBGPU_PAGE_KIB` (1–65536) for diagnostics. This bounds the **device
accumulator**, not total RAM. Float sums take 16 bytes/pixel, 48 with guides.
Multiple shutter pages also need host memory. Transfers above 64 MiB are
staged via a temporary file on the Python side, so allow enough scratch
space. On the software validation adapter, a single non-adaptive shutter
with more than 768 MiB of readback runs in separate bands. Each gets a
fresh device and the original full-frame pixel indices. This works around
long software-driver queues; it does not mix CPU and GPU pixels. The
watchdog applies to each band. One incomplete band rejects the whole
frame. Physical adapters keep their persistent device. Large jobs check
estimated host headroom where available before
starting. A [T4 transfer test](../benchmarks/advance/README.md#transfer-and-interleaving)
covers 4096 and 8192 square at one sample, not a guarantee for heavy jobs. Adapter
binding and buffer limits are not a reading of free VRAM. The Studio command
`devices` reports host headroom separately. Its `video_memory` list contains
optional per-card snapshots from `nvidia-smi` and Linux DRM VRAM counters,
in bytes. An empty list means no reading, not zero bytes free. The numbers
can change immediately. The two sources may see the same card and their
ordinals need not match the adapter selected by Dawn. Do not add them
together or use them as reservations. These diagnostics run only on
`devices`, never in the CPU path or the auto policy.

The shader, runtime, model, worker
and referenced assets are included in the measurement key. For storage and
timing details see the [workload controls](../benchmarks/advance/README.md).

### Resident film

For an [animation](animation.md) with `denoise` and `detail` both true in
the photo settings, try:

```sh
./prisma animate scene.json --photo photo.json --camera camera.json \
  --device gpu --resident --profile --width 1920 --height 1080 \
  --spp 192 --slices 2 --shutter 0.42 --start 0 --end 2 --fps 24 \
  --temporal --out out/resident
```

This is **opt in**. No CPU fallback, OIDN, alpha cutouts, CPU worker
override or resume. Use 2–256 samples, divisible by the shutter count.
There is a 2,764,800 pixel cap and individual storage limits still apply.
The resident path keeps per-pixel moments, guides, exposure, adaptive
decisions, the active pixel list and the spatial filter in GPU buffers.
Only the resolved linear film (16 bytes/pixel) and sample count return
to the host, apart from profiling data. Scene updates still cross the
host boundary. Temporal reprojection, display effects and PNG output
remain CPU work. Use the default paged route for larger images; even if
one page fits, the extra resident buffers may not.

For a resident animation with multiple shutter poses, one upload can
proceed while the CPU prepares the next pose. Only one immutable packet
is in flight; packets over 128 MiB and hosts without 1 GiB of known
available memory use the sequential path. Set `PRISMA_WEBGPU_OVERLAP=0`
to serialize for comparison. See `overlapped_slices` for the number of
asynchronous pushes, not a guarantee that any work ran concurrently.
Compare frame `total_ms` and launch to last PNG, not a sum of overlapping
CPU, GPU and transfer stages. The next write always waits for the previous
device receipt, including on the last shutter slice.

The resident pipeline checks the feature flags and material tables of
each packet. It specializes for the first pose, then switches to a
general pipeline if the required features change. Both trace rays in
software on WebGPU. Neither uses native ray-tracing hardware.

`PRISMA_WEBGPU_BATCH` (1–64, default 16) groups consecutive compute
dispatches without changing sample order. Frame records separate
`compute_dispatches`, `compute_submissions` and explicit `queue_waits`.
These are not all driver calls. With `--profile`, look under `gpu_profile`
for host upload, submission, wait and copy times, transfer sizes and
`compute_pass_gpu_ms` (null when hardware timing is unavailable). A pass
can run while the host waits, so do not add these intervals together.
See [recorded comparisons](../benchmarks/next/README.md) for device,
resolution, sampling and quality limits.

### Reuse a GPU for live edits

Use this when a client will render several Photoreal stills, not to
accelerate a single command. After the [Node setup](#render-from-the-command-line),
start one process and send it multiple lines. Use fresh output paths.

```sh
make build/studio
./prisma live examples/studio/dial.json --reuse-gpu <<'JSONL'
{"render":{"device":"gpu","photo":{"gain":1},"width":320,"height":180,"spp":8,"out":"dial-a.png"}}
{"render":{"device":"gpu","photo":{"gain":0.5},"width":320,"height":180,"spp":8,"out":"dial-b.png"}}
JSONL
```

For an agent, launch `./prisma mcp --reuse-gpu` and pass `"device":"gpu"`
to `prisma_render`. Both commands also support `--sessions`.
`PRISMA_WEBGPU_STILLS=1` enables the same option for clients that cannot
pass a flag. The owner of the process controls reuse, not a tool argument.
It is off by default. CPU remains the default device. Auto retains its
existing routing and calibration behavior.

The first eligible render starts a WebGPU process. A later reply with
`stream_reused: true` means it used that process. Each request still sends
the current scene and computes new samples. No previous photo is blended
in. The stream can keep buffers allocated while idle; close stdin to
release it. Changes to width, height, sample count, readback layout or
software permission replace it. CPU, Fast, Auto, profiling and animation
requests release it rather than competing for the same memory.

If the device reports a loss **before** submission of a subsequent still,
Prisma starts a replacement once and resends the same packet. A successful
retry reports `stream_restarted: true` and
`stream_restart_reason: "device_lost_before_submit"`. It must match the
previous backend, adapter description and software status. An ambiguous
failure (timeout, broken pipe or partial output) is never replayed. Explicit
GPU requests never silently fall back to CPU. Check each reply for errors.

See [the five-edit comparison](../benchmarks/device/README.md#live-edit-sessions)
to measure the complete client lifetime on your machine.

### Choose by measurement

For a native or imported Photoreal still, create a local profile on the target hardware:

```sh
./prisma calibrate scene.json --photo photo.json --width 512 --spp 32 --runs 3 --out profile.json
./prisma render scene.json --photo photo.json --width 512 --spp 32 --device auto --auto-profile profile.json --out measured.png
```

See the [paired Xeon and T4 measurements](../benchmarks/advance/README.md#nvidia-t4-on-vulkan)
for examples of both decisions, including the cost of calibration.

This is opt-in. A warm-up pair precedes 3–21 alternating pairs. Reject
software adapters, changed inputs or unstable output. Pick hardware only
when the median render time saves at least 10%, RGB8 RMSE is at most 1
and at least 99.5% of channels differ by at most two. The gate compares
render times, not cold CLI startup. Results expire after 24 hours. Recalibrate
after changing the driver, power mode or thermal conditions; these cannot
all be detected. Profiles are local measurements, not proofs. Only
`preview` and `render` with `auto`, Photoreal inputs, no worker override
or vapor and a display output accept a profile. Without a matching profile,
a supplied stale or incompatible one routes to CPU.

### Shutter integration

```sh
./prisma animate scene.json --photo photo.json --device auto --width 512 --spp 32 --start 0 --end 2 --fps 24 --slices 4 --out take
```

`animate` chooses once per sequence. Without a profile it uses the usual
work-size threshold, not a measured speed estimate. To compare the devices
for this exact animation on a machine with a physical GPU:

```sh
./prisma calibrate-take scene.json --photo photo.json --width 512 --spp 32 --start 0 --end 2 --fps 24 --slices 4 --runs 3 --out route.json
./prisma animate scene.json --photo photo.json --width 512 --spp 32 --start 0 --end 2 --fps 24 --slices 4 --device auto --auto-profile route.json --out measured-take
```

Use the same inputs for both commands, including camera, timing, shutter
and optional vapor. A pilot samples the first, middle and last frame (or
all available distinct positions for short takes). With `--temporal`, use
the same history flags on both commands (including `--vertex-history` if
requested); the pilot takes the **first six consecutive** frames at
most so that history is valid. It does not predict later changes in cost.
Each measured pair times the rendering of these poses as one take per
device with one stream per GPU take, including stream startup, excluding
scene edits and image encoding. The worst frame error, not a pooled
average, must meet the still thresholds above. A pilot produces only a
profile, not a frame folder. It requires hardware, temporary disk space
for RGB pairs and repeated full-quality renders. No worker overrides,
resuming or frame sharding with a take profile.

A failed automatic shutter
discards its partial sums, rerenders the **whole** frame on CPU and stays
on CPU for the rest of the take. Explicit GPU fails instead. The final
record can report `mixed` when a switch happened. Repeated static frames
may reuse the completed PNG. Never report software timings as acceleration.

`make check-device` tests selection and CPU recovery without a GPU.
After building `build/studio`, run `tests/check_photo_gpu.py` with Python
for a matched linear comparison and a denoised HDR product shot. It skips when Dawn or an eligible
adapter is unavailable. Pass `--allow-software` to compare on software, or
`--packet-only` to check serialization and displacement without Dawn.
