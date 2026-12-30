# What changed, what was measured

The defaults remain square, CPU, one solid and stateless MCP. [Fit separate
parts](../../docs/parts-and-sessions.md) and [render a rectangular
take](../../docs/animation.md) are explicit choices. These are **controls**,
not a general photo reconstruction result or a ten-second rendering claim.
Base for the original CPU images: [9ad7a67](https://github.com/Mdx2025/prisma-render/commit/9ad7a679d4a84b4cd5b8b27143f1e32929785557).

From the repository root, `python3 benchmarks/next/assess.py` reads the
[archive](results/) without a renderer or a network connection. It checks
counts, paired object identifiers, pose times and summaries, not the pixels
themselves. It reports physical controls separately: nominal volume
versus visible mesh, cloud transport and synthetic landmarks. Add `--require-timing` to fail on the original 0.06 / 64, history-on
48-frame **time** targets. Faster alternatives are reported separately.
A green build validates the implementation, not every research target. Rendered files stay out of this repository. Use fresh output paths.

| Decision | Evidence | What it permits |
| --- | --- | --- |
| A clear bottle from one front | 2/2 synthetic and 2/3 development photos | Opt-in fit, reversible edits and GLB, not a hidden geometry guarantee |
| More families | First set: 11/12 editable, 7/12 shape **and** edits, vs 1/12 before | No replacement of the generic fitter. The joint target was 9/12 and material preference is unscored. |
| Agent transport | 20 scripts × three clients × three fresh runs | Fewer JSON tokens on the wire. Not a measurement of model tokens, task success in the wild or cost. |
| Local model | 720 isolated predictions. Best variant: 10 of 60 correct for each route. | Keep compact edits optional. No 40% model-token saving demonstrated. |
| Rectangular film | Five original CPU PNGs unchanged; separate 16:9 controls | Keep CPU reference and portable GPU path. Do not infer speed from square pixels. |
| Animation | 48-frame CPU screens and actual T4 captures below | Optional resident film. No full four-scene quality and speed qualification. |
| Experimental physics and portrait | Particle and grid controls, known face at two angles | Specific diagnostics, not a general CFD or human reconstruction system |

## One photo, three constructions

```sh
make build/studio
python3 benchmarks/next/bottles.py build/bottles --require-synthetic
python3 benchmarks/next/same_input.py front.png build/comparison --width 768 --spp 128 --workers 12
```

The second command creates its own two synthetic inputs. The last command
requires an external RGB front, identical for all three methods. The
[recorded comparison](results/same-input.json) uses the synthetic perfume
from the [previous contour study](../advance/README.md#unmasked-product-images).
The input digest, recipes' part names and rendered digests are recorded.
A fixed script, **not a model**, supplies materials and a diameter from image
aspect to the existing `Scene.bottle()` baseline. Each front is scored
before a common camera turns 45° for the three renders.

| Route | Front silhouette IoU | Can shorten the cap? |
| --- | ---: | --- |
| Single fitted lathe | 0.9721 | No separate cap |
| Existing generator | 0.8929 | Yes, with centre correction |
| Fitted wall, liquid and cap | 0.9698 | Yes, with centre correction |

A correct front is not the same as a correct model. This fit does not
recover the gold collar or flutes. Shortening a centred cap changes its
bottom by half the length removed (2.025 mm on the generator). The edit
compensates the centre. The 0.1 mm seat tolerance is **in recipe units**.
It does not estimate the physical accuracy of a photograph.

In the [bottle pilot](results/bottles.json) the synthetic control scores
each part separately in a shared frame, including the normally occluded
liquid. Require cap, wall and fill IoU ≥ 0.90 at 0° and ≥ 0.85 at 45°.
Neither the original recipe nor the part masks enter the fit. Check a 20%
shorter cap, unchanged siblings, exact undo, a 5 mm fill increase with
clearance and the GLB geometry round trip. A geometry test does not certify
the appearance of imported glass.

Three real **development** images use [manually recorded row
boundaries](annotations.json), not synthetic IoU. The label file pins
each source by SHA-256. The runner refuses a resized or re-encoded copy
under the same filename. Use the original files with the indicated
names and an environment with Pillow for
JPEG decoding. Compare each input's SHA-256 to `input_sha256` in the
[pilot report](results/bottles.json), including the rejected case. A
thumbnail or recompressed file is another input.
[Homemade limoncello](https://commons.wikimedia.org/wiki/File:Homemade_limoncello.jpg)
and [ylang-ylang oil](https://commons.wikimedia.org/wiki/File:YlangYlangEssentialOil.png)
passed. [Grappa](https://commons.wikimedia.org/wiki/File:Grappa_Tradizione_Nonino_41_deg.jpg)
was rejected: no distinct cap boundary. It remains a failure. Photos are
not redistributed. The additional `front` entry is the known perfume, not
a fourth real test.

```sh
python3 benchmarks/next/bottles.py build/development --require-synthetic \
  --photos photos/Homemade_limoncello.jpg photos/YlangYlangEssentialOil.png \
  photos/Grappa_Tradizione_Nonino_41_deg.jpg \
  --labels benchmarks/next/annotations.json
```

**After the automatic pilot**, test recovery without counting any new
automatic success. On the rejected Grappa front in the editor, supply
the annotated cap and liquid levels (5.7% and 34.3% of image height)
and turn on **Faint glass edges**. The decoded bitmap had 2,048 rows.
Rows 117 and 702 were mapped to 59 and 351 in the 1,024-row mask.
With a nominal 150 mm height this gave a 5.612 mm cap and a liquid
level of 100.101 mm, checked on desktop and touch profiles in Chromium.
They are model dimensions, not physical measurements of this bottle.
With a threshold of 10 the outline itself missed the neck: the
foreground started at row 324, versus 22 at 6. Do not use these
annotations to score or tune the automatic method.

## Hold out the views, not just the labels

The [case lists](cohorts.py) identify images from [Columbia COIL-100](https://www.cs.columbia.edu/CAVE/software/softlib/coil-100.php)
(source archive SHA-256 `fcb4b8b01c0778f416d8d7a09f45082c4f7075cc74743dcddd5c44307bd4afe7`).
Use a private local copy. Family is supplied after viewing fronts; no family
recognition is being scored. Freeze the methods, controls, camera and case
list before seeing the scored views. **Do not refit** after scoring.

| Family | Development | First held-out set | Subsequent diagnostic set | Baseline |
| --- | --- | --- | --- | --- |
| Capped container | 26, 71 | 5, 24, 61, 92 | 50, 70, 72, 95 | lathe |
| Carton | 46, 67 | 1, 31, 54, 79 | 39, 84, 96, 98 | hull |
| Mug or jug | 10, 45 | 16, 43, 59, 81 | 11, 89, 97 | auto |

```sh
# fronts/ contains only objN__0.png; views/ contains 0, 45 and 90.
python3 benchmarks/next/holdout.py fit fronts build/fits
python3 benchmarks/next/holdout.py score views build/fits --out build/scores.json
# Separate question, with the 90 degree image supplied as additional input:
python3 benchmarks/next/assisted.py coil-100 build/side.json
```

Use `--followup` on each invocation for the second set. Nominal elevation
18°, dark background threshold 12, common normalized silhouette canvas of
160 × 160. Require IoU ≥ 0.85 at 45° and 90° (90° diagnostic only for
containers) and preserve a functional handle opening. A shape score cannot
prove recovery of unlabelled visible parts. Edits require three successes,
including undo: seated cap/finish/camera, depth/finish/duplicate or
body-and-handle rotation/isolated handle finish/camera. See the per-object
[results](results/holdout.json) including rejections and per-view scores.

- **First set:** the joint successes were four containers, one box and two
  mugs. The existing method had four editable, one joint. Three missing
  box depths cannot be treated as observations.
- **Separate diagnostic:** [6/11 joint, 11 editable](results/followup.json),
  versus 0/11 joint. Not a repeat on the first set or a replacement for it.
  A proposed top-edge estimate belongs to the benchmark, not the fitter.
- **Assisted only:** with a side photograph all four boxes in
  [each](results/assisted.json) [set](results/followup-side.json) cleared
  0.85 at 45°. Three synthetic controls also use top views. COIL provides
  neither those top views nor the second lighting condition. Do not add
  assisted successes to either single-view numerator.
- **Material preference: unknown**, not zero or an automatic pass. Require
  two independent judges, two held-out lights and a control photo per light.
  Randomize A/B positions. A product counts only for four preferences for
  the new material; ties or disagreement do not count. Target 10/12.

### Collecting material preferences

`materials.py` prepares and scores this experiment without substituting
automatic image metrics for votes. In a separate study directory, put
non-interlaced RGB8 PNGs in `ID/{first,second}/{photo,existing,parts}.png`
for each numeric ID from the first set. Use the same geometry, framing
and exposure for both renders; change only the finish. The operator must
verify the source photos and lighting, remove identifying metadata,
and ensure the reviewers work independently.

```sh
python3 benchmarks/next/materials.py prepare local-study build/ballots
# Only after both independent ballots have been returned:
python3 benchmarks/next/materials.py score build/ballots
```

Keep `private.json` out of both review packages. Each reviewer receives
only their own directory (`one` or `two`), in independently shuffled order.
Each reviewer can open **index.html** in that directory offline, compare
each pair against the reference, enter a distinct pseudonymous code and
download their `votes.json`. Choices are in memory until download. Replace
only that reviewer's blank file with their returned ballot. Alternatively
fill in the JSON directly (`reviewer`, and a `choice` of `A`, `B` or `tie`
per slot). Do not reorder slots or edit the `ballot` field. Scoring checks
the picture order and hashes, and rejects exchanged, incomplete or
duplicate-code ballots. A code cannot authenticate a reviewer.
The unit test uses temporary colour chips; it is **not** material evidence.

## Editing transport

```sh
# Optional --tokens uses tiktoken 0.14.0, o200k_base. No model call.
python3 benchmarks/next/agents.py --out build/edits.jsonl --runs 3 --tokens
```

The [180 records](results/agents.jsonl) start with **already split models**.
A deterministic client rotates order, uses subject and set where applicable,
opens clean processes, checks the resulting recipe against the same target
and requests the actual views on tasks 10 and 18. Time includes client work.
Reopen, cancellation, stale revision, invalid geometry and isolated material
edits are also covered by `make check-next`. These are not agent reasoning
trials. Deterministic pass counts say nothing about the number of turns an
LLM will take.

| Client | Correct | Request + reply tokens | Returned images |
| --- | ---: | ---: | ---: |
| Stateless MCP | 60/60 | 182,295 | 75 |
| Live | 60/60 | 15,359 | 12 |
| Local sessions | 60/60 | 7,754 | 12 |

The best previous wire cost per success was live. Sessions used 49.5% fewer
wire tokens; the longest simple change was 224 bytes round trip, below
2,048 bytes. With local file loads charged as text as well the reduction
shrinks to 9.8%. Inline base64 is counted as wire text, not as model vision
tokens. The 12 requested local previews account for 24,459 PNG bytes per
local route. This replay measures no model usage, cache discount, billing
reduction or latency win over live. In particular the 40% **model** target
is evaluated separately below.

A [second complete replay](results/agents-replay.jsonl) with the release
client and CPU worker matched all 180 target hashes, requested images and
call counts. The measured totals are not constants: live sent 15,360
tokens in this run, sessions 7,748, MCP 182,295 (49.6% less for sessions
than live). Random session handles change tokenization even at fixed byte
length. Live and MCP include response times on the wire. The checker
allows these variable fields, not changes to calls, loaded files,
expected documents, requested frames or simple edit limits.

### Grading real client trials

```sh
make build/studio
python3 benchmarks/next/usage.py --prepare build/assignments.jsonl
# The observing client runs each assignment in isolation, in file order.
python3 benchmarks/next/usage.py --score build/observations.jsonl
```

These commands neither contact a provider nor start models. Separate
the model under test from the observer. Show only the current prompt,
the input and the selected tool surface. Allow the same client to hold
and save scenes for all methods. Avoid exposing other arms, results,
target recipes, code for the grader or the other trials. Keep transcripts,
billing exports, tool traffic and the requested images for audit. Never
put API keys, provider session IDs or credentials in the results.

Write exactly one JSON object per assignment (180 lines). The observer
copies `task`, `trial`, `method`, `source` and records:

- A unique non-secret `run` label, common nonempty strings for `model`,
  `policy`, `budget` and `currency`, and `outcome` (`finished`, `failed`
  or `timeout`). Start a clean session for every row.
- Integer `input_tokens` (including cached input), `cached_tokens`,
  `output_tokens`, `cost_micros` in millionths of the stated currency,
  `image_micros` included in that cost, `images` returned, tool `calls`,
  `elapsed_ms` and `max_edit_bytes` (largest compact request plus reply,
  excluding load, save and image delivery). Include retries, startup,
  client overhead and failed attempts. Missing usage is not zero.
- `steps`: one observed `{"event":"change","scene":...}` per requested
  checkpoint, with the actual complete saved Studio model, **not** a
  claimed success. Use `undo` when restoring a previous checkpoint,
  `reopen` after a fresh process loads a saved file, and `reject` for
  the invalid radius. Record the scene even after rejection. The camera
  operations for 10 and 18 each have two checkpoints; label the return
  in 10 as `undo`. For failed runs record any completed checkpoints.
  `views` is an ordered array of the requested PNG SHA-256 hex digests
  (two on tasks 10 and 18, otherwise empty). Use Fast CPU at 32 × 32,
  two spp, depth one, time zero and the same worker for grading.

The scorer compares every checkpoint to the scripted changes, checks
the schedule and usage counters, independently renders the expected
views in order, and charges all attempts per success. A fabricated digest
or reversed pair fails even if the final document is correct.
Count cached tokens once. Compare with every incumbent tied for lowest
tokens per success. Require at least 40% fewer, no fewer successes,
no greater total cost and no violations of the session payload or image
rules. No saving is inferred without successes on both sides. The
observer must verify the prompts, actual restarts, image content and
metering; the scorer cannot authenticate receipts. Tests use fictional
counters to check accounting, not to establish savings.

#### Optional local language control

`predictions.py` sends a single ChatML prompt to a local, CPU-only
[Qwen2.5-Coder 1.5B Instruct Q4_K_M file](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/tree/f86cb2c1fa58255f8052cc32aeede1b7482d4361)
and stores the reply. It cannot run the reply. Download the weights
separately, following the publisher's terms. The program verifies SHA-256
`cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046`
before loading. Use llama-cpp-python 0.3.19 (source distribution SHA-256
`6816e4a0a74ae9a356e7a0546e13147543f01f695c86a28d940e4b86519acf13`).
The weights and inference engine are not part of Prisma.

```sh
python3 benchmarks/next/predictions.py model.gguf build/full.jsonl
python3 benchmarks/next/predictions.py model.gguf build/brief.jsonl --brief
python3 benchmarks/next/predictions.py model.gguf build/guided.jsonl --brief --structured
python3 benchmarks/next/predictions.py model.gguf build/catalog.jsonl --brief --structured --catalog
for input in full brief guided catalog; do
    python3 benchmarks/next/observe.py build/$input.jsonl build/$input
    python3 benchmarks/next/usage.py --score build/$input/observations.jsonl
done
```

Each run uses 20 requests, 3 seeds and 3 routes. The model has no
tools. Only the prompt of the current row is visible to it. Reset
context and KV state every time, use the JSON grammar and at most 240
output tokens. `--first` (inclusive) and `--end` (exclusive) let the same
schedule be split across processes. Concatenate the complete JSONL shards
in order, never selecting a best reply. Changing CPU or runtime settings
may change the output, even with pinned seeds.

**Two inputs.** Send the same original recipe in full to all three arms.
Separately, let all three clients use the same first page of the editing
brief. This is a sensitivity check for clients that can keep a document
locally, not a permission withheld from the incumbents. No page or
properties are selected based on the correct answer. The editing
vocabulary is frozen: relative dotted-path patches and a small set of
client operations, plus anchored cap scaling and absolute liquid height
in the proposed session arm. The incumbent methods model the old API,
not later improvements to live. There is no second turn for feedback,
retry or requesting another page.

**Independent replay.** `observe.py` validates the input digest and sends
only bounded edits to each actual transport, never paths derived from a
reply. The observer checks the resulting documents and requested images.
Token counts are from the local engine, not the wire tokenizer. The
inference timer excludes the one-time engine load. Client time includes
the independent audit reads. Cost records refer only to incremental API
charges ($0); CPU time is not free. A compact message is not a success if
the edit is wrong. Do not infer conversational use or billing from these
trials.

**Four local trials, not a pooled test.** Each input condition repeats the
same 20 requests with three seeds per method. Total tokens below include
failures and truncated generations. Each success includes all intermediate
steps and any requested PNG. Both briefs with extra rules use exactly
the same prompts and input lengths as the plain brief. One adds only
[the edit grammar](edits.gbnf). The exploratory [catalog](catalog.py)
also limits property names to those in the page. It never reads the task,
chooses a target property, or fills in numbers. Names may still be wrong;
a correct name alone is not a correct edit. Freshly created names do not
become new options within the same prediction. The catalog was designed
after inspecting errors in the syntax-only run. It is not a new blind test.

| Input | Route | Correct / 60 | Input + output | Tokens per success | Truncated |
| --- | --- | ---: | ---: | ---: | ---: |
| [Full](results/cpu-full.json) | mcp | 0 | 114,668 | undefined | 3 |
| [Full](results/cpu-full.json) | live | 0 | 114,668 | undefined | 3 |
| [Full](results/cpu-full.json) | session | 0 | 115,086 | undefined | 2 |
| [Brief](results/cpu-brief.json) | mcp | 0 | 37,877 | undefined | 4 |
| [Brief](results/cpu-brief.json) | live | 0 | 37,877 | undefined | 4 |
| [Brief](results/cpu-brief.json) | session | 0 | 38,753 | undefined | 5 |
| [Brief + grammar](results/cpu-guided.json) | mcp | 9 | 36,336 | 4,037.3 | 0 |
| [Brief + grammar](results/cpu-guided.json) | live | 9 | 36,336 | 4,037.3 | 0 |
| [Brief + grammar](results/cpu-guided.json) | session | 9 | 36,888 | 4,098.7 | 0 |
| [Brief + field names](results/cpu-catalog.json) | mcp | 10 | 37,453 | 3,745.3 | 6 |
| [Brief + field names](results/cpu-catalog.json) | live | 10 | 37,453 | 3,745.3 | 6 |
| [Brief + field names](results/cpu-catalog.json) | session | 10 | 37,795 | 3,779.5 | 5 |

**No 40% model saving.** With plain JSON neither input produced a
successful end-to-end edit. On the brief plus grammar, sessions cost
1.52% more tokens per successful task than either incumbent. With the
catalog they cost 0.91% more. Each pair of incumbents received identical
prompts and the same seeds; their matching counts are not independent
replications. The prompt for sessions includes two extra bottle operations.
The short brief reduces input length in all arms, not just sessions.

All generations used the model, engine version and budget above. Within
each condition all three methods ran on the same CPU host. The constrained
runs used a second host and a separately compiled wheel. Compare arms
within each condition, not cross-host timings. A runtime limit interrupted
the full recipe run after 33 rows; the same host and wheel completed ranges
[33, 72) and [72, 180). No completed prediction was selected or discarded
in that schedule. The linked summaries record the prompt and prediction
digests, tokens, failures and call counts without publishing raw model output.

## Square regression and rectangular controls

Run `make check-next` and, with [Dawn](../../docs/compute.md) installed,
`python3 tests/check_rect.py --allow-software`. Software devices are for
correctness only. The controls exercise a circle and four corner markers,
off-axis projections, true row counts, motion, filtered films and rejection
of incompatible requests. Do not stretch a square image into 16:9.
[Five original CPU comparisons](results/square.jsonl) at 1080 × 1080,
192 fixed samples, against 9ad7a67 gave five identical PNGs. Both the
[second round](results/square-final.jsonl) and the
[release run](results/square-release.jsonl) reproduced the same five
digests with optional deformation history off.

An [alternate build](results/square-alternate.jsonl) also matched all five
base/candidate pairs. An additional assertion comparing these PNGs across
hosts **failed**: even the base commit produced different files for all
five scenes on Linux 6.8 / glibc 2.39 and Linux 7.0 / glibc 2.43.

The [14 input files](results/square-inputs.sha256), including the two
OBJ meshes and their materials, were byte-identical between hosts.
We recovered all 20 PNGs, checked each against its digest and compared
the [decoded RGB8 values](results/square-pixels.json) between hosts.
Of 17,496,000 channels, **85 differed by one level**, none by more.
That is 41 in Lens, 24 in Field, 6 in Bloom, 5 in Wish and 9 in Tide.
This was not just a change in PNG encoding. The compiler, CPU tuning
and runtime libraries were not varied independently. Require identity
within each build environment; do not infer cross-host identity or
speed from one pair per case. The separate
[three-frame CPU screen](results/fhd-cpu-screen.json) is 1920 × 1080.

To repeat the square check from a fresh checkout with the base commit
available, compile both workers on the **same host**, using the same flags
and Python client. Each `--job` takes both a scene and its lighting file.
The Bash array keeps these pairs intact. Each pair actually renders two
images; a failed invocation with no pairs is not evidence of parity.

```bash
set -euo pipefail
base=9ad7a679d4a84b4cd5b8b27143f1e32929785557
mkdir -p build/reference
git archive "$base" Makefile include studio examples/compute/stream.hpp |
  tar xf - -C build/reference
make -C build/reference build/studio
make build/studio
python3 benchmarks/advance/originals.py
sha256sum -c benchmarks/next/results/square-inputs.sha256
jobs=()
for scene in Lens Field Bloom Wish Tide; do
  jobs+=(--job "build/originals/$scene.json" "build/originals/$scene-lit.json")
done
python3 benchmarks/advance/paired.py --base build/reference/build/studio \
  "${jobs[@]}" --format png --out build/compat --width 1080 --spp 192 \
  --workers 16 --warmup 0 --runs 1 | tee build/compare.jsonl
```

To compare two environments, retain both `compare.jsonl` files and both
`compat` directories under different names. This checks each file from
both pairs before computing cross-host differences.

```sh
python3 benchmarks/next/square_pixels.py \
  first/compare.jsonl first/compat second/compare.jsonl second/compat
```

### Keep parity and reconstruction error separate

```sh
python3 benchmarks/next/takes.py --width 160 --height 90 --frames 48 --workers 12 --out build/screen
python3 benchmarks/next/receipts.py build/screen/field.json --out build/field-report.json
# More expensive: fixed and adaptive, matched 4 poses, plus independent references.
python3 benchmarks/next/takes.py --cases field --width 1920 --height 1080 --workers 12 \
  --first 24 --frames 4 --modes adaptive fixed reference repeat --out build/matched
# Supply the directory containing evidence.json and the original B0 PNGs:
python3 benchmarks/next/receipts.py build/matched/field.json \
  --capture build/wide --out build/parity.json
```

- **Device parity** uses the same camera, worker build, time, sampling
  parameters and history. Require RGB8 RMSE ≤ 1 and ≥ 99.5% of channels
  within two levels on every frame. Neither criterion certifies convergence.
- **Sampling quality** uses a different seed (229), 256 spp, no history or
  denoiser. Check a second reference with seed 719 for noise. Evaluate
  RGB8 RMSE, edge error and RMS change of the signed residual between
  consecutive poses, not a frame difference that confuses motion with
  flicker. The relative gate allows up to 5% more error than fixed 192 spp
  on *each* median and nearest-rank P95. The strict screen separately asks
  for maximum RMSE ≤ 2.5, edge ratio 0.80–1.15, median residual change ≤ 2
  and maximum ≤ 3.5. No threshold is relaxed when the reference is noisy.
- The [deforming field](results/field.json), [clock](results/clock.json),
  [glass](results/perfume.json) and [filaments](results/micro.json) each
  contain six 48-frame CPU runs at **160 × 90**. Two shutter slices, 0.42
  exposure, 24 fps. Ablate history and filtering separately. All four
  adaptive runs passed the six relative comparisons. None passed the strict
  screen; even paired independent references failed it. This does **not**
  establish Full HD quality or flicker-free output.

#### Stable vertex order, not a general optical flow

Use `--temporal --vertex-history` in Studio for an optional second
source of correspondences. Only native cloth, membranes and magnetic
surfaces with unchanged simulation inputs are eligible. Interpolate the
hit triangle in the old pose instead of looking up the same BVH face
number. The history filter still checks depth and normals; the final
blend also uses current variance because specular highlights do not have
to move with the surface.

```sh
python3 benchmarks/next/takes.py --cases field --modes reference fixed vertex \
  --width 288 --height 162 --frames 48 --spp 48 --ref-spp 256 --workers 8 --out build/motion
python3 benchmarks/next/receipts.py build/motion/field.json --out build/motion-check.json
```

Compare 48 poses, 24 fps, two shutter slices, identical
first PNG. At 48 spp on the CPU, use the rigid history as baseline and
the 256-spp image at another seed as the reference. This is not the
192-spp sampling or the hardware timing gate. The screen for this
experiment was at least 1% less median temporal residual change and
at most 5% regression on any of six median and P95 values.

| Control | Median RGB error | Median edge MAE | Median temporal change | Temporal P95 |
| --- | ---: | ---: | ---: | ---: |
| [160 × 90](results/vertex-160.json) | 11.274 → 11.212 | 22.945 → 23.034 | 11.450 → 11.143 | 18.679 → 18.107 |
| [288 × 162](results/vertex-288.json) | 10.535 → 10.422 | 23.549 → 23.075 | 11.232 → 10.804 | 17.073 → 16.517 |

Following vertices without extra damping improved the 160-wide temporal
median by 4.2% but worsened edge error by 4.2%. With the variance blend,
the improvement was 2.7% at 160 and 3.8% at 288; median edge error
changed by +0.39% and −2.01%, respectively. At 288, minimum edge
contrast still dropped from 0.592 to 0.573. Neither resolution met the
absolute quality targets. The option stays off by default.

#### How many samples does a reference need?

At 160 × 90, restart at frame 24 and measure through 27, with no earlier
history. The candidates have history, a 192-sample budget, and either
fixed sampling or adaptive 0.06 / 64. Only the references change. Average
independent batches of 256 **before** applying the display curve, using
seeds 229 + 1009j for one pool and 719 + 1009j for the other. Compare the
pools, too. At j=0 the eight reference PNGs per scene reproduce the
earlier unfiltered controls exactly. Each larger pool includes the smaller
one; these are not independent repeats at different budgets.

| Scene | Maximum RGB8 RMSE between the two reference pools at 256 / 1,024 / 4,096 spp | Maximum adaptive RMSE vs first 4,096 pool | Absolute pass at 4,096: repeat / fixed / adaptive |
| --- | ---: | ---: | --- |
| [Field](results/precise-field.json) | 6.461 / 3.252 / 1.699 | 5.680 | yes / no / no |
| [Perfume](results/precise-perfume.json) | 3.543 / 1.854 / 0.987 | 2.177 | yes / yes / yes |
| [Clock](results/precise-clock.json) | 5.110 / 2.548 / 1.352 | 5.287 | yes / no / no |
| [Filaments](results/precise-micro.json) | 11.000 / 5.605 / 2.801 | 7.983 | no / no / no |

The adaptive images stayed within the relative margin at all three
reference budgets in each scene. For glass, even the two 1,024-spp pools
agree within the absolute limits and both candidates clear them. In the
field and clock, cleaner references alone do not close the gap. At 4,096
even the two filament references miss the absolute limits. For filaments
we then extended both pools to **16,384 spp**. The first three checkpoints
matched exactly. The independent pair now passed (maximum RGB8 RMSE
1.403, peak residual change 1.986), while the adaptive candidate still had
maximum RMSE 7.801. It stayed within 5% of fixed sampling, but neither
192-sample method met the strict limits. This four-pose probe does not
certify the 48-frame sequence at either resolution.

```sh
python3 benchmarks/next/convergence.py build/noise --case micro --passes 64
```

#### Independent Full HD controls

For [Field poses 24–27](results/fhd-matched.json) we also have the actual
1920 × 1080 CPU controls. Four frames, hence only three differences. The
medians below include all four poses; in each row the comparison image
is 256 spp, seed 229, without history or denoising.

| Run | RGB8 RMSE | Edge MAE | Change in residual |
| --- | ---: | ---: | ---: |
| Fixed 192, seed 0 | 4.709 | 16.875 | 5.642 |
| Adaptive up to 192, seed 0 | 4.712 | 16.868 | 5.654 |
| Second independent 256, seed 719 | 5.320 | 13.140 | 5.953 |

Adaptive passed the six relative tests here too. None passed the
absolute tests, not even the independent pair. The minimum edge ratio
for adaptive was 0.655. Shared seeds, smoothing and noisy independent
references can mask lost detail. Do **not** use these controls to certify
an entire sequence or to infer fidelity from device agreement.

At matched sampling each frame passed the CPU/GPU parity limits, both
[paged](results/t4-parity-newwide.json) and
[resident](results/t4-parity-resfield.json). Worst RGB8 RMSE: 0.0076 or
less paged, 0.024 or less resident. Peak channel differences: 4 and 17.
These comparisons used the same worker on both devices, identified in
each report. A no-history CPU range may be compared against the same
poses within a longer no-history GPU take. Temporal comparisons must
start at the same pose, so neither side gets an unseen history. They are not a comparison between different sample budgets.

[Frames 44–47](results/fhd-tail-field.json) are a second, harder
Full HD interval for Field. No history for either candidate. Median
RMSE 6.359 fixed, 6.337 adaptive 0.16 / 32, 7.684 for the independent
reference pair. All six relative gates passed; the absolute ones did
not. [Device agreement](results/t4-parity-tail-field.json) held on all
four images (worst RMSE 0.033, minimum 99.999% within two). The peak
channel error of 29 illustrates why that does not mean identical pixels.

#### Lower budgets are different images

[The four-pose Full HD sweep](results/fhd-sweep.json) tests history
off at noise thresholds 0.06, 0.08, 0.10 and 0.12 with at least 64
samples at edges, then 0.12 and 0.16 with at least 32. All six passed
the relative 5% limits against both fixed 192-sample controls, with and
without history. None cleared the absolute thresholds. From the first
to last alternative, the median of the frame-average samples per pixel
fell from 93.4 to 62.7. At 0.16 / 32, median RMSE was 4.755, edge MAE
16.932 and residual change 5.721. Other poses can be much harder.

For the small, full-length sweep, run
`python3 benchmarks/next/budgets.py build/budgets --workers 12`. For
existing Full HD PNGs use `--compare CONTROL_JSON PREFIX_DIR` on the same
command. The control contains reference, repeat, fixed and adaptive;
`PREFIX_DIR/without` holds the fixed no-history take, and
`PREFIX_DIR/sample1` through `sample6` hold the six adaptive alternatives,
in order. Each is a complete take directory from `takes.py`, at the
same resolution, starting pose, sample cap, shutter and frame count.

#### Each scene has its own limit

At 160 × 90, choose the smallest median number of samples among the
settings that pass **all six** relative checks against fixed sampling
both with history and with the candidate's history policy. Use all
48 poses. This is a screen on the CPU to select a larger experiment,
not an acceptance test on another resolution or device.

| Subject | Noise / edge floor, no history | Median samples/pixel | First rejected alternative |
| --- | ---: | ---: | --- |
| [Field](results/sweep-field.json) | .16 / 32 | 87.6 | None in this grid |
| [Glass](results/sweep-perfume.json) plus [intermediate values](results/refine-perfume.json) | .13 / 32 | 82.7 | .135 / 32 |
| [Clock](results/sweep-clock.json) | .08 / 64 | 86.9 | .10 / 64 vs. matched history |
| [Filaments](results/sweep-micro.json) | .16 / 32 | 80.1 | None in this grid |

The profile for the clock would be too aggressive if selected against
the history-on run alone. Changing temporal accumulation also changes
the baseline. Fewer samples cannot by themselves predict frame time.

#### Clock and filaments at full size

Use the profiles above on CPU for poses 24–27 at 1920 × 1080. Keep
history **off** for all four methods. Each cell shows the median over
four poses (three pairs for the change in residual). The reference is
again 256 unfiltered samples, seed 229. The second reference uses 719.

| Scene | Method | RGB8 RMSE | Edge MAE | Change in residual |
| --- | --- | ---: | ---: | ---: |
| [Clock](results/fhd-clock.json) | Fixed 192 | 3.435 | 16.404 | 4.593 |
| Clock | Adaptive .08 / 64 | 3.560 | 16.426 | 4.769 |
| Clock | Second reference | 4.028 | 13.297 | 5.310 |
| [Filaments](results/fhd-micro.json) | Fixed 192 | 9.110 | 17.555 | 12.818 |
| Filaments | Adaptive .16 / 32 | 9.201 | 17.496 | 12.962 |
| Filaments | Second reference | 10.447 | 15.615 | 14.759 |

Both adaptive profiles passed all six relative tests. No row passed the
absolute screen. In particular the minimum edge ratios for the adaptive
runs were 0.417 and 0.437. This is not a speed result for a physical GPU.

```sh
python3 benchmarks/next/takes.py --cases clock --width 1920 --height 1080 \
  --workers 12 --first 24 --frames 4 --modes fixed adaptive reference repeat \
  --no-history --noise .08 --edge-samples 64 --out build/clockwide
python3 benchmarks/next/receipts.py build/clockwide/clock.json --out build/clock-screen.json
# For filaments use --cases micro --noise .16 --edge-samples 32 in a fresh directory.
```

#### Glass: a fast failure

With the same four Full HD poses, compare each **no-history** glass
alternative to fixed sampling without history. Each statistic measures
error against the independent 256-sample control, not device parity. See
[the seven candidates](results/fhd-glass-sweep.json), including failures.

| Noise, 32 edge samples | Median samples per pixel | Median RGB8 RMSE | Median edge error | Median residual change | Six relative limits, 4 poses | Same six, 48 poses at 160 × 90 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Fixed | 192 | 2.733 | 14.782 | 1.897 | Baseline | Baseline |
| .120 | 82.9 | 2.824 | 15.028 | 1.931 | Pass | Pass |
| .130 | 75.3 | 2.835 | 15.087 | 1.939 | Pass | Pass |
| .135 | 72.0 | 2.843 | 15.118 | 1.942 | Pass | Miss |
| .140 | 69.1 | 2.848 | 15.146 | 1.946 | Pass | Miss |
| .150 | 63.9 | 2.861 | 15.230 | 1.953 | Pass | Miss |
| .155 | 61.7 | 2.867 | 15.269 | 1.955 | Pass | Miss |
| .160 | 59.9 | 2.872 | 15.293 | 1.962 | Miss | Miss |

The .16 median colour error increased by **5.08%**, over the 5% limit.
The .13 setting used the fewest samples of the candidates passing both
screens. It does not meet the absolute limits. Use .13 for a follow-up
timing, not .16 as a quality-preserving shortcut. A small screen can
veto a candidate; it cannot qualify all 48 Full HD poses. The glass and
field need not have the same budget.

[Initial glass sweep](results/sweep-perfume.json) and
[follow-up](results/refine-perfume.json) used the same four control
image sets. For the latter use `python3 benchmarks/next/budgets.py
build/glass --cases perfume --refine`. For the wide comparison, give
`python3 benchmarks/next/budgets.py build/glass-wide.json --glass` the
paired reference JSON followed by all no-history fixed/adaptive JSONs
from `takes.py` on that same pose range. Include exactly one fixed take.
All must still have their original PNGs. The independent references must
be separate, not estimated by extrapolating a low-sample image.

### What the GPU changed

These are captures on a physical NVIDIA T4, two host vCPUs, Vulkan via
Dawn. See each `t4-*.json` file for the worker and shader digests at the
time of capture. These include intermediate experiments, not a claim that
all were produced by one binary. Use explicit `gpu` for new measurements;
a software adapter, fallback, reused frame or different output invalidates
a paired hardware timing. Install the optional WebGPU dependencies first.

```sh
python3 benchmarks/next/hardware.py build/check --width 192 --height 108 --spp 24 --frames 2 --pairs 1 --cpu
python3 benchmarks/next/hardware.py build/batch --width 512 --height 288 --spp 48
python3 benchmarks/next/hardware.py build/traversal --width 512 --height 288 --spp 48 --replay
python3 benchmarks/next/hardware.py build/wide --width 1920 --height 1080 --spp 192 \
  --first 24 --frames 4 --adaptive --single --pairs 1
python3 benchmarks/next/hardware.py build/full --width 1920 --height 1080 --spp 192 \
  --first 0 --frames 48 --adaptive --resident --single --pairs 1
```

- [Two CPU/paged GPU poses](results/t4-parity.json) matched exactly at
  192 × 108. [Resident](results/t4-resident-parity.json) and
  [adaptive resident](results/t4-resident-noise.json) checks met parity,
  not bit equality.
- The [1080-square film](results/t4-square.json) ran 3,456 compute
  dispatches in 216 compute submissions per frame. Warm median 19.54 s.
  In the [three alternating pairs](results/t4-queue.json) at 512 × 288,
  batching changed submissions from 108 to 8. The process medians fell
  from 6.087 to 5.807 s but the warm medians went from 1.620 to 1.658 s.
  No sustained speedup was shown by queue grouping alone.
- [One versus two traversal queries](results/t4-cost.json), same pixels:
  0.761 vs 1.452 s per warm compute pass, 1.928 vs 2.581 s per warm
  frame. [Clock](results/t4-cost-clock.json) gave 2.916 vs 5.890 s per
  pass and 3.783 vs 6.605 s per warm frame. For [glass](results/t4-cost-perfume.json)
  the corresponding pairs were 1.505 vs 2.824 s and 2.082 vs 3.306 s.
  [Filaments](results/t4-cost-micro.json) took 7.995 vs 16.171 s per
  pass and 10.398 vs 18.554 s per warm frame.
  This is a perturbation in a temporary shader, **not** the fraction of time in the production BVH or proof of hardware RT benefit.
- Adaptive selection and spatial filtering on the [resident
  film](../../docs/compute.md#resident-film) cut example Field readback
  from 796,262,400 to 33,177,604 bytes. The next step specialized the
  shader for features actually in a scene. If the packet features change,
  use the generic path. Compare the small two-slice poses above before
  changing devices, drivers or the supported feature set.

Warm **total seconds per frame** on individual 1920 × 1080 takes, poses
24–27. Omit the first pose from the warm median only. Max 192 spp,
noise 0.06, 64 edge samples, two slices, history enabled. These short
measurements include no three-pair speed claim.

| Scene | Paged | Resident | Resident + specialization |
| --- | ---: | ---: | ---: |
| [Field](results/t4-wide.json) | 31.13 | [11.06](results/t4-resident-field.json) | [8.61](results/t4-specialized-field.json) |
| [Clock](results/t4-clock.json) | 89.59 | [26.41](results/t4-resident-clock.json) | [26.06](results/t4-specialized-clock.json) |
| [Perfume](results/t4-perfume.json) | 51.94 | [21.90](results/t4-resident-perfume.json) | [17.65](results/t4-specialized-perfume.json) |
| [Filaments](results/t4-micro.json) | 323.89 | Not isolated | [88.68](results/t4-specialized-micro.json) |

For the first three scenes the specialized and generic resident outputs
were identical for all 12 poses. Paged vs resident was not bit-exact;
inspect the [clock](results/t4-difference-clock.json),
[field](results/t4-difference-field.json), [glass](results/t4-difference-perfume.json) and
[filaments](results/t4-difference-micro.json) for local peak errors in
addition to RMSE. On filaments, the maximum difference reached 44 levels
despite a worst-frame RMSE of 0.067 or less. This last comparison uses
two different worker builds; it does not isolate one shader change.
More speed on these scenes does not imply a portable OptiX or Metal result.

No-history, 192-sample cap, **including** cold start in the median.
Full HD poses 24–27 only. Times in seconds; the 95th percentile in four
frames is the maximum. Each link in the third column gives per-frame
device records, not an extrapolation to 48 frames.

| Scene | Noise / edge samples | Median | Maximum | Parity against CPU at the same settings |
| --- | --- | ---: | ---: | --- |
| Field | 0.10 / 64 | [8.394](results/t4-trial-nohistory.json) | 9.314 | [4/4](results/t4-parity-prefix3.json) |
| Field | 0.12 / 32 | [6.622](results/t4-trial5.json) | 8.238 | [4/4](results/t4-parity-prefix5.json) |
| Field | 0.16 / 32 | [5.841](results/t4-trial6.json) | 6.926 | [4/4](results/t4-parity-prefix6.json) |
| Perfume | 0.12 / 32 | [9.170](results/t4-perfume5.json) | 10.791 | [0/4](results/t4-parity-glass5.json), original floor |

The original GPU missed the glass parity target at both
[.12](results/t4-parity-glass5.json) and [.16](results/t4-parity-glass6.json).
Four pose comparisons per setting, not eight different
poses. At least 99.5% of channels were within two, but RMSE
was **above 1 on every pose**. Changing the adaptive threshold could
not resolve the difference.

A smaller regression now in `tests/check_rect.py` isolates the contact:
render a real glass base resting on the floor, in a frame with two shutter
samples and a liquid behind the wall. The initial BVH distance is a strict
upper bound (an already hit floor), not another triangle to consider for
a tie break. On the software adapter, changing the precision of Snell's
law alone left RMSE at 1.079. Making the initial bound exclusive and
correcting floor division brought it to 0.069 with the original refraction
code. Keep equal-distance triangle candidates **after** the first hit.
The software experiment tests correctness, not speed.

At the selected 0.13 / 32 setting, [the original T4](results/t4-parity-glass13.json)
also missed the target on all four poses (24–27). Keeping the CPU
worker, exposure and sampling unchanged, [the corrected shader](results/t4-parity-contact13.json)
passed all four. Worst RMSE fell from 1.030 to 0.120 and the peak single
channel difference from 120 to 24. At least 99.962% of channels were
within two in each corrected image. The [short run](results/t4-contact13-time.json)
took 46.51 s from launch to last PNG, including an 18.33 s cold first
frame. This is a **parity** check, not a 48-frame timing or a claim that
these four images meet the absolute quality screen.

[Another four poses, 44–47](results/fhd-tail-perfume.json), used the same
.13 / 32 profile. The six relative limits held (median RMSE 2.949 fixed,
3.051 adaptive); the independent controls measured 3.616 against each
other, too noisy for absolute qualification. [CPU vs T4](results/t4-parity-tail-perfume.json)
passed in all four poses, worst RMSE 0.124 or less and more than 99.96%
of channels within two. These eight checks of the corrected glass shader
do not replace repeating the full take.

### Where the time goes

Warm medians in **milliseconds**. These are independently measured spans,
not an additive breakdown. In particular, waiting for a copy overlaps GPU
work. `Pack` prepares the scene packet, `record` includes host submission
and `passes` uses timestamp queries across all compute passes, including
selection, compaction, tracing and filtering. PNG includes the write.
The first four rows omit one cold pose from **48** each. The last two
are the three warm poses from the short specialized runs, not full takes.

| Scene and noise | Update | Pack | Upload (host) | Record | Passes (GPU) | Last wait + copy | Ingest | History | Display | PNG | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Field .06 | 105 | 230 | 80 | 2 | 7456 | 3764 | 26 | 613 | 94 | 94 | 9194 |
| Field .16, overlap | 144 | 335 | 92 | 3 | 4979 | 2526 | 23 | 0 | 93 | 98 | 5849 |
| Glass .06 | 0 | 53 | 5 | 2 | 16258 | 8168 | 25 | 644 | 97 | 61 | 17468 |
| Glass .16, overlap | 0 | 57 | 5 | 3 | 6941 | 3503 | 25 | 0 | 93 | 92 | 7346 |
| Clock .06 | 13 | 50 | 16 | 2 | 21886 | 10888 | 26 | 3637 | 92 | 76 | 26059 |
| Filaments .06 | 651 | 360 | 49 | 5 | 83405 | 41448 | 26 | 3513 | 96 | 91 | 88683 |

The median per-frame ratio of compute timestamps to frame time was
83–95% across these rows. Reducing a few more host submissions cannot
close the gap on filaments. Neither that ratio nor the double-traversal
perturbation identifies how many milliseconds an RT core could save.

### Full takes

At 24 fps a 48-frame take lasts **two seconds on screen**. Measure wall
time separately. Charge scene updates, rendering, readback, filtering and
PNG writing to the frame, with no discarded slow frames. Require median
≤ 8 s, P95 ≤ 10 s (at least 46/48) and launch to last PNG < 480 s. Only
a maximum **below** 10 s would support an every-frame claim. Keep a
separate cold first frame and never divide a video encoding time by 48
as a substitute.

[Field](results/t4-48-field.json): median 9.11 s; P95 13.34 s; 32/48
at most 10 s. The take used less than 480 s but missed both distribution
limits. [Glass](results/t4-48-perfume.json): median 17.48 s; P95 18.29 s,
maximum 18.96 s; 0/48 within 10 s. [Command start to final PNG](results/t4-elapsed.json)
was 436.830 s in Field and 839.842 s in glass, using the process start
ticks and the final file timestamp. The Python animation calls alone
took 436.706 and 839.825 s. Neither scene passed the full timing gate.

Then try **0.16 / 32, no history**, not a drop-in replacement for the
controls above. Same 48 poses and shutter, one run per scene per setting.
Here the CPU and GPU processed each shutter pose sequentially.

| Scene | Median (s) | P95 (s) | Maximum (s) | ≤10 s | Launch to PNG (s) | Time only |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [Field](results/t4-48-field-low.json) | 6.184 | 10.051 | 10.069 | 45/48 | [302.303](results/t4-48-field-low-time.json) | Miss |
| [Perfume](results/t4-48-perfume-low.json) | 7.347 | 7.621 | 8.511 | 48/48 | [354.963](results/t4-48-perfume-low-time.json) | Pass |

```sh
PRISMA_WEBGPU_OVERLAP=0 python3 benchmarks/next/measure.py build/serial \
  --case perfume --gpu --resident --no-history --noise .16 --edge-samples 32 \
  --width 1920 --height 1080 --spp 192 --frames 48
```

With `--resident` and sufficient memory, the controller can prepare a
second shutter pose while the GPU processes the first. The
[short tail check](results/t4-tail-field.json) starts cold at pose 44:
10.186 s for that pose and 9.269 s warm median for the next three.
The four hashes match poses 44–47 of the serial run. Starting a new
process at pose 44 is **not** equivalent to timing it in a warm take.

A first full-length run with this option enabled returned **all 96
matching hashes** relative to the low-budget serial takes, without any
skipped or reused frames. The field maximum is only **1.725 ms** below
10 s. The two perfume takes effectively tie. Neither pair alone proves
a scheduling benefit or qualifies a GPU for production.

| Overlapped | Median (s) | P95 (s) | Maximum (s) | ≤10 s | Launch to PNG (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Field](results/t4-48-field-overlap.json) | 5.836 | 9.750 | 9.998275 | 48/48 | [295.651](results/t4-48-field-overlap-time.json) |
| [Perfume](results/t4-48-perfume-overlap.json) | 7.347 | 7.581 | 8.434 | 48/48 | [355.009](results/t4-48-perfume-overlap-time.json) |

#### Check the original PNGs, not a compressed video

For each of these two runs compare all 48 GPU frames to **three** CPU
outputs per pose. At the same adaptive settings the CPU and GPU can
stop on different samples. The reports preserve both counts. Device
parity uses the adaptive CPU image. For the separate 5% test, compare
the GPU and the fixed 192-sample CPU frame **each** to the same raw
256-sample CPU reference with a different seed. Do not normalize by the
adaptive CPU error. Residual change includes all 47 transitions, even
where two CPU processes rendered adjacent frames.

The 0.16 / 32 **original** T4 images above now have full-length CPU
comparisons: 96 hardware PNGs, 288 CPU PNGs and 94 transitions. The
percentages below are changes in error versus fixed sampling, not speed.
Negative is better. Each of the six cells must be at most +5%; the last
column is the maximum absolute RGB8 RMSE, with zero-based frame index.

| Original T4 | Device parity | RMSE median | RMSE P95 | Edge median | Edge P95 | Change median | Change P95 | Worst RMSE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Field](results/sequence-field.json) | 48/48 | +0.96% | -0.37% | +0.06% | -0.43% | +1.52% | +0.37% | 6.343 at 45 |
| [Perfume](results/sequence-perfume.json) | 13/48 | +11.69% | +9.46% | +0.30% | -0.63% | +3.50% | +3.72% | 3.239 at 47 |

Field passed the relative screen and device parity (worst paired RMSE
0.037), not the absolute screen. Its median change in the residual was
5.410, above 2. Perfume missed both relative color limits. In that take
32 frames exceeded the device RMSE limit and 22 missed the fraction of
channels within two levels; some failed both. The worst paired RMSE
was 1.203 at frame 1. The comparison **exited nonzero**, after saving
all 48 observations. The slowest frame was not used to pick the worst
image.

These are the original floor-contact shader and the fast sampling
budget, **not** the corrected .13 / 32 glass checks above. Both fast
takes passed the single-run timing screen but neither combined that
with absolute quality. Do not select them as a new default. The corrected
shader still needs a full measured take; the eight short checks cannot
establish the time or quality of that take.

To run this comparison on a new build, keep the exact same worker binary
on both devices. From a clean output directory, after Dawn setup:

```bash
scene=field  # or perfume
PRISMA_WEBGPU_OVERLAP=1 python3 benchmarks/next/measure.py "build/gpu-$scene" \
  --case "$scene" --gpu --resident --no-history --noise .16 --edge-samples 32 \
  --width 1920 --height 1080 --spp 192 --frames 48
python3 benchmarks/next/takes.py --cases "$scene" --out "build/cpu-$scene" \
  --width 1920 --height 1080 --frames 48 --modes reference fixed adaptive \
  --no-history --noise .16 --edge-samples 32 --spp 192 --ref-spp 256
python3 benchmarks/next/sequence.py "build/gpu-$scene" "build/cpu-$scene/$scene.json" \
  --out "build/sequence-$scene.json"
```

Alternatively, supply several CPU report paths, each with its own PNG
directory, using `--first` and `--frames` to select disjoint ranges per
mode. This applies **only without history**. The scorer checks image
hashes, worker identity, timing receipt and coverage before comparing
pixels. It writes the report even if parity fails, then exits nonzero
for that failure. CPU block durations are not used to time a GPU take.
New renders will not reproduce historical binary hashes or timings.

#### Further hardware measurements

Repeating the same setup with the calibrated [glass .13 / 32
budget](results/t4-glass13.json) gave median 9.179 s, P95 9.409 s,
maximum 9.498 s (cold frame), 48/48 within 10 s and
[436.569 s end to end](results/t4-glass13-time.json). This misses the
8 s median even though every individual frame is under 10 s. All seven
full takes above use the original floor comparison.

For a stricter scheduling comparison use the following instead of
selecting the fastest take. It runs six complete takes per scene on the
same physical adapter (AB, BA, AB), starting fresh for each. The CPU
worker, host and shaders, sample counts, device and PNG hashes must
remain the same; otherwise reject the comparison. Keep all six sets of
PNGs and reports. Without `--capture` the command only checks and
summarizes the existing reports.

```sh
python3 benchmarks/next/schedule.py build/paired --scene field --capture
python3 benchmarks/next/schedule.py build/paired --scene perfume --noise .13 --capture
```

One invocation of `takes.py` shares the scene builder. Its `call_timing`
and `all_pairs_screen` refer to animation calls, **not** command startup.
Use an outer measurement for each single take:

```sh
python3 benchmarks/next/measure.py build/one --case field --frames 3 --spp 16
# Physical GPU, after the optional dependencies are installed:
python3 benchmarks/next/measure.py build/one-full --case field --gpu --resident \
  --width 1920 --height 1080 --spp 192 --frames 48
```

`elapsed.json` starts the clock just before launching the child process
and stops at the last original PNG's modification time. Use a local
filesystem and a stable clock. It checks frame hashes, includes the first
frame in the distribution, and keeps the matched report's hash. At about
one-second intervals, sample the rendering process tree's RSS (Linux;
shared pages can count twice) and total card usage where available
(including other applications). These **sampled** peaks may miss brief
allocations. Device telemetry can cost time and is not adapter identity.
No memory counters are backfilled for the two earlier captures.

| 48-frame T4 run | First frame (s) | Sampled tree RSS (MiB) | Sampled card total (MiB) |
| --- | ---: | ---: | ---: |
| [Field 0.16 overlap](results/t4-48-field-overlap-time.json) | 4.08 | 900 | 782 |
| [Perfume 0.16 overlap](results/t4-48-perfume-overlap-time.json) | 8.43 | 532 | 737 |
| [Perfume 0.13 overlap](results/t4-glass13-time.json) | 9.50 | 546 | 737 |

The free T4 session ended partway through Clock. No interrupted take
is included in the timing tables. We do not have six alternating takes
per scene or full-length measurements with the corrected glass shader.

To seek qualification rather than a screen, use `takes.py --device gpu
--resident --pairs 3 --width 1920 --height 1080 --frames 48 --out DIR`
with the complete scene set, fresh independent references and a physical
device. This is expensive. Retain cold starts, errors and peak memory
alongside times, verify all three repeats per scene, inspect worst frames
and replay at 24 fps. The archived evidence is **not** that full matrix.
Only compare a native backend on specified production hardware, against
the best matching WebGPU path and at equal quality. No native backend
ships on the strength of these experiments.

## Independent research controls

```sh
make check-pour check-plume check-face
mkdir -p build/liquid
python3 examples/create/pour.py build/liquid
./prisma animate build/liquid/pour.json --photo build/liquid/light.json \
  --start 0 --end 3 --fps 24 --width 576 --height 456 --spp 64 \
  --workers 12 --slices 2 --shutter .42 --out build/liquid/frames
./build/plume 83 336 0 0 12 > build/density.ppmstream
./build/plume 83 336 4 0 12 > build/emission.ppmstream
./build/sol build/blink.ppm 13 288 8 -30 left 8
make build/face-track
./build/face-track build/poses > build/face.jsonl
```

- **[Finite pour](results/pour.jsonl).** Track 120 poses, wall and bottom
  contacts, containment and deterministic seek. Emitted particles plus the
  remaining reservoir represent 55,296 mm³. Zero escaped. The uncorrected
  surface can miss volume by about 45%. With `match_volume` the maximum
  mesh discrepancy relative to emitted nominal volume was under 0.78%.
  This fits the surface to particle volume, not a demonstration of physical
  incompressibility or viscosity calibration.
- **[Closed transport](results/cloud.jsonl).** Advect a known density with
  prescribed velocity for 120 steps; 1,724 mass units at the end, centre
  error below 0.000004 cells. This tests transport, not a reacting flow.
  The two PPM streams above use identical density evolution, with and
  without heat emission. They cover frames 12–83 inclusive.
- **[Sol](results/face.jsonl).** A synthetic head, not a portrait from a
  photograph. Two 48-frame sweeps at ±30°, each with two moving light
  setups. Check the visible landmarks against the known projection, pupil
  visibility, hair, specular response and lid clearance. Maximum reported
  point discrepancy < 1.38% of projected interpupillary distance, minimum
  clearance > 0.43 mm. This checks the geometry of this model, not
  photorealism or a learned face rig. See [portrait notes](../../docs/portrait.md).
