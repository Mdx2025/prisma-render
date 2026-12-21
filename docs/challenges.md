# How to test a new scene

[Prisma](../README.md) · [Existing tests](testing.md) · [Néctar protocol](../benchmarks/nectar/README.md)

[Atelier](../benchmarks/atelier/README.md) now implements the synthetic bottle,
lighting edits and turntable. Matching a **real** bottle to held-out
photographs is still a proposed experiment. A fast frame can
still have the wrong silhouette, an implausible reflection or a flickering edge.

## First challenge: a perfume bottle

Use one model for all three tests. Pick a bottle with a thick glass base,
a metal cap and a printed label. Photograph it from the front, side and
three-quarter view with a scale reference. Reserve one view for evaluation.

| Question | Keep fixed | Inspect and record |
| --- | --- | --- |
| Does the geometry match? | Dimensions, lens and camera pose | Object dimensions, silhouette overlap in each view, holes, non-manifold edges, normal orientation and OBJ reimport scale. |
| Do the materials respond to light? | Model, camera, exposure and color transform | Move one light. Compare the glass base, cap highlights, label detail and contact shadow with reference crops. Show both lighting setups. |
| Does it hold up in motion? | Model, lights, frame rate and exposure | Render one 96-frame orbit at 24 fps. Check for missing or repeated frames, crawling edges, flickering reflections and a jump at the loop. Compare selected frames against higher-sample renders. |

For a loop, compare the transition from frame 95 to 0 with neighboring
transitions. Those two frames should not usually be identical. To check drift,
render the initial pose again after a full turn as a separate control.

## Make the result useful

- Save a commit, scene parameters, seed, compiler and flags, CPU/GPU, thread
  count, resolution, sampling, denoising and output format. Keep input assets
  and reference images separate from generated results.
- Record modeling, acceleration structure construction, rendering, and file
  output separately. Report peak memory and median and p95 frame times for
  sequences. For a still, warm up first, alternate the order and retain all runs.
- For a speed claim, agree on a quality target before timing. Compare matched
  views against the same reference and show crops. If the materials or camera
  cannot be matched, report workflow times side by side, not an equal-quality win.
- For AI agents, give each the same brief and starting files. Count valid first
  outputs, time to the first acceptable render and corrections needed. Test a
  follow-up edit such as changing only the cap, then check what else changed.

## Send a challenge

Include a reference you can share, approximate dimensions, the requested
camera move, output size and duration, and one detail that must survive a
close-up. A useful brief is specific enough that someone else can reject a bad
result: “The lettering must stay legible through the full turn, and the cap
must fit the neck in every view.”
