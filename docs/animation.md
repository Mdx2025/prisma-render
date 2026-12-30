# Photoreal animation

`prisma animate` renders a numbered PNG sequence. Put `motion` tracks in your
scene to move parts or their parents. Use an optional camera path to move the
view. The worker traces each shutter slice with the whole scene at that pose,
so moving objects affect shadows and reflections as well as silhouettes.

## Run it

From the repository root, with a C++20 compiler and Python 3:

```sh
make build/studio
shot=$(mktemp -d)
cat > "$shot/scene.json" <<'JSON'
{
  "version": 1,
  "camera": {"eye":[0,140,480], "target":[0,60,0], "fov":36},
  "materials": {"orange":{"color":[0.8,0.13,0.025], "metal":0, "rough":0.35}},
  "parts": {
    "block": {
      "shape":"box", "size":[30,60,30], "material":"orange",
      "motion":[
        {"time":0, "pos":[-90,30,0], "rot":[0,0,0]},
        {"time":1, "pos":[90,30,0], "rot":[0,90,0]}
      ]
    }
  }
}
JSON
printf '{}\n' > "$shot/photo.json"
./prisma animate "$shot/scene.json" --photo "$shot/photo.json" \
  --out "$shot/frames" --start 0 --end 1 --fps 12 --width 128 --spp 32 \
  --shutter 0.5 --slices 8 --workers 4
printf 'Frames: %s/frames\n' "$shot"
```

The first frame is `frame-0000.png`. Frame centers are `start + index / fps`,
up to but not including `end`. Use a new or empty output directory. Frames are
saved one at a time and are never replaced. If a job fails, already saved
frames remain. Look for an `event: "frame"` JSON record per saved frame and a
final `event: "animation"` summary with update, render and total times in ms.

`--shutter` is the fraction of a frame interval that the shutter is open. Its
default, `0.5`, means 180 degrees. `--slices` (default `8`) samples the midpoints
of equal intervals across the centered shutter window. Times before zero hold
the initial pose. `--slices 1` samples the center only, and `--shutter 0` puts
all slices at the center. `--spp` is the **total** per pixel, at most 256, and
must be divisible by the slice count. Raise the slice count if fast motion
looks stepped. The denoiser runs once using guides from the last slice; it can
affect blur edges. Static results can differ at rounding boundaries because
multiple slices add the same samples in a different floating-point order.

## Camera gate and error budget

The square default is unchanged. Add `--width 1920 --height 1080` for
Full HD. The field of view is vertical: the horizontal gate grows with
the aspect ratio; square pixels remain square. This is not a stretched
or cropped square render. Clocks, depth of field and shutter times still use
the original scene units. Width **and** height matter for the work estimate,
memory check, calibrated profiles and resume receipts.

In the Photoreal settings try `"noise": 0.06, "edge_samples": 64` with
`--spp 192 --slices 2`. Each pose has its own convergence mask and at most
96 samples per pixel. The minimum on detected edges is divided across
the slices. Sampling starts with up to 16 per pose, so a budget of 16 or
less per slice cannot save samples. The film averages the **means** of
the poses with equal weights, not all rays together. Otherwise a difficult
pose would be overexposed relative to an easy one. Check `samples_taken`
and `mean_spp` on the frame record, not just the requested ceiling. A
positive error budget changes the pixels. Keep a fixed-budget reference
and measure edges and frame-to-frame residuals as well as RGB error.

Add `--profile` to report stages in milliseconds. `total_ms` is elapsed
time through PNG output, not the sum of the counters. Some counters are
nested, especially host waits and GPU execution. Measure a whole take
separately, including worker setup and shader compilation. See
[GPU film options](compute.md#resident-film) and the
[benchmarks](../benchmarks/next/README.md) before picking a device.

## Moving camera

Use `--camera path.json` with a JSON list of keyframes such as:

```json
[
  {"time":0, "eye":[0,140,480], "target":[0,60,0], "fov":36},
  {"time":1, "eye":[65,150,455], "target":[0,60,0], "fov":42}
]
```

Times must increase. Eye, target and field of view use time-aware Catmull-Rom
interpolation and hold the first or last pose outside the path. A Photoreal
`focal_mm` setting still overrides field of view. With `--vapor`, omit `seconds`
from the vapor settings to use the time of each slice.

In `prisma live`, send an `animate` action with the same fields, but pass
`photo` as an inline object and `camera` as an inline list. Read all progress
lines until the animation summary or an `ok: false` error. The session returns
to its prior time afterward.

```jsonl
{"animate":{"out":"out/live-frames","photo":{},"start":0,"end":1,"fps":12,"width":128,"spp":32,"shutter":0.5,"slices":8,"workers":4}}
```

## Repeatable takes

By default Studio traces the requested shutter on CPU. Use `--device gpu`
to require a hardware adapter or `--device auto` to permit complete CPU
fallback. The GPU processes the same sub-exposures as the reference. A
failure mid-shutter discards the incomplete sums, not the pose or shutter.
To measure CPU vs hardware for the same shutter and camera path, use
`calibrate-take`, then `animate --device auto --auto-profile route.json`.
[Setup, limits and software-only checks](compute.md#shutter-integration).
A time-independent scene and fixed camera can reuse the same output. See
`rendered`, `reused` and `resumed`, not just the number of files.

**Reprojection** is explicitly enabled by `--temporal`. It carries a
history of linear colour between adjacent frames. Studio traces a pinhole
guide at the last shutter pose and calculates screen-space motion from
the previous camera and rigid placements. The accumulator rejects invalid
depth, orientation, instance and off-screen matches and clamps history in
the current neighbourhood. Changing topology and refracting surfaces are
not reliable correspondences. Watch for ghosting near fast silhouettes,
glass and thin spokes. `moving_pixels` and `reprojected_pixels` measure
motion and accepted history, not a guarantee against flicker. Temporal
takes cannot be split or resumed.

For **fixed-topology deformation**, add `--vertex-history` to
`--temporal`. This opt-in mode follows the three vertices of a hit triangle
on native cloth, membranes and magnetic surfaces. It requires the same
simulation settings (except time), vertex order, part slot and material.
It does not assume that two exported meshes, displaced surfaces or liquid
isosurfaces are related. `mapped_pixels` counts proposed vertex matches
before visibility and temporal rejection, not accepted samples. A
variance-based blend limits how much a moving highlight can borrow.
Compare against rigid history with the same shutter and sampling:
improved temporal stability can still cost contrast at fine edges.

For a **recoverable CPU take**, pass `--resume` on the *first* invocation
and every retry. A new manifest fingerprints the recipe, assets, Studio
scripts and worker. Do not change inputs during a render. Repeating the
command verifies PNGs and receipts before skipping completed frames. A
missing receipt alone requires rerendering and checking the existing PNG.
The worker count and explicit vs implicit defaults do not change a take.
The default shutter is 0.5 frame and the default slice count is **eight**;
one slice is a different input. Use the same executable and asset paths.
For an `oidn` recipe, set `PRISMA_OIDN` to the same absolute library path
on every host. The key covers that file and adjacent core and CPU filter
libraries. System loader resolution and external dependencies are not
verified; keep these fixed as well. Restart after a library change.
The manifest, frames and receipts are published only after the write
succeeds. A crash can leave a reserved `.prisma-<32 lowercase hex>.part`
file; regular files with that name are ignored, never promoted or deleted.
An altered input, corrupt PNG or unrelated file is an error, not a reason
to overwrite a frame. Use a new directory if you changed the shot.

For two machines, send identical files including the exact worker to each,
run one line per machine, then copy both output folders to one place. Indices
are zero-based and interleaved, not renumbered.

```sh
./prisma animate scene.json --photo light.json --width 512 --spp 32 --fps 24 --start 0 --end 1 --resume --shards 2 --shard 0 --out even
./prisma animate scene.json --photo light.json --width 512 --spp 32 --fps 24 --start 0 --end 1 --resume --shards 2 --shard 1 --out odd
python3 studio/farm.py merge even odd --frames 24 --out joined
```

For a **local mixed run**, partition independent frames, not the pixels of
one image. Both lanes must succeed and a GPU lane requires actual hardware:

```sh
python3 studio/farm.py run scene.json --photo light.json --width 512 --spp 32 --slices 4 --fps 24 --end 1 --devices cpu gpu --out mixed
```

Check for inter-frame differences before using mixed output. Compare the
wall time of a full sequence with one device; alternating frames can be
slower if one lane is much faster. The runner is a local launcher and
receipt verifier, not a network dispatcher.
