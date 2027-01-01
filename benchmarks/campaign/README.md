# Campaigns · measuring a landing

[Product campaigns](../../docs/campaign.md) · [Recipes](../../examples/campaign/) · [Regression test](../../tests/check_campaign.py)

How much of a fall comes from the camera? In the last shot of Ámbar, the
edge light and camera stay put. Compare the projected base centre, not
the lowest visible fold. Then vary the mass without changing the camera,
initial pose, fabric, spring or wind.

| Ámbar · frame 346 | Orbit · frame 45 | Wave · frame 35 |
| :---: | :---: | :---: |
| ![Perfume on silk](amber.png) | ![Ceramic on satin](orbit.png) | ![Glass on organza](wave.png) |

These PNGs are direct 300 × 424 CPU renders, not crops or extracted movie
frames. All frame numbers start at zero. From the repository root with
the [SVG libraries](../../docs/campaign.md#first-take) installed:

```sh
make build/campaign
./prisma campaign examples/campaign/amber.json --out out/proof-a --width 300 --height 424 --samples 4 --frames 346
./prisma campaign examples/campaign/orbit.json --out out/proof-o --width 300 --height 424 --samples 4 --frames 45
./prisma campaign examples/campaign/wave.json --out out/proof-w --width 300 --height 424 --samples 4 --frames 35
```

## Ámbar: keep the edit, vary the load

The scene recreates the timing of the Rasante study using the public
recipe and headers, not its custom renderer or a projected photograph.
The inserts end at frames 117 and 263. The fixed low view covers 264–443.
The animated object uses vertical coupling, not free rotation. Its sling
has 49 × 177 nodes and advances at 180 Hz. These are slow-motion settings,
not a calibration against a physical textile.

| Total load | Sustained contact | Lowest frame | Maximum descent | Recovery by 443 |
| ---: | ---: | ---: | ---: | ---: |
| 175 g | 291 | 326 | 45.55 mm | 2.08 mm |
| 350 g | 291 | 346 | 59.38 mm | 3.68 mm |
| 525 g | 291 | 358 | 72.73 mm | 5.45 mm |

Descent starts at release, **not** at contact. At 350 g, the base had
already fallen 28.74 mm by frame 291. In the 1200 × 1697 render its
projected Y went from 1194.14 px at contact to 1360.75 px at the bottom
and 1340.79 px at the end. That is **166.61 px down after contact and
19.96 px back up**. At the bottom 148 nodes supported the base. Mean
positive longitudinal strain was 1.27%, not the maximum local strain.

## Reproduce the comparison

Use the [master and replay commands](../../docs/campaign.md#render-review-reproduce)
for Ámbar. The master renders the base mass and solves the two other
tracks without rendering them. For motion alone, use `--simulate --inspect`.
Compare full-resolution RGB before encoding, not H.264 files.

```sh
python3 - <<'PY'
import json
from pathlib import Path
master = json.loads(Path("out/amber/report.json").read_text())
for row in sorted(master["variants"], key=lambda item: item["mass"]):
    print(*(row[k] for k in ("mass", "contact", "bottom", "descent", "recovery", "warnings")))
for i in (291, 346, 443):
    state = master["states"][i]
    print(i, state["base_px"], state["support"], state["strain"])
check = json.loads(Path("out/replay/report.json").read_text())["comparison"]
assert check["same_inputs"] and check["same_motion"]
assert len(check["images"]) == 12 and all(x["same_pixels"] for x in check["images"])
PY
```

On the same Linux CPU build, the twelve selected frames matched with
automatic scheduling and three workers. This tests scheduling and sparse
replay, not bitwise identity across compilers, CPUs or SVG libraries.

## Two free-body examples

```sh
./prisma campaign examples/campaign/orbit.json --out out/orbit --width 600 --height 848 --samples 4 --inspect
./prisma campaign examples/campaign/wave.json --out out/wave --width 600 --height 848 --samples 4 --inspect
```

Orbit turns a ceramic jar with a silver direct print on a rotated sling.
Wave uses a moving cylindrical cavity and a particle surface. The liquid
does not feed momentum back into the vessel. With four samples per pixel
and `--refine 2`, the three nominal films produced 444, 90 and 60 images.
The temporal scan checked 441, 89 and 59 adjacent pairs respectively; it
never compares across edits. No threshold warnings were raised for the
three nominal films. This is a sampled diagnostic, not proof that every
triangle is collision-free or every edit looks good. Inspect the PNGs and
use the profile, contact and strain layers to investigate a new design.

## Change one setting at a time

Run `python3 benchmarks/campaign/swatches.py out/swatches` in the repository
root. Choose a **new** directory. The [script](swatches.py) produces 16
editable recipes, one shared SVG, a Markdown contact sheet and measurements.
Use `--recipes-only` to generate the inputs without a build or SVG libraries.

The first eight recipes change the textile under the technology rig. The
second eight keep satin and change the light preset, including the palette.
Each has the same 260 g jar, motion settings, lens and 1024 px artwork.
The images are frame 45 at 320 × 452 and four samples per pixel. Descent
is measured over all 90 frames. In the reference run, leather gave 31.84 mm
and gauze 48.23 mm. All eight light variations gave 40.23 mm. The script
checks every body pose across the lighting series, and compares the RGB
of the repeated satin/technology control. Read the warnings before using
a variant as a starting point for a different product.
