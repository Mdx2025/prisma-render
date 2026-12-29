# From a front view to edits

The usual `fit` and `product` commands still build one solid. Use a component
template when a silhouette alone would give you something you cannot edit.
These commands use the native CPU worker, without a browser, Blender, a
model download or a GPU. Run `make build/studio` first. Use new output paths.

## Clear bottle

Provide one straight-on, upright studio PNG with a distinct cap and visible
liquid line. Keep the whole object in view against a smooth, contrasting
background. The axis should be vertical. The template assumes rotational
symmetry and a level camera, not an arbitrary pose or a perspective scan.

```sh
./prisma fit front.png --mode bottle --height 150 --out out/recipe.json
./prisma product front.png --bottle --height 150 --width 640 --image-height 360 \
  --spp 32 --out out/bottle
```

`--height` is the model height in **millimetres** on both commands. It
defaults to 150, not to an observed real-world scale. On `product`, the
optional `--image-height` is the number of **pixel rows**, at most
`--width`. A wider film keeps the vertical framing. `render`, `preview`
and `animate` use `--height` for **pixel rows** instead.

The kit includes the native recipe (`scene.json`), portable geometry
(`model.glb`), `photo.json`, `camera.json`, `hero.png` and `report.json`.
This template also renders `before-45.png` and `after-45.png` from their
corresponding recipes. Compare them at the same angle. Turning the camera
does not imply a second photograph was available. To animate, pass
`--frames 48 --fps 24` to `product`, or use the saved camera track.

- `bottle_shell` includes an inner wall. `bottle_fill` follows its profile,
  including the base clearance. `bottle_cap` is a separate cylinder.
- Inspect the **observed** row boundaries and colours as well as the
  **assumed** wall, scale and symmetry. Tint, roughness and index of
  refraction are hypotheses, not inverse lighting measurements. A first-hit
  diagnostic can legitimately show no liquid pixels behind the glass.
- Do not treat an incorrect or missing cap as a successful reconstruction.
  Try a cleaner view or author a known bottle with `Scene.bottle()`. No
  automatic fallback will report a painted silhouette as three pieces.

### Change the cap, not the contact plane

```sh
./prisma live out/bottle/scene.json <<'END'
{"adjust":{"cap_scale":0.8}}
{"adjust":{"turn":45}}
{"save":"out/low-cap.json"}
{"export":"out/low-cap.glb"}
END
./prisma render out/low-cap.json --photo out/bottle/photo.json --width 640 --height 360 \
  --spp 32 --out out/low-cap.png
```

A cylinder is centred: changing its height alone would lift its bottom.
`cap_scale` moves its centre by half the height difference. Use just one
adjustment per request. `{"adjust":{"level_mm":72}}` replaces the fill
profile at that local height; levels outside the cavity fail rather than
spilling through the shell. `turn` changes the camera. For the native perfume
study use `{"adjust":{"bottle":"flacon","cap_scale":0.8}}`. Constrained edits
expect the named static shapes; general `set` patches are not a joint solver.

### See the actual edits in motion

```sh
python3 examples/create/bottle_turn.py out/bottle out/turn --keyframes
python3 examples/create/bottle_turn.py out/bottle out/movie --height 288 --spp 32
```

This example uses a 150 mm kit with room for another 5 mm of liquid.
It turns to 45°, shortens the cap 20%, raises the fill by 5 mm, then
separates and reassembles the parts. The exploded view is a diagram
in motion, not a physical path through glass. Read the 120 PNGs at
24 fps. The JSON lines record the pose, camera angle, level and PNG
digest. `edited.json` and `edited.glb` contain the final assembled state;
the source kit is not modified.

## Other product families

Specify a family explicitly with `fit --mode NAME` or `product --family NAME`.
Supply a known elevation above horizontal in degrees (0 to 40). Use a clean
foreground mask or an evenly lit contrasting background.

| Name | Construction | Limits |
| --- | --- | --- |
| `container` | Revolved opaque body and separately seated cap. | Needs a visible neck or colour change. No invented liquid. |
| `carton` | A box with editable width, height and depth. | A single front cannot establish depth. Check the reported prior or supply a ratio. |
| `mug` | Hollow body and separate swept handle. | The opening must be visible at one side. Do not use the solid studio-contour mask. |

```sh
./prisma fit front.png --mode carton --elevation 18 --side right.png --out out/side-fit.json
./prisma fit front.png --mode carton --side right.png --top overhead.png --out out/three.json
./prisma product front.png --family carton --depth-ratio 0.42 --out out/box
```

A side view is at 90° with the same pitch. If supplied, take the top view
straight down, with +X to the right. The depth estimate assumes nearly
orthographic projections and uses both projected widths and heights. The
top view adds a second estimate; it requires the side image. Do not also set
a depth ratio. Keep a separate 45° view out of all fits. Labels, hidden
closures and artwork are not recovered by these templates.

## Versioned local sessions

Existing `live` JSON lines and the five stateless MCP tools remain available.
Use `./prisma live out/bottle/scene.json --sessions` to get an initial
`id` and revision 0. Substitute the returned ID for `DOC` below, reading one
reply before sending the next request. Retain the latest revision, even
after undo.

```jsonl
{"op":"edit","id":"DOC","revision":0,"adjust":{"cap_scale":0.8}}
{"op":"get","id":"DOC","revision":1,"paths":["parts.bottle_cap.height","parts.bottle_cap.pos.1"]}
{"op":"preview","id":"DOC","revision":1,"width":256,"height":144,"out":"out/cap.png"}
{"op":"undo","id":"DOC","revision":1}
{"op":"redo","id":"DOC","revision":2}
{"op":"save","id":"DOC","revision":3,"out":"out/edited.json"}
{"op":"export","id":"DOC","revision":3,"out":"out/edited.glb"}
{"op":"close","id":"DOC","revision":3}
```

`./prisma mcp --sessions` adds **prisma_session**. Start with
`{"op":"open","subject":"perfume"}`, a native `scene`, or a `reference`
containing the arguments to `prisma_fit` (including a base64 PNG). The
reference variant returns fit diagnostics plus the handle. Reuse the handle
in the same process. **No client paths over MCP**: `save`, `export` and
`preview.out` above are local CLI only. Request `snapshot` for a complete
recipe or `preview` / `render` for inline images. No implicit image on edit.

- `edit` takes exactly one of `set` (existing dotted paths), `adjust`,
  `copy` or `finish`. Example payloads: `"copy":{"source":"bottle","target":"twin","offset":[120,0,0]}`
  or `"finish":{"part":"bottle_cap","name":"blue","change":{"color":[0.1,0.2,0.9]}}`.
  A finish needs an unused material name so siblings keep their material.
- `reframe` is also an edit. Undo and redo retain up to 32 changes.
  New edits clear redo. A stale revision or invalid edit is rejected
  without advancing the revision. `get` reads 1–64 named paths.
- Documents are process-local, not access tokens or durable storage.
  Up to 16 at once; close unused handles. Start at time zero with native
  shapes, no file imports or boolean worker. Save before exiting and reopen
  the saved recipe in a new process.

See [recorded controls](../benchmarks/next/README.md) for the cost of the
three transports, what failed on real photographs and how to compare them.
