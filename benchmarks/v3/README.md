# Engine v3 · quality against time

What changed since the previous Photoreal worker (`7aebc6d`), measured on the
three [Espresso V2](../espresso/photo/README.md) shots.

## Same pixels, less time

The eight-wide BVH, shadow rays before BSDF evaluation and an AVX2 noise field
change no pixel. When rounding leaves a hit in doubt (surfaces that coincide, or
a ray that grazes a triangle edge), the original binary tree settles that ray.

Speed-up over the previous revision on an EPYC 7413 with GCC 13.3: 256 × 256,
four threads, 16 samples in Photoreal and 64 in Fast. Medians of five
alternating runs. Fast and Photoreal were byte-identical on the three shots at
256, 384, 640 and 900 pixels.

| Build | morning | studio | macro |
| :--- | ---: | ---: | ---: |
| Photoreal | 1.38× | 1.26× | 1.48× |
| Photoreal, `make tuned` | 1.47× | 1.33× | 1.66× |
| Fast | 1.44× | 1.59× | 1.53× |
| Fast, `make tuned` | 1.42× | 1.55× | 1.48× |

The arm64 path returned the same hits as brute force under QEMU before the rule
for doubtful hits was added; it has **not** been timed on real arm64 hardware.
The two tables below also predate that rule.

## Quality for a time budget

1024 × 1024 on 16 threads of an EPYC 7413, `make tuned`. `before` is the
previous revision. Each cell shows seconds and PSNR against a separate
high-sample reference with other random seeds. Higher dB is closer. Times
include denoising and film but not scene setup. The machine was shared and
other work slowed some jobs by up to twice, so morning and studio were repeated
and each cell keeps its fastest time. Macro ran once. For the speed-up at equal
pixels, trust the alternating runs above. References use 512 samples, so their
own noise limits the highest dB values.

| Setting | Samples | morning (s · dB) | studio (s · dB) | macro (s · dB) |
| :--- | ---: | ---: | ---: | ---: |
| before | 128 | 14.72 · 36.8 | 21.46 · 36.4 | 35.72 · 35.2 |
| same settings | 128 | 9.17 · 36.8 | 12.01 · 36.4 | 21.90 · 35.2 |
| detail | 128 | 9.21 · 36.9 | 17.42 · 36.6 | 21.97 · 35.4 |
| blue+oidn 4 | 4 | 0.82 · 32.2 | 1.14 · 32.0 | 1.44 · 33.9 |
| blue+oidn 8 | 8 | 1.21 · 33.7 | 1.76 · 33.4 | 2.35 · 34.9 |
| blue+oidn 12 | 12 | 1.58 · 34.5 | 2.32 · 34.1 | 3.16 · 35.3 |
| blue+oidn 16 | 16 | 1.90 · 35.1 | 2.34 · 34.6 | 4.07 · 35.6 |
| blue+oidn 32 | 32 | 3.35 · 36.2 | 4.25 · 35.8 | 7.54 · 36.2 |
| blue+oidn 64 | 64 | 6.56 · 37.3 | 8.17 · 36.8 | 13.84 · 36.6 |
| adaptive+oidn | 256 | 7.88 · 37.6 | 7.07 · 37.2 | 13.12 · 36.6 |

`blue+oidn` is `{"blue_noise": true, "oidn": true}` with Open Image Denoise
2.5.1. Matching the previous 128-sample PSNR took 12 samples on macro and
between 32 and 64 on morning and studio. PSNR rewards low noise; it does not
measure realism, and a denoiser can remove real texture at 4 to 8 samples.
Compare your own shot before choosing.

- Adaptive sampling added 0 to 0.6 dB over uniform sampling at equal time.
  Use it to stop at a quality; the speed gain depends on the shot.
- Blue noise alone added 0 to 0.8 dB, and costs 5 to 20% more time.

## Rays per second against Embree

One EPYC 7413 thread, one ray per call, identical rays. Embree 4.5.0 used its
high-quality builder. `make bench-embree EMBREE=/path/to/embree` repeats it.
Millions of rays per second, Prisma / Embree:

| Rays | morning | studio | macro |
| :--- | ---: | ---: | ---: |
| Camera, closest hit | 15.1 / 14.5 | 15.2 / 14.0 | 5.24 / 5.79 |
| Bounce, closest hit | 4.68 / 5.87 | 4.42 / 5.65 | 3.88 / 4.84 |
| Camera, any hit | 18.5 / 20.0 | 18.2 / 20.0 | 6.90 / 11.3 |
| Bounce, any hit | 5.16 / 7.20 | 4.87 / 7.09 | 4.28 / 6.60 |

Embree is still faster on shadow and bounce rays. Three of about 660,000
closest distances differed by more than 0.1%, on grazing edges.

## Reproduce

```sh
make tuned
python3 -m pip install numpy
PRISMA_OIDN=/path/to/libOpenImageDenoise.so.2 \
  python3 benchmarks/v3/bench.py out/v3 --reference 2 --before /path/to/previous/build/studio
python3 benchmarks/v3/report.py out/v3/results.json
```

## Paired Full HD CPU builds

This is a **same-revision** comparison, separate from the older v3 study
above. The reference uses the standard build. The candidate combines GCC
training on Fast and Photoreal with the [optional AVX2 filter](../../docs/setup.md#optional-studio-builds).
Fast bypasses that filter. The combined result does not isolate each change.

On an AVX2-capable x86-64-v3 machine with GCC, run from the repository root:

```sh
make -B ARCH=-march=x86-64-v3 build/studio
cp build/studio build/reference-worker
make ARCH=-march=x86-64-v3 tuned PGO_FAST=1 FILTER8=1
python3 benchmarks/v3/paired.py build/reference-worker build/studio > build/paired.json
```

[Both runs](paired.json) used an AMD EPYC 7413, GCC 13.3, automatic worker
count, 1920 × 1080 and four samples. Fast uses depth one. Photoreal uses
the tabletop recipe for Dial and Mill, the studio recipe for Espresso.
The clock runs from the render request through writing the PPM, excluding
scene setup and file verification. The first value in each array is a
warm-up. Six measured pairs alternate which worker runs first, starting
with the reference. The repeat recompiled both workers.

Median milliseconds (standard → combined), percentage of time saved, and
pairs won by the combined build:

| Scene | Mode | Initial (ms) | Saved | Wins | Repeat (ms) | Saved | Wins |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dial | Fast | 595 → 489 | 17.76% | 6/6 | 564 → 504 | 10.70% | 6/6 |
| Dial | Photoreal | 2156 → 1702 | 21.03% | 6/6 | 2256 → 1790 | 20.65% | 6/6 |
| Espresso | Fast | 550 → 474 | 13.73% | 6/6 | 619 → 543 | 12.29% | 6/6 |
| Espresso | Photoreal | 1721 → 1423 | 17.34% | 6/6 | 2059 → 1705 | 17.20% | 6/6 |
| Mill | Fast | 396 → 333 | 15.86% | 6/6 | 460 → 392 | 14.81% | 6/6 |
| Mill | Photoreal | 1672 → 1302 | 22.13% | 6/6 | 2127 → 1618 | 23.95% | 6/6 |

Each of the 168 complete files, including warm-ups, matched its case's
recorded hash. Espresso was used for training; Dial and Mill were not.
This is a shared machine. Repetitions of these scenes do not predict
performance on another CPU or certify image quality at four samples.
