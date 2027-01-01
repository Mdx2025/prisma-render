# Studio device comparison

Compare identical framing and sampling across CPU and WebGPU. There are two
different questions: does the image agree, and is the final file ready sooner?
A software adapter can answer only the first.

For a hardware-only Photoreal run above Fast's limit, build Studio and
install the [optional WebGPU runtime](../../docs/compute.md), then use e.g.
`python3 benchmarks/device/compare.py build/large-pairs --photoreal-only --width 4096 --spp 16 --runs 3`.
Photoreal permits 8192 square subject to memory, adapter and time limits.
The device accumulator is paged; image comparisons use a 256-bin histogram.
Neither removes the memory cost of the two final images or scene data.

## Live edit sessions

With Studio built and a physical adapter, run from the repository root:

```sh
python3 benchmarks/device/live.py > build/live-comparison.json
```

For each of Mill and Espresso, six pairs alternate the order of two new
clients: normal `live` and [`live --reuse-gpu`](../../docs/compute.md#reuse-a-gpu-for-live-edits).
Each writes five 320 × 180 PNGs at eight samples, rotating the environment
through 0°, 30°, 60°, 90° and 0°. The wall clock includes process creation,
the first render, encoding and shutdown. The separate frame values are not
the full session cost. Driver caches are not flushed. Every image must match
its counterpart byte for byte and the last must match the first. The run
rejects software, restarts and changes in adapter identity. It compares GPU
process lifetimes, not CPU against GPU or final image quality.

For a smaller correctness check use `python3 tests/live_gpu.py`; on a
software adapter add `--allow-software`. Use `make check-device check-studio`
for protocol and client error handling without a GPU.

### Five-edit results on one NVIDIA T4

[Recorded times and PNG hashes](validation/live-t4.json) from Linux, Vulkan,
driver 580.82.07, two host vCPUs and an x86-64-v3 Studio worker without
Filter8 or profile training. Times below are median **seconds per client**,
not seconds per frame. Each row contains six pairs.

| Scene | Run | Fresh GPU per edit | Reused GPU | Less time | Pairs faster |
| --- | --- | ---: | ---: | ---: | ---: |
| Mill | Initial | 5.869 | 2.466 | 58.0% | 6/6 |
| Espresso | Initial | 5.820 | 2.674 | 54.1% | 6/6 |
| Mill | Repeat | 5.647 | 2.460 | 56.4% | 6/6 |
| Espresso | Repeat | 5.819 | 2.723 | 53.2% | 6/6 |

The very first Mill client took 20.578 s, including a 15.942 s first
render. We kept that pair and repeated the entire experiment on the same
host without clearing caches. The 240 PNGs matched their respective controls;
the file stores the five common hashes once per scene. These two scenes do
not predict savings on other devices, resolutions or single renders.

## Plan and reproduction

1. From the repository root build the worker and check the optional adapter.
2. Render Dial and Espresso in Fast (one reflection) and Photoreal. Hold
   sampling and materials fixed. Discard one warm-up per case and device.
3. Alternate the order of CPU and GPU, verify hashes for repeatability on each
   device, then compare the final RGB PPMs. A changed device or failed frame
   aborts the run. A speed ratio is not an image-quality verdict.
4. Repeat on each physical target at production dimensions before using the
   results to route work. Record driver, power mode and competing load.

```sh
make build/studio
pnpm --dir examples/compute install --frozen-lockfile --ignore-scripts
./prisma devices
python3 benchmarks/device/compare.py out/device --width 512 --spp 16 --runs 5
```

Use a new output directory. The report includes the CPU, adapter, OS, worker
hash, run times, medians, CPU/GPU ratio, RGB errors and hashes. Times are
milliseconds from the render action through the final file write. Scene
setup is excluded. The WebGPU path includes probing, packing, a fresh Node
process and pipeline, transfer, compute, readback and final processing.
It does not measure isolated shader throughput. CPU workers default to
the engine policy; `--workers N` in this script applies to CPU only.

On a host with a configured software Vulkan driver use:

```sh
python3 benchmarks/device/compare.py out/validation --validate-software --width 128 --spp 8 --workers 3 --runs 3
```

This permission is only for image validation. Software timing and speedup
are null. For a single-scene PNG measurement, use:

```sh
./prisma benchmark examples/studio/dial.json --device cpu --width 512 --spp 16 --runs 3
./prisma benchmark examples/studio/dial.json --device auto --width 512 --spp 16 --runs 3
```

Add `--photo examples/studio/tabletop.json` to both for Photoreal, or
substitute `--device gpu` to require hardware. The JSON names the actual
device; Auto is not synonymous with GPU. These commands use preview defaults.

## Validation snapshot · Linux, AMD EPYC-Milan, SwiftShader 5.0.0

[Raw paired results](validation/results.json), 128 × 128, 8 spp, three measured
pairs per case, three CPU workers. RMSE and maximum absolute error are in
8-bit channel levels, not percentages. All outputs were repeatable within
each device. None were byte-identical across devices.

| Scene | Integrator | CPU median (ms) | WebGPU RMSE vs CPU | Max error |
| --- | --- | ---: | ---: | ---: |
| Dial | Fast | 45.513 | 0.01353 | 2 |
| Dial | Photoreal | 154.590 | 0.10452 | 2 |
| Espresso | Fast | 50.362 | 0.00451 | 1 |
| Espresso | Photoreal | 130.613 | 0.09706 | 2 |

Separately, the existing 72 × 72, 4 spp Espresso HDR regression went from
2.201 RMSE on `593d62b` to 0.160 with bounded-angle sine/cosine in the
sampling shader. The acceptance limit remains 1.5. That test had outliers
above two levels; do not extrapolate the table to other shots or drivers.

### Auto fallback, not GPU performance

Dial, 512 × 512, 16 spp, one warm-up and three PNGs per mode, default worker
policy. Separate runs on a shared host; run-to-run variability and probe
overhead are both included. These are not estimates of probe cost.

| Path | CPU median | Auto median | Actual Auto device | PNG hash vs CPU |
| --- | ---: | ---: | --- | --- |
| Fast | [1.325 s](validation/fast-cpu.json) | [1.409 s](validation/fast-auto.json) | CPU | identical |
| Photoreal | [4.214 s](validation/photo-cpu.json) | [5.587 s](validation/photo-auto.json) | CPU | identical |

The physical adapter probe found no Vulkan device. With SwiftShader enabled,
Auto rejected emulation and forced GPU failed instead of returning a CPU
frame. No hardware speedup was measured.
