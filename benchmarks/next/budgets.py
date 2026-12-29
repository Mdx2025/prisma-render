"""Predeclared CPU sweep. The 160x90 screen is not a Full HD quality result.

Use one independent, unfiltered reference (seed 229), a second reference
(seed 719), and a fixed 192 spp control with history. Independently measure
the no-history control. Neither a lower sample count nor a post-hoc change
to a threshold is a faster implementation of the same estimator.
"""

from argparse import ArgumentParser, Namespace
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
from takes import CASES, ROOT, Session, compare, configure, paired_quality, render, require
from receipts import brief, checked

# Report every result, including all rejected candidates.
TRIALS = [(.06, 64, True), (.06, 64, False), (.08, 64, False),
          (.1, 64, False), (.12, 64, False), (.12, 32, False), (.16, 32, False)]


# Follow-up, not part of the initial screen. Measure before choosing a
# glass budget. Report the original, rejected 0.16 result separately too.
REFINED = [(x, 32, False) for x in (.13, .135, .14, .15, .155)]


def study(case, args, trials=TRIALS):
    opts = Namespace(width=160, height=90, frames=48, first=0, spp=192, ref_spp=256,
                     workers=args.workers, out=args.out, device="cpu", no_history=False, resident=False)
    rows = []
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        session = Session(proc)
        scene = configure(session, case, opts)
        reference = render(session, opts, case, scene, "reference")
        rows.append(reference)
        for label in ("repeat", "fixed", "no_history"):
            item = render(session, opts, case, scene, label)
            compare(args.out/case, item, reference, opts)
            rows.append(item)
        for i, (noise, edges, history) in enumerate(trials):
            opts.noise, opts.edge_samples, opts.no_history = noise, edges, not history
            item = render(session, opts, case, scene, "adaptive", i)
            compare(args.out/case, item, reference, opts)
            limit = rows[2] if history else rows[3]
            item.update(vs_original=paired_quality(rows[2]["quality"], item["quality"]),
                        vs_matched_history=paired_quality(limit["quality"], item["quality"]),
                        median_spp=median(f["mean_spp"] for f in item["frames"]))
            rows.append(item)
    for row in rows:
        events = row.pop("frames")
        row["png_set_sha256"] = sha256(b"".join(bytes.fromhex(f["sha256"]) for f in events)).hexdigest()
    return dict(case=case, frames=48, width=160, height=90, workers=args.workers,
                worker_sha256=sha256((ROOT/"build/studio").read_bytes()).hexdigest(), takes=rows)


def compare_prefixes(matched, alternatives):
    """Combine independent takes.py outputs without rendering or rescaling them."""
    a = json.loads(matched.read_bytes())
    settings = ("case", "width", "height", "first", "frame_count", "slices", "shutter", "fps", "worker_sha256")
    common = {k: a[k] for k in settings}
    opts = Namespace(width=a["width"], height=a["height"], frames=a["frame_count"])
    expected = {"reference", "repeat", "fixed", "adaptive"}
    records = {row["mode"]: row for row in a["takes"]}
    require(set(records) == expected and len(a["takes"]) == len(records), "missing controls")
    ref = records["reference"]
    path = matched.parent/a["case"]
    require(ref["seed"] == 229 and not ref["denoise"] and not ref["temporal"] and ref["spp"] >= 256
            and records["repeat"]["seed"] == 719, "expected independent controls")
    fixed = records["fixed"]
    require(fixed["spp"] == 192 and fixed["temporal"] and fixed["denoise"] and fixed["seed"] == 0,
            "expected a fixed 192 spp reference budget")
    rows = []
    sources = [(path, ref), (path, records["repeat"]), (path, fixed)]
    for index in range(len(TRIALS)):
        if index:
            noise, edges, _ = TRIALS[index]
            file = alternatives/f"sample{index}"/(a["case"]+".json")
        else:
            file = alternatives/"without"/(a["case"]+".json")
        report = json.loads(file.read_bytes())
        require(all(report[k] == common[k] for k in settings), "mismatched poses")
        row, = report["takes"]
        require(not row["temporal"] and row["denoise"] and row["spp"] == 192 and row["seed"] == 0,
                "unexpected no-history candidate")
        if not index:
            require(row["mode"] == "no_history" and row["noise"] == 0, "missing fixed no-history control")
            without = row
            sources.extend([(file.parent/a["case"], row), (path, records["adaptive"])])
        else:
            require(row["mode"] == "adaptive" and row["noise"] == noise and row["edge_samples"] == edges,
                    "changed noise budget")
            sources.append((file.parent/a["case"], row))
    base = records["adaptive"]
    require(base["temporal"] and base["spp"] == 192 and base["noise"] == .06 and
            base.get("edge_samples", 64) == 64 and base["seed"] == 0 and base["denoise"],
            "changed adaptive control")
    for folder, take in sources:
        require(len(take["frames"]) == opts.frames and take["device"] == "cpu" and take["repeat"] == 0,
                "incomplete CPU take")
        for i, event in enumerate(take["frames"]):
            checked(folder/(take["mode"]+"-0")/f"frame-{i:04d}.png",
                    event, i, a["fps"], a["first"], "cpu")
        if take is not ref:
            compare(folder, take, ref, opts, reference_folder=path)
        if take["mode"] == "adaptive":
            control = fixed if take["temporal"] else without
            take.update(vs_original=paired_quality(fixed["quality"], take["quality"]),
                        vs_matched_history=paired_quality(control["quality"], take["quality"]),
                        median_spp=median(f["mean_spp"] for f in take["frames"]))
        rows.append(dict({k: v for k, v in take.items() if k != "frames"},
                         pngs=[e["sha256"] for e in take["frames"]]))
    return dict(common, takes=rows)


def compare_glass(controls, files):
    """Re-score each no-history take, using one fixed control and two distinct seeds."""
    result = {"takes": []}
    fixed, candidates = None, {}
    keys = ("case", "width", "height", "first", "frame_count", "fps", "slices", "shutter", "worker_sha256")
    for file in files:
        doc = json.loads(file.read_bytes())
        require(doc["case"] == "perfume" and all(not t["temporal"] for t in doc["takes"]),
                "expected a glass take without history")
        counts = {t["noise"]: median(f["mean_spp"] for f in t["frames"])
                  for t in doc["takes"] if t["mode"] == "adaptive"}
        # brief checks each image and the whole exposure against the very same
        # independent controls. Never trust a score already in a candidate.
        data = brief(file.parent, doc, controls)
        if not result["takes"]:
            result.update({k: data[k] for k in keys})
            result["takes"].extend(t for t in data["takes"] if t["mode"] in ("reference", "repeat"))
        for t in data["takes"]:
            if t["mode"] == "fixed":
                require(fixed is None, "multiple fixed controls")
                fixed = t
            elif t["mode"] == "adaptive":
                noise = t["noise"]
                require(t["edge_samples"] == 32 and noise not in candidates, "unexpected or repeated budget")
                candidates[noise] = dict(t, median_spp=counts[noise])
    require(fixed and candidates, "expected a fixed control and at least one adaptive take")
    result["takes"].append(fixed)
    for _, t in sorted(candidates.items()):
        t["within_5_percent"] = paired_quality(fixed["quality"], t["quality"])
        result["takes"].append(t)
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--cases", nargs="+", choices=CASES, default=["field", "perfume"])
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--refine", action="store_true", help="run follow-up budgets between .12 and .16")
    mode.add_argument("--glass", type=Path, nargs="+", metavar="JSON",
                      help="compare a reference/repeat JSON and one or more no-history glass takes")
    mode.add_argument("--compare", nargs=2, metavar=("CONTROL_JSON", "PREFIX_DIR"), type=Path,
                   help="score takes.py candidate folders against a separately rendered control")
    args = p.parse_args()
    if args.compare or args.glass:
        result = (compare_prefixes(*args.compare) if args.compare else
                  compare_glass(args.glass[0], args.glass[1:]))
        with args.out.open("x") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
        raise SystemExit(0)
    args.out.mkdir(parents=True)
    for case in args.cases:
        result = study(case, args, REFINED if args.refine else TRIALS)
        (args.out/(case+".json")).write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
