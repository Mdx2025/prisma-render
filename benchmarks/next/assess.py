"""Summarize the recorded experiments. A well-formed negative result is not a pass.

Use the raw reports or receipts.py to check pixels. This offline reader never
opens the worker, fetches photos or treats client traffic as model usage.
"""

from argparse import ArgumentParser
from hashlib import sha256
from fractions import Fraction
from pathlib import Path
from statistics import median
import json
import math

from cohorts import RESERVED, FOLLOWUP, PITCH, MASK

ROOT = Path(__file__).resolve().parent / "results"
METHODS = ("mcp", "live", "session")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def document(name):
    return json.loads((ROOT / (name + ".json")).read_bytes())


def lines(name):
    return [json.loads(s) for s in (ROOT / (name + ".jsonl")).read_bytes().splitlines()]


def square_hashes(name, rows):
    """Check each worker pair before considering any previous run."""
    cases = ("Lens", "Field", "Bloom", "Wish", "Tide")
    jobs = [[f"build/originals/{case}.json", f"build/originals/{case}-lit.json"] for case in cases]
    check(rows and rows[0]["event"] == "host" and rows[0]["host"], name + ": missing host")
    p = rows[0]["parameters"]
    check(p["job"] == jobs and p["width"] == 1080 and p["spp"] == 192
          and p["format"] == "png" and p["workers"] == 16 and p["runs"] == 1
          and p["warmup"] == 0 and p["base"] != p["candidate"], name + ": incorrect control settings")
    frames = [r for r in rows if r["event"] == "frame"]
    reports = [r for r in rows if r["event"] == "median"]
    check(len(frames) == 2*len(cases) and len(reports) == len(cases)
          and {r["case"] for r in reports if r["identical"] is True} == set(cases),
          name + ": incomplete pair or changed image")
    hashes = {}
    for case in cases:
        pair = [r for r in frames if r["case"] == case]
        check({r["tag"] for r in pair} == {"base", "candidate"}, "missing arm: " + case)
        for r in pair:
            digest = r["sha256"]
            check(r["trial"] == 0 and len(bytes.fromhex(digest)) == 32
                  and hashes.setdefault(case, digest) == digest,
                  name + ": mismatched PNG digest for " + case)
    check(len(set(hashes.values())) == len(cases), "duplicated original")
    return rows[0]["host"], hashes


def channel_errors(study, first, second):
    """Bind the decoded-channel comparison to the two paired runs."""
    channels = 1080 * 1080 * 3
    check(study["hosts"] == [first[0], second[0]] and first[0] != second[0]
          and study["width"] == study["height"] == 1080
          and study["cases"].keys() == first[1].keys() == second[1].keys(), "different square controls")
    changed = 0
    for case, row in study["cases"].items():
        check(row["png"] == [first[1][case], second[1][case]] and len(row["rgb"]) == 2
              and all(len(bytes.fromhex(d)) == 32 for d in row["rgb"]), "wrong square input")
        hist = row["absolute_channel_errors"]
        check(all(k == str(int(k)) and 0 <= int(k) <= 255 and type(n) is int and n > 0
                  for k, n in hist.items()) and sum(hist.values()) == channels, "wrong channel counts")
        mse = sum(int(k)**2 * n for k, n in hist.items()) / channels
        check((row["rgb"][0] == row["rgb"][1]) == (mse == 0)
              and math.isclose(math.sqrt(mse), row["rmse"]), "inconsistent decoded error")
        changed += channels - hist.get("0", 0)
    return changed


def original_frames():
    """Compare to historical PNGs only in their original build environment."""
    reference = square_hashes("square", lines("square"))
    for name in ("square-final", "square-release"):
        check(square_hashes(name, lines(name)) == reference, name + ": changed host or control image")
    other = square_hashes("square-alternate", lines("square-alternate"))
    channel_errors(document("square-pixels"), reference, other)
    return sorted(reference[1])


def editing(name="agents"):
    items = lines(name)
    keys = {(task, run, method) for task in range(1, 21) for run in range(3) for method in METHODS}
    check(len(items) == len(keys) == 180 and
          {(x["task"], x["trial"], x["method"]) for x in items} == keys, "incomplete edit trial")
    for task in range(1, 21):
        same = [x for x in items if x["task"] == task and x["ok"]]
        check(len({x["expected"] for x in same}) <= 1, "different target recipes")
        views = {tuple(x["requested_views"]) for x in same}
        check(len(views) <= 1 and all(len(v) == (2 if task in (10, 18) else 0) for v in views),
              "missing or different requested views")
        for row in same:
            if row["method"] == "session":
                check(row["images"] == len(row["requested_views"]) and row["max_edit_bytes"] <= 2048,
                      "unsolicited images or oversized session edit")
    if name == "agents-replay":
        # A random document handle and the measured worker times travel
        # on the wire. They are not part of the target scene or image.
        for first, second in zip(lines("agents"), items):
            transient = {"client_ms", "elapsed_ms", "reply_tokens"}
            if first["method"] == "session":
                transient.add("request_tokens")
            else:
                transient.add("reply_bytes")
            check(first.keys() == second.keys() and
                  all(first[k] == second[k] for k in first.keys() - transient),
                  "replay changed a stable task, payload size, result or image")
    counts = {}
    for name in METHODS:
        rows = [r for r in items if r["method"] == name]
        success = sum(r["ok"] for r in rows)
        tokens = sum(r["request_tokens"] + r["reply_tokens"] for r in rows)
        files = sum(r["loaded_file_tokens"] for r in rows)
        counts[name] = dict(tasks=len(rows), solved=success, wire=tokens, file=files,
                            calls=sum(r["calls"] for r in rows), images=sum(r["images"] for r in rows),
                            elapsed_s=sum(r["elapsed_ms"] for r in rows)/1000,
                            max_edit_bytes=max(r["max_edit_bytes"] for r in rows))
    def gain(charge_files):
        def rate(route):
            r = counts[route]
            return (r["wire"] + charge_files*r["file"]) / r["solved"]
        if not all(r["solved"] and r["wire"] > 0 for r in counts.values()):
            return None
        best = min(rate("live"), rate("mcp"))
        return 1 - rate("session") / best
    return dict(client="deterministic", totals=counts, wire_reduction=gain(False),
                if_counting_local_files=gain(True), model_savings=None, billing_savings=None)


def language_controls():
    runs = ("full", "brief", "guided", "catalog")
    records = {key: document("cpu-" + key) for key in runs}
    for r in records.values():
        check(r["model_sha256"] == "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046"
              and r["worker_sha256"] == records["full"]["worker_sha256"]
              and len(bytes.fromhex(r["predictions_sha256"])) == 32, "wrong local inference control")
    prompt_keys = ("input_tokens", "prompt_sha256")
    for rows in zip(*(records[k]["runs"] for k in runs[1:])):
        check(all(len({r[k] for r in rows}) == 1 for k in prompt_keys),
              "changing grammar must not change the brief or prompt length")
    return {k: language(k, records[k]) for k in runs}


def language(projection, report):
    rows = report["runs"]
    keys = [(i, trial, METHODS[(i+trial+j) % 3])
            for i in range(1, 21) for trial in range(3) for j in range(3)]
    check(report["projection"] == ("full" if projection == "full" else "brief")
          and report["structured"] is (projection in ("guided", "catalog"))
          and report.get("catalog", False) is (projection == "catalog")
          and report["attempts"] == len(rows) == 180
          and [(r["task"], r["trial"], r["method"]) for r in rows] == keys, "wrong model schedule")
    prompts = {}
    rates = {}
    table = {}
    for r in rows:
        prompt = r["prompt_sha256"]
        key = (r["task"], r["method"] == "session" and r["task"] <= 5)
        check(len(prompt) == 64 and prompts.setdefault(key, prompt) == prompt,
              "input changed within a trial group")
        check(r["status"] in ("length", "invalid", "mismatch", "correct")
              and 0 < r["output_tokens"] <= 240 and r["input_tokens"] > 0 and r["elapsed_ms"] > 0,
              "unknown language outcome or missing cost")
    for name in METHODS:
        stats = report["totals"][name]
        selected = [r for r in rows if r["method"] == name]
        solved = sum(r["status"] == "correct" for r in selected)
        missed = [[r["task"], r["trial"]] for r in selected if r["status"] != "correct"]
        protocol = [[r["task"], r["trial"]] for r in selected if r["protocol_error"]]
        check(solved == stats["solved"] and missed == stats["missed"] and protocol == stats["protocol"],
              "model outcomes do not match counts")
        counts = ("input_tokens", "output_tokens", "calls", "images", "elapsed_ms")
        check(all(sum(r[k] for r in selected) == stats[k] for k in counts)
              and max(r["max_edit_bytes"] for r in selected) == stats["max_edit_bytes"]
              and stats["cost_micros"] == stats["image_micros"] == stats["cached_tokens"] == 0,
              "incorrect local model totals")
        tokens = stats["input_tokens"] + stats["output_tokens"]
        if solved:
            rates[name] = Fraction(tokens, solved)
        rate = float(rates[name]) if solved else None
        check(rate == stats["tokens_per_success"], "incorrect model rate")
        table[name] = dict(solved=solved, tokens=tokens, per_success=rate,
                           truncated=sum(r["status"] == "length" for r in selected),
                           protocol_errors=len(protocol))
    incumbents = [r for r in ("mcp", "live") if r in rates]
    gain, best, passed = None, [], False
    if incumbents and "session" in rates:
        baseline = min(rates[k] for k in incumbents)
        best = [k for k in incumbents if rates[k] == baseline]
        gain = 1 - rates["session"] / baseline
        passed = (gain >= Fraction(2, 5) and table["session"]["protocol_errors"] == 0
                  and all(table["session"]["solved"] >= table[k]["solved"] for k in best))
        gain = float(gain)
    check(best == report["best"] and gain == report["reduction"] and passed is report["target"],
          "wrong model comparison")
    return dict(rates=table, reduction=gain, best=best, target=passed)


def fitting(tests=None):
    if tests is None:
        tests = document("bottles")
    synth = [tests[case] for case in ("flask", "vial")]
    annotation = json.loads((ROOT.parent / "annotations.json").read_bytes())
    labels = annotation["bottles"]
    real = {k: r for k, r in tests.items() if "boundaries_pass" in r}
    check(len(real) == 3 and set(real) == {Path(k).stem for k in labels}, "wrong development photographs")
    check(len({bytes.fromhex(r["input_sha256"]) for r in real.values()}) == 3 and
          all(len(r["input_sha256"]) == 64 for r in real.values()), "duplicate or missing source image")
    for name, marks in labels.items():
        r = real[Path(name).stem]
        check(r["input_sha256"] == annotation["source_sha256"][name], "changed development photograph")
        if "error" in r:
            check(r["boundaries_pass"] is False, "counted a rejected photo")
            continue
        obs = r["observed"]
        keys = ("top", "cap_end", "liquid_line", "bottom")
        errors = [abs(obs[k] / obs["image_height"] - m) for k, m in zip(keys, marks)]
        check(len(errors) == 4 and errors == r["boundary_errors"] and
              r["boundaries_pass"] is all(e <= t for e, t in zip(errors, (.03, .03, .05, .03))),
              "incorrect photo boundaries")
    def edits(obj):
        return (obj["glb_identical"] and obj["undo_identical"] and abs(obj["seat_error_mm"]) <= .1
                and obj["level_delta_mm"] == 5 and obj["clearance_mm"] >= 0)
    def visible(row):
        for angle in ("0", "45"):
            parts = row["iou"][angle]
            check(set(parts) == {"cap", "shell", "fill"}, "missing projected part")
            check(all(0 <= x <= 1 for x in parts.values()), "invalid projected overlap")
        score = min(row["iou"]["0"].values()) >= .90 and min(row["iou"]["45"].values()) >= .85
        check(row["shape_pass"] is score, "wrong synthetic result")
        return score
    passed = sum(visible(r) and edits(r) for r in synth)
    photos = sum(bool(r["boundaries_pass"] and edits(r)) for r in real.values())
    return dict(synthetic=passed, photos=photos, pilot=passed == 2 and photos >= 2)


def holdout(name, side, count):
    cases = FOLLOWUP if name == "followup" else RESERVED
    return check_holdout(document(name), document(side), cases, count)


def check_holdout(a, b, cases, count):
    family = {i: key for key, group in cases.items() for i in group}
    check(len(a["results"]) == 2*count and a["pitch"] == PITCH and a["mask_threshold"] == MASK
          and a["material_votes"] is None, "wrong cohort, camera, mask or unmeasured vote")
    tasks = {"container": {"lid", "finish", "camera"}, "mug": {"turn", "finish", "camera"},
             "carton": {"depth", "finish", "duplicate"}}
    ids = {}
    for route in ("existing", "parts"):
        rows = [r for r in a["results"] if r["route"] == route]
        ids[route] = {r["id"] for r in rows}
        check(len(rows) == len(ids[route]) == a["count"] == count, "unbalanced holdout")
        check(ids[route] == family.keys(), "changed case identifiers")
        for r in rows:
            kind = family[r["id"]]
            check(r["family"] == kind, "changed family")
            check(r["joint"] is (r["shape"] and r["edited"]), "joint result split across objects")
            if "error" in r:
                check(r["shape"] is False and r["edited"] is False, "counted a rejection")
                continue
            check(r["edits"].keys() == tasks[kind] and all(type(v) is bool for v in r["edits"].values())
                  and r["edited"] is all(r["edits"].values()), "wrong edit outcomes")
            views = r["iou"]
            check(views.keys() == {"0", "45", "90"} and all(0 <= x <= 1 for x in views.values())
                  and len(bytes.fromhex(r["recipe_sha256"])) == 32, "bad overlap or recipe digest")
            passed = views["45"] >= .85 and (kind == "container" or views["90"] >= .85)
            check(r["views_pass"] is passed, "wrong view result")
            # The baseline lathe has no separate cap, even with high silhouette overlap.
            complete = kind != "container" or route == "parts"
            if kind == "mug":
                complete = r["handle_pixels"] >= max(80, .35*r["reference_handle_pixels"])
            check(r["shape"] is (complete and passed), "incorrect opening, cap or shape result")
        for k in ("shape", "edited", "joint"):
            check(sum(r[k] for r in rows) == a["totals"][route][k], "wrong holdout total")
    check(ids["existing"] == ids["parts"], "different products")
    check(b["assisted"] and b["scored_view"] == 45 and b["inputs"] == [0, 90], "wrong side test")
    boxes = [r for r in a["results"] if r["route"] == "parts" and r["family"] == "carton"]
    check({r["id"] for r in boxes} == {r["id"] for r in b["boxes"]} and
          len(b["boxes"]) == 4, "wrong carton set")
    for box in b["boxes"]:
        check(box["edits"].keys() == tasks["carton"] and 0 <= box["iou_45"] <= 1
              and len(set(box["reference_sha256"])) == len(box["reference_sha256"]) == 2
              and box["observed"]["depth_source"] == "front_side", "wrong assisted measurements")
    assisted = sum(row["iou_45"] >= .85 and all(row["edits"].values()) for row in b["boxes"])
    return dict(products=count, **a["totals"], with_side=assisted, material_votes=a["material_votes"])


def compare_quality(control, take):
    return within_margin(control["quality"], take["quality"])


def within_margin(control, take):
    """Check each endpoint independently; a good mean cannot cancel a bad tail."""
    return all(take[key][stat] <= 1.05*control[key][stat]
               for key in ("rmse", "edge_mae", "residual_change")
               for stat in ("median", "p95"))


def strict_quality(q):
    for metric in ("rmse", "edge_mae", "residual_change"):
        m = q[metric]
        check(0 <= m["median"] <= m["p95"] <= m["maximum"] < math.inf, "invalid error distribution")
    strict = (q["rmse"]["maximum"] <= 2.5 and .8 <= q["edge_ratio_min"]
              and q["edge_ratio_max"] <= 1.15 and q["residual_change"]["median"] <= 2
              and q["residual_change"]["maximum"] <= 3.5)
    check(q["strict"] is strict, "wrong absolute quality gate")
    return strict


def deformation(width):
    report = document(f"vertex-{width}")
    height = width*9//16
    check([report[k] for k in ("case", "width", "height", "first", "frame_count", "slices", "shutter", "fps")] ==
          ["field", width, height, 0, 48, 2, .42, 24], "wrong vertex sequence")
    reference, base, vertex = report["takes"]
    for r, mode in zip(report["takes"], ("reference", "fixed", "vertex")):
        ref = mode == "reference"
        check(r["mode"] == mode and r["device"] == "cpu"
              and (r["spp"], r["seed"]) == ((256, 229) if ref else (48, 0))
              and not r["noise"] and r["denoise"] == r["temporal"] == (not ref)
              and len(set(r["pngs"])) == len(r["pngs"]) == len(r["total_ms"]) == 48,
              "inconsistent motion comparison")
        if not ref:
            strict_quality(r["quality"])
            check(len(r["frame_rmse"]) == 48 and math.isclose(
                  max(r["frame_rmse"]), r["quality"]["rmse"]["maximum"], abs_tol=5.1e-7), "wrong peak")
    mapped = vertex["history"]["mapped_pixels"]
    check(base["pngs"][0] == vertex["pngs"][0] and base["history"]["mapped_pixels"] == 0
          and 0 < mapped <= 47*width*height, "missing vertex matches or different start")
    matched = within_margin(base["quality"], vertex["quality"])
    check(vertex["within_5_percent"] is matched, "invalid vertex error comparison")
    a, b = [r["quality"]["residual_change"]["median"] for r in (base, vertex)]
    return dict(mapped=mapped, temporal_reduction=1-b/a, relative=matched, screen=matched and b <= .99*a)


def sweep(name, scene, *, wide=False, refined=False):
    data = document(name)
    glass = wide and scene == "perfume"
    back = [(.06, 64, True), (.06, 64, False), (.08, 64, False),
            (.1, 64, False), (.12, 64, False), (.12, 32, False), (.16, 32, False)]
    extra = [(x, 32, False) for x in (.13, .135, .14, .15, .155)]
    expected = (back[-2:-1] + extra + back[-1:]) if glass else (extra if refined else back)
    details = (data["case"], data["width"], data["height"], data.get("frame_count", data.get("frames")))
    check(details == ((scene, 1920, 1080, 4) if wide else (scene, 160, 90, 48)), "unexpected sweep")
    if wide:
        check((data["first"], data["fps"], data["shutter"], data["slices"]) == (24, 24, .42, 2),
              "wrong poses or exposure")
    controls = ["reference", "repeat", "fixed"] + ([] if glass else ["no_history"])
    rows = data["takes"]
    check([r["mode"] for r in rows] == controls + ["adaptive"]*len(expected), "incomplete sweep")
    options = rows[len(controls):]
    check([(r["noise"], r.get("edge_samples", 64), r["temporal"]) for r in options] == expected,
          "missing or changed candidate")
    for r in rows:
        mode = r["mode"]
        ref = mode in ("reference", "repeat")
        check(r["device"] == "cpu" and r["seed"] == {"reference": 229, "repeat": 719}.get(mode, 0)
              and r["spp"] == (256 if ref else 192) and r["denoise"] != ref
              and (mode == "adaptive" or (not r["noise"] and r["temporal"] == (mode == "fixed" and not glass))),
              "mismatched reference")
        if wide:
            check(len(set(r["pngs"])) == len(r["pngs"]) == 4, "missing or repeated image")
        else:
            check(len(bytes.fromhex(r["png_set_sha256"])) == 32, "invalid image set digest")
        if mode != "reference":
            strict_quality(r["quality"])
    out = []
    for r in options:
        original = compare_quality(rows[2], r)
        matched = original if glass or r["temporal"] else compare_quality(rows[3], r)
        check((r["within_5_percent"] is original if glass else
               r["vs_original"] is original and r["vs_matched_history"] is matched)
              and 0 < r["median_spp"] <= r["spp"], "wrong quality comparison or sample count")
        out.append(dict(noise=r["noise"], edges=r.get("edge_samples", 64), temporal=r["temporal"],
                        versus_fixed=original, history_matched=matched, strict=r["quality"]["strict"]))
    return out


def parity(name, control, gpu):
    report, cpu, take = map(document, ("t4-parity-" + name, control, "t4-" + gpu))
    settings = ("case", "width", "height")
    check(all(report[k] == cpu[k] == take[k] for k in settings) and
          report["cpu_worker"] == report["gpu_worker"] == cpu["worker_sha256"] == take["worker"] and
          report["mode"] == "adaptive" and not take["temporal"] and not take["replay"], "wrong parity input")
    base, = [r for r in cpu["takes"] if r["mode"] == "adaptive" and not r["temporal"]
             and (r["noise"], r["edge_samples"], r["spp"]) ==
             (take["noise"], take["edge_samples"], take["samples"])]
    checks = report["checks"]
    frames = take["groups"]["B"][0]["frames"]
    check(len(checks) == cpu["frame_count"] == len(base["pngs"]) == 4, "incomplete parity comparison")
    for i, row in enumerate(checks):
        index = cpu["first"] + i
        check(row["frame"] == index and index >= take["first"] and row["cpu"] == base["pngs"][i] and
              row["gpu"] == frames[index-take["first"]]["sha256"] and
              row["passed"] is (row["rmse"] <= 1 and row["within_two"] >= .995), "wrong parity result")
    return dict(passed=sum(r["passed"] for r in checks), worst_rmse=max(r["rmse"] for r in checks),
                minimum_within_two=min(r["within_two"] for r in checks), peak=max(r["peak"] for r in checks))


def sampling(name, *, scene=None, start=24, noise=.06, edge_samples=64, history=True):
    record = document(name)
    wide = name == "fhd-matched" or scene is not None
    n = 4 if wide else 48
    check((record["case"], record["width"], record["height"], record["frame_count"],
           record.get("first", 0), record["fps"], record["slices"], record["shutter"]) ==
          ((scene or "field", 1920, 1080, 4, start, 24, 2, .42) if wide else (name, 160, 90, 48, 0, 24, 2, .42)),
          "unexpected CPU screen")
    takes = {r["mode"]: r for r in record["takes"]}
    expected = {"reference", "repeat", "fixed", "adaptive"}
    if not wide:
        expected.update(("no_history", "no_filter"))
    check(set(takes) == expected and len(takes) == len(record["takes"]), "incomplete sampling controls")
    for mode, row in takes.items():
        check(len(row["pngs"]) == len(set(row["pngs"])) == len(row["total_ms"]) == n
              and row["device"] == "cpu", "wrong device or missing poses")
        independent = mode in ("reference", "repeat")
        check(row["seed"] == {"reference": 229, "repeat": 719}.get(mode, 0)
              and row["spp"] == (256 if independent else 192)
              and row["noise"] == (noise if mode == "adaptive" else 0)
              and (mode != "adaptive" or row.get("edge_samples", 64) == edge_samples)
              and row["temporal"] == (history and not independent and mode != "no_history")
              and row["denoise"] == (not independent and mode != "no_filter"), "wrong reference settings")
        if mode == "reference":
            continue
        q = row["quality"]
        check(len(row["frame_rmse"]) == n and
              math.isclose(max(row["frame_rmse"]), q["rmse"]["maximum"], abs_tol=5.1e-7),
              "inconsistent RMSE peak")
        strict_quality(q)
    candidate = takes["adaptive"]
    relative = compare_quality(takes["fixed"], candidate)
    check(relative == candidate["within_5_percent"], "wrong relative quality gate")
    return dict(frames=n, within_5_percent=relative, strict=candidate["quality"]["strict"],
                independent_controls_strict=takes["repeat"]["quality"]["strict"])


def convergence(scene):
    ref = document("precise-" + scene)
    older = document(scene)
    check((ref["width"], ref["height"], ref["first"], ref["frames"], ref["fps"], ref["slices"],
           ref["shutter"], ref["case"]) == (160, 90, 24, 4, 24, 2, .42, scene), "wrong precision probe")
    for key, noise in (("fixed", 0), ("adaptive", .06)):
        take = ref[key]
        check(len(set(take["pngs"])) == 4 and take["seed"] == 0 and take["spp"] == 192
              and take["temporal"] and take["noise"] == noise, "wrong candidate film")
    out = []
    budgets = [256, 1024, 4096] + ([16384] if scene == "micro" else [])
    check([p["spp"] for p in ref["comparisons"]] == budgets, "missing pooled budget")
    for p in ref["comparisons"]:
        for side, key, first in (("first", "reference", 229), ("second", "repeat", 719)):
            ids = p[side + "_pngs"]
            check(len(ids) == len(set(ids)) == 4 and p[side + "_seeds"] ==
                  [first + 1009*i for i in range(p["spp"]//256)], "wrong seed sequence")
            if p["spp"] == 256:
                original, = [t for t in older["takes"] if t["mode"] == key]
                check(ids == original["pngs"][24:28], "linear probe does not match single exposure")
        check(p["relative"] is within_margin(p["fixed"], p["adaptive"]), "wrong precision margin")
        status = {name: strict_quality(p[name]) for name in ("fixed", "adaptive", "repeat")}
        out.append(dict(spp=p["spp"], strict=status, relative=p["relative"]))
    return out


def profile(name):
    """Separate GPU timestamps from overlapping host phases; never sum them."""
    run = document("t4-" + name)
    frames = run["groups"]["B"][0]["frames"][1:]
    check(run["width"] == 1920 and run["height"] == 1080 and len(frames) in (3, 47) and
          all(r["device"] == "gpu" and r["resident"] and not r["fallback"] and not r["reused"]
              and r["gpu_profile"]["compute_pass_gpu_ms"] > 0 for r in frames), "incomplete GPU profile")
    rows = []
    for f in frames:
        stage, gpu = f["stages"], f["gpu_profile"]
        clock = gpu["compute_pass_gpu_ms"]
        rows.append(dict(update=f["update_ms"], pack=stage["packet_ms"], upload=gpu["upload_host_ms"],
                         record=gpu["record_submit_host_ms"], gpu_clock=clock,
                         wait_and_copy=gpu["copy_and_wait_host_ms"], ingest=stage["ingest_ms"],
                         history=stage["temporal_ms"], display=stage["display_ms"],
                         png=stage["encode_ms"]+stage["write_ms"], total=f["total_ms"],
                         gpu_percent=100*clock/f["total_ms"]))
    return dict(warm_frames=len(frames), median={k: round(median(r[k] for r in rows)) for k in rows[0]})


def full_hd(name, variant="", *, recording=None, noise=None, edges=32):
    key = "t4-" + (recording or ("48-" + name + variant))
    run = document(key)
    accelerated = variant in ("-low", "-overlap") or recording is not None
    check((recording is not None) == (noise is not None) and (not variant or
          (recording is None and variant in ("-low", "-overlap"))), "unknown timing variant")
    if noise is None:
        noise = .16 if accelerated else .06
    check((run["case"], run["first"], run["frames"], run["width"], run["height"],
           run["slices"], run["fps"], run["samples"], run["noise"]) ==
          (name, 0, 48, 1920, 1080, 2, 24, 192, noise), "wrong take")
    check(run["pairs"] == 1 and len(run["groups"]["B"]) == 1 and not run["groups"]["A"]
          and not run["replay"] and run.get("temporal", True) is (not accelerated)
          and run.get("edge_samples", 64) == (edges if accelerated else 64) and run.get("shutter", .42) == .42, "unexpected mode")
    entry = run["groups"]["B"][0]
    frames = entry["frames"]
    if variant == "-overlap":
        serial = document("t4-48-" + name + "-low")
        check(all(run[k] == serial[k] for k in ("worker", "shader", "measured_shader", "resident")),
              "different worker or shader")
        control = serial["groups"]["B"][0]["frames"]
        check(len(control) == len(frames) and all(
              a[k] == b[k] for a, b in zip(frames, control)
              for k in ("adapter", "backend", "sha256", "samples_taken")), "changed pixels or adapter")
    check(len(frames) == len({s["sha256"] for s in frames}) == 48, "duplicate frames")
    check(len({(f["adapter"], f["backend"]) for f in frames}) == 1 and
          math.isclose(median(f["total_ms"] for f in frames[1:]), run["summary"]["B"]["warm_median_ms"]),
          "mixed hardware or invalid warm summary")
    for i, f in enumerate(frames):
        check(f["frame"] == i and f["ok"] and not f["reused"] and math.isclose(f["time"], i/24)
              and f["device"] == "gpu" and not f["fallback"] and f["resident"]
              and f.get("overlapped_slices", 0) == int(variant == "-overlap" or recording is not None)
              and 0 < f["render_ms"] <= f["total_ms"], "invalid frame")
    times = [f["total_ms"]/1000 for f in frames]
    if accelerated:
        wall = document(key + "-time")
        check(sha256((ROOT / (key + ".json")).read_bytes()).hexdigest() == wall["report_sha256"],
              "elapsed clock and frame report do not match")
    else:
        wall = document("t4-elapsed")[name]
    check(wall["last_png_sha256"] == frames[-1]["sha256"] and entry["wall_s"] == wall["wall_s"],
          "timing from another take")
    total = wall["launch_to_last_png"]
    check(total >= sum(times) - .1, "incomplete clock")
    p95 = sorted(times)[math.ceil(.95*len(times))-1]
    timing = median(times) <= 8 and p95 <= 10 and total < 480
    if accelerated:
        check(wall["device"] == "gpu" and wall["case"] == name and wall["mode"] == "adaptive"
              and wall["timing"] is timing and wall["at_most_10"] == sum(t <= 10 for t in times)
              and wall["seconds"] == dict(median=median(times), p95=p95, maximum=max(times))
              and wall["all_under_10"] is (max(times) < 10)
              and wall["quality_qualified"] is None, "inconsistent timing screen")
    return dict(median_s=median(times), p95_s=p95, max_s=max(times),
                first_s=times[0], warm_median_s=median(times[1:]),
                median_mean_spp=median(f["mean_spp"] for f in frames),
                worst_frame=times.index(max(times)), strictly_under_10=sum(x < 10 for x in times),
                at_most_10=sum(x <= 10 for x in times), launch_to_last_png=total,
                timing=timing,
                all_under_10=max(times) < 10, quality_qualified=None)


def matched_take(name, report):
    """Recalculate the 48 pose and 47 transition summaries, not the pixels."""
    key = "t4-48-" + name + "-overlap"
    run = document(key)
    clock = full_hd(name, "-overlap")
    frames = run["groups"]["B"][0]["frames"]
    check(report["case"] == name and report["overlap"] is True and report["temporal"] is False
          and report["timing"] is clock["timing"] and report["adapter"] == frames[0]["adapter"]
          and all(report[k] == run[k] for k in ("width", "height", "worker", "shader", "noise", "edge_samples"))
          and (report["spp"], report["reference_spp"], report["seed"], report["reference_seed"]) == (192, 256, 0, 229)
          and report["capture_sha256"] == document(key + "-time")["report_sha256"], "wrong full take")
    covered = {arm: [] for arm in ("fixed", "adaptive", "reference")}
    for block in report["blocks"]:
        first, count = block["first"], block["count"]
        check(type(first) is int and type(count) is int and 0 <= first and count >= 2 and first+count <= 48
              and block["modes"] and set(block["modes"]) <= covered.keys()
              and len(bytes.fromhex(block["sha256"])) == 32, "invalid block")
        for arm in block["modes"]:
            covered[arm].extend(range(first, first+count))
    check(all(sorted(poses) == list(range(48)) for poses in covered.values()), "missing or overlapping blocks")
    rows = report["rows"]
    check(len(rows) == 48 and all(len({r["images"][arm] for r in rows}) == 48 for arm in covered),
          "incomplete or repeated CPU images")
    failed = []
    for i, (row, event) in enumerate(zip(rows, frames)):
        samples = row["samples_taken"]
        check(row["frame"] == i and row["images"]["gpu"] == event["sha256"]
              and all(len(bytes.fromhex(row["images"][k])) == 32 for k in covered)
              and samples["gpu"] == event["samples_taken"] and set(samples) == {"gpu", "adaptive"}
              and all(type(n) is int and 0 < n <= 1920*1080*192 for n in samples.values()), "mismatched pose")
        p = row["parity"]
        check(0 <= p["rmse"] <= p["peak"] <= 255 and 0 <= p["within_two"] <= 1
              and p["passed"] is (p["rmse"] <= 1 and p["within_two"] >= .995), "wrong device parity")
        # Both absolute errors use the same reference. Their difference
        # cannot exceed the distance between the adaptive CPU and GPU images.
        a, b = row["adaptive"]["rmse"], row["gpu"]["rmse"]
        check(abs(a-b) - 1e-9 <= p["rmse"] <= a+b + 1e-9, "inconsistent reference or device errors")
        if not p["passed"]:
            failed.append(i)
    check(report["parity_frames"] == 48-len(failed), "wrong parity count")
    # The shorter tests preceded this comparison. Their raw PNGs and measured
    # differences must still match, even across separately timed launches.
    for source in (("prefix6", "tail-field") if name == "field" else ("glass6",)):
        for prior in document("t4-parity-" + source)["checks"]:
            row = rows[prior["frame"]]
            check(row["images"]["adaptive"] == prior["cpu"] and row["images"]["gpu"] == prior["gpu"]
                  and all(row["parity"][k] == prior[k] for k in row["parity"]), "changed parity control")
    quality = report["quality"]
    for arm in ("fixed", "adaptive", "gpu"):
        q = quality[arm]
        measurements = [r[arm] for r in rows]
        check(all(("residual_change" in r) == (i > 0) for i, r in enumerate(measurements)),
              "missing or unexpected transition")
        check(all(0 <= r["rmse"] <= r["peak"] <= 255 and 0 <= r["within_two"] <= 1
                  and 0 <= r["edge_mae"] < math.inf and 0 <= r.get("residual_change", 0) <= 510
                  for r in measurements), "invalid RGB8 observation")
        for k in ("rmse", "edge_mae", "residual_change"):
            series = sorted(r[k] for r in measurements if k in r)
            check(q[k] == dict(median=median(series), p95=series[math.ceil(.95*len(series))-1],
                               maximum=max(series)), "incorrect frame statistics")
        ratios = [r["edge_ratio"] for r in measurements]
        check(0 <= min(ratios) == q["edge_ratio_min"] and max(ratios) == q["edge_ratio_max"] < math.inf
              and q["peak_rmse_frame"] == max(range(48), key=lambda i: measurements[i]["rmse"]),
              "incorrect contrast or peak")
        strict_quality(q)
        if arm != "fixed":
            check(q["within_5_percent"] is within_margin(quality["fixed"], q), "wrong error margin")
    return dict(frames=48, transitions=47, missed_parity=failed, timing=report["timing"],
                within_5_percent=quality["gpu"]["within_5_percent"], strict=quality["gpu"]["strict"],
                peak_rmse_frame=quality["gpu"]["peak_rmse_frame"])


def research():
    water, mist, rig = map(lines, ("pour", "cloud", "face"))
    check([x["frame"] for x in water] == list(range(120)) and
          [x["step"] for x in mist] == list(range(1, 121)), "missing transport steps")
    check(all(x["particles"]*64 == x["particle_mm3"] > 0 and x["reserve_mm3"] >= 0
              and x["particle_mm3"] + x["reserve_mm3"] == 55296 for x in water)
          and not water[-1]["reserve_mm3"] and any(x["wall_contacts"] for x in water)
          and any(x["base_contacts"] for x in water), "incomplete pour")
    def discrepancy(field):
        return max(abs(x[field]/x["particle_mm3"]-1) for x in water)
    outside = max(x["outside"] for x in water)
    mesh = discrepancy("mesh_mm3")
    drift = max(abs(x["mass"]/1724-1) for x in mist)
    error = max(x["error_cells"] for x in mist)
    check([(x["frame"], x["yaw"]) for x in rig] == [(i, y) for i in range(48) for y in (-30, 30)],
          "incomplete head sweep")
    check(all(x["hair_px"] > 0 and not x["misses"] for x in rig)
          and min(x["blink"] for x in rig) == 0 and max(x["blink"] for x in rig) == 1
          and max(x["smile"] for x in rig) > 0, "missing landmarks, blink or expression")
    clearance = min(x["gap_min_mm"] for x in rig)
    fraction = max(x["median_fraction"] for x in rig)
    return dict(pour=dict(outside=outside, fitted_max_relative_error=mesh,
                          raw_max_relative_error=discrepancy("unconstrained_mm3"),
                          passed=outside == 0 and mesh <= .02),
                transport=dict(max_relative_drift=drift, max_error_cells=error,
                               passed=drift <= .03 and error <= 1),
                synthetic_face=dict(min_gap_mm=clearance, worst_pose_median_fraction=fraction,
                                    passed=fraction <= .03 and clearance > 0))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--require-timing", action="store_true", help="fail unless both original 48-frame timing gates pass")
    args = p.parse_args()
    pilot = fitting()
    blind = holdout("holdout", "assisted", 12)
    followup = holdout("followup", "followup-side", 11)
    controls = {name: sampling(name) for name in ("field", "clock", "micro", "perfume", "fhd-matched")}
    controls["fhd-perfume6"] = sampling("fhd-perfume6", scene="perfume", noise=.16, edge_samples=32, history=False)
    controls["fhd-tail-field"] = sampling("fhd-tail-field", scene="field", start=44, noise=0.16, edge_samples=32, history=False)
    controls["fhd-tail-perfume"] = sampling("fhd-tail-perfume", scene="perfume", start=44, noise=0.13, edge_samples=32, history=False)
    controls["fhd-clock"] = sampling("fhd-clock", scene="clock", start=24, noise=0.08, edge_samples=64, history=False)
    controls["fhd-micro"] = sampling("fhd-micro", scene="micro", start=24, noise=0.16, edge_samples=32, history=False)
    gates = {name: full_hd(name) for name in ("field", "perfume")}
    faster = {name: full_hd(name, "-low") for name in gates}
    overlap = {name: full_hd(name, "-overlap") for name in gates}
    calibrated = full_hd("perfume", recording="glass13", noise=.13)
    sweeps = {name: sweep("sweep-" + name, name) for name in ("field", "perfume", "clock", "micro")}
    sweeps["refine-perfume"] = sweep("refine-perfume", "perfume", refined=True)
    sweeps["fhd-field"] = sweep("fhd-sweep", "field", wide=True)
    sweeps["fhd-perfume"] = sweep("fhd-glass-sweep", "perfume", wide=True)
    glass_rows = document("fhd-glass-sweep")["takes"]
    for key in ("fhd-perfume5", "fhd-perfume6"):
        for source in document(key)["takes"]:
            match, = [r for r in glass_rows if (r["mode"], r["noise"]) == (source["mode"], source["noise"])]
            check(source["pngs"] == match["pngs"] and source.get("quality") == match.get("quality"),
                  "glass sweep changed a control")
    pixels = {k: parity(k, "fhd-sweep", path) for k, path in
              (("prefix3", "trial-nohistory"), ("prefix5", "trial5"), ("prefix6", "trial6"))}
    for key, gpu in (("glass5", "perfume5"), ("glass6", "48-perfume-low")):
        pixels[key] = parity(key, "fhd-glass-sweep", gpu)
    for key in ("glass13", "contact13"):
        pixels[key] = parity(key, "fhd-glass-sweep", key)
    pixels["tail-field"] = parity("tail-field", "fhd-tail-field", "48-field-low")
    pixels["tail-perfume"] = parity("tail-perfume", "fhd-tail-perfume", "contacttail")
    precision = {key: convergence(key) for key in ("field", "perfume", "clock", "micro")}
    profiles = {key: profile(key) for key in ("48-field", "48-field-overlap", "48-perfume",
                                              "48-perfume-overlap", "specialized-clock", "specialized-micro")}
    print(json.dumps(dict(pilot=pilot, holdout=blind, followup=followup, edits=editing(),
                          unchanged_square=original_frames(),
                          transport_replay=editing("agents-replay"),
                          vertex_motion={w: deformation(w) for w in (160, 288)},
                          offline_model=language_controls(),
                          research=research(), cpu_controls=controls, full_hd=gates,
                          low_budget=faster, overlapped=overlap, calibrated_glass=calibrated, sweeps=sweeps, parity=pixels,
                          matched_takes={k: matched_take(k, document("sequence-" + k)) for k in gates},
                          warm_profiles_ms=profiles, precision=precision), indent=2, allow_nan=False), flush=True)
    if args.require_timing and not all(r["timing"] for r in gates.values()):
        raise SystemExit("Full HD timing gate not met")


if __name__ == "__main__":
    main()
