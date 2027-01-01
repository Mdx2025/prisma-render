---
name: verify
description: Check Prisma's CPU renderer and Berry POP example without a web service.
---

# Verify Prisma

Run from the repository root. On the MDX fleet, run commands through test-remote.

1. Run `make check` for the C++ core. Expect a PASS covering traversal, normals, PPM and thread determinism.
2. For Berry POP scene changes, run `pnpm --dir examples/berry-pop install --frozen-lockfile --ignore-scripts`, then `make check-demo`.
3. Verify both 640×640 PNGs in `out`: F000 raspberry (401256 triangles), F001 strawberry (324644 triangles). Check framing, leaf orientation, highlights and absence of missing geometry against the references in the example.
4. For viewer changes, run `make preview`, then `node tests/preview.cjs` with Playwright 1.56.1 on NODE_PATH and Chromium installed in the test lane. Compare the front/side pairs in `build/`; check the controls and frame on mobile and desktop. Only `build/preview/` is public.
5. For Knot, run `make check-knot` (Python 3.9+) and follow `docs/knot.md` in a new output directory. Inspect the blue gradient, highlights and one full turn. The OBJ is unposed and contains no lights or material.
6. For Atelier, run `make check-atelier` and `python3 benchmarks/atelier/report.py`. For fresh optical measurements follow `benchmarks/atelier/README.md`.
7. For WebGPU changes, follow `docs/compute.md` and run `python3 tests/check_gpu.py`. A software run with `--allow-software` tests correctness, not GPU speed. For browser changes open the generated offline HTML and check scene selection, rendering, comparison modes and the no-adapter state.
8. For Studio run `make check-studio`. For optional booleans run `make check-csg` after the setup in `docs/studio.md`. For Studio WebGPU use `python3 tests/studio_gpu.py` or add `--allow-software` for validation only.
9. Follow `benchmarks/espresso/README.md` to generate the offline Espresso viewer. Run `node tests/espresso-view.cjs build/espresso/Prisma-Espresso.html` with Playwright 1.56.1. Inspect both finishes and compare the tray, dial and lever in motion. Distinguish Three.js previews from CPU renders.
10. For Photoreal, run `make check-photo` and `python3 benchmarks/espresso/photo/takes.py build/photo --width 96 --spp 8` in a fresh output directory. Check all three outputs and compare Fast against the previous baseline. See `docs/photoreal.md` for full-size frames.
11. For Portrait, run `make check-portrait` and `python3 examples/portrait/render.py --out build/mira` with a new output directory. Compare the front and turn with the neutral fibers and mask views. Use `make benchmark-portrait` for matched CPU measurements. See `docs/portrait.md`.
12. For native creation, run `make check-create`. Inspect the eight [CPU studies and held-out views](../../../benchmarks/create/README.md); check framing, openings, contact, seams and intermediate poses. Keep fitted and unseen views separate.
13. For Studio editor changes run `make check-editor`. Check `?device=cpu` without a browser adapter, scrub Dress and Splash, orbit, export JSON and GLB, and save the Full HD Photoreal PNG. Fit a bottle from a front photo, check the cap seat, fill and undo, then reopen the exported JSON. With Playwright Chromium, run `node tests/bottle-editor.cjs` for a rapid dialog reopen, a rejected level and a valid retry. Compare active shape count with live buffer count across repeated seeks when testing the raster path.
14. For changes to transport, storage or replay, run `make check-advance` and follow the [paired protocol](../../../benchmarks/advance/README.md). Include `python3 tests/check_advance.py --gpu` when Dawn is installed. A software adapter needs `--allow-software` and cannot measure hardware throughput.
15. For the editable product kit, run `python3 benchmarks/advance/kit.py build/kit-check --frames 3`. Inspect the inputs, fourth view, camera frames, report and re-imported GLB. Do not equate silhouette IoU with topology or material recovery.
16. For separated parts, revisioned editing or a changed camera gate, run `make check-next` and `python3 benchmarks/next/bottles.py build/bottle-proof --require-synthetic`. Check the edited cap, fill, seat and 45° view. For WebGPU, add `python3 tests/check_rect.py --allow-software` after Dawn setup; a real adapter is required for timings.
17. For liquid inlets, volume transport or Sol, run the relevant `make check-pour`, `make check-plume` or `make check-face` plus the [corresponding measurement](../../../benchmarks/next/README.md). Distinguish the physical state from pixels and synthetic landmarks from real faces.
18. For product campaigns, run `make check-campaign`. Follow the [landing and swatch protocol](../../../benchmarks/campaign/README.md). Inspect the two macro cuts, compare the three loads at Contact and Lowest point, and check the editor's recipe and inspector downloads. The examples with SVG artwork need librsvg and Cairo.
19. Report the commands and any skipped checks. These are offline files, not a deployment.
