"""Recheck a takes.py directory or compare a physical capture to matched CPU PNGs.

No renderer, device, network or source photographs needed for this pass. PNG
hashes, dimensions, pose times and exposure budgets precede pixel comparisons.
"""

from argparse import ArgumentParser, Namespace
from hashlib import sha256
import json
import math
from pathlib import Path

from takes import CASES, VARIANTS, compare, paired_quality, quantiles, require, residuals


def checked(path, event, i, fps, start, device):
    require(event["frame"] == i and event["ok"] and not event["reused"]
            and event["device"] == device and not event.get("fallback")
            and math.isclose(event["time"], (i+start)/fps), "unexpected pose")
    raw = path.read_bytes()
    require(len(raw) == event["bytes"] and sha256(raw).hexdigest() == event["sha256"],
            f"changed frame: {path}")
    return path


def brief(root, report, controls=None):
    """Summarize a complete run, optionally joining a separately rendered CPU reference pair."""
    case = report["case"]
    start, n = report.get("first", 0), report["frame_count"]
    require(case in CASES and 0 <= start <= 46 and 2 <= n <= 48-start, "unexpected scene or frame range")
    reference_root = root
    if controls is not None:
        source = json.loads(controls.read_bytes())
        fields = ("case", "first", "width", "height", "frame_count", "fps", "slices", "shutter", "worker_sha256")
        require(all(report[key] == source[key] for key in fields), "different camera, poses or worker")
        refs = source["takes"]
        seeds = {"reference": 229, "repeat": 719}
        require(len(refs) == 2 and {r["mode"] for r in refs} == set(seeds)
                and all(r["repeat"] == 0 and r["device"] == "cpu" and r["seed"] == seeds[r["mode"]]
                        and r["spp"] == refs[0]["spp"] >= 256 and not r["temporal"]
                        and not r["denoise"] and not r["noise"] for r in refs), "invalid independent pair")
        require(report["takes"] and all(row["mode"] in ("fixed", "adaptive") and row["repeat"] == 0
                and row["device"] == "cpu" and row["spp"] == 192 and row["denoise"] and row["seed"] == 0
                and row["temporal"] == report["takes"][0]["temporal"]
                and (row["noise"] > 0) == (row["mode"] == "adaptive")
                and "quality" not in row and "within_5_percent" not in row for row in report["takes"]),
                "expected unscored matched CPU takes")
        report["reference_host"] = {k: source[k] for k in ("platform", "workers")}
        report["takes"].extend(refs)
        reference_root = controls.parent

    rows = {}
    for take in report["takes"]:
        label, repeat = take["mode"], take["repeat"]
        frames = take["frames"]
        require(len(frames) == len({e["sha256"] for e in frames}) == n, "missing or repeated frame")
        require(label in VARIANTS and type(repeat) is int and 0 <= repeat < 3, "invalid take name")
        if label == "vertex":
            mapped = take.get("history", {}).get("mapped_pixels")
            require(take["temporal"] and type(mapped) is int and 0 <= mapped <=
                    (n-1)*report["width"]*report["height"], "missing vertex history")
        folder = reference_root if label in ("reference", "repeat") else root
        files = folder/case/f"{label}-{repeat}"
        for i, e in enumerate(frames):
            checked(files/f"frame-{i:04d}.png", e, i, report["fps"], start, take["device"])
        require(quantiles(e["total_ms"]/1000 for e in frames) == take["seconds"], "inconsistent timing")
        require((label, repeat) not in rows, "duplicate take")
        rows[label, repeat] = take
    if ("reference", 0) in rows:
        reference = rows["reference", 0]
        for key, take in rows.items():
            if take is reference:
                continue
            external = controls is not None and key[0] != "repeat"
            saved = None if external else take["quality"]
            compare((reference_root if key[0] == "repeat" else root)/case, take, reference,
                    Namespace(frames=n, width=report["width"], height=report["height"]),
                    reference_folder=reference_root/case)
            require(external or take["quality"] == saved, "changed quality summary")
        for (mode, i), take in rows.items():
            if mode in ("adaptive", "vertex") and ("fixed", i) in rows:
                if mode == "vertex":
                    base = rows["fixed", i]
                    require(all(base[k] == take[k] for k in ("temporal", "spp", "seed", "denoise", "noise", "device"))
                            and base["frames"][0]["sha256"] == take["frames"][0]["sha256"],
                            "vertex comparison changed the starting image")
                result = paired_quality(rows["fixed", i]["quality"], take["quality"])
                if controls is not None:
                    take["within_5_percent"] = result
                else:
                    require(result == take["within_5_percent"], "inconsistent relative quality gate")
    for take in report["takes"]:
        frames = take.pop("frames")
        take["pngs"] = [e["sha256"] for e in frames]
        take["total_ms"] = [e["total_ms"] for e in frames]
        if "quality" in take:
            take["frame_rmse"] = [round(e["quality"]["rmse"], 6) for e in frames]
    return report


def capture_indices(start, length, first, count, temporal):
    """Pair a CPU range with B0. Never discard the prefix of a temporal run."""
    require(all(type(x) is int for x in (start, length, first, count))
            and 0 <= first <= start < start + length <= first + count <= 48, "missing poses")
    require(not temporal or start == first, "different temporal history")
    return range(start - first, start - first + length)


def match(root, history, capture):
    """Compare same-sample CPU/GPU output, not low-budget previews to a proxy truth."""
    run = json.loads((capture/"evidence.json").read_bytes())
    require(history["case"] in CASES, "unknown scene")
    mode = "adaptive" if run["noise"] else "fixed"
    base = next(t for t in history["takes"] if t["mode"] == mode and t["repeat"] == 0)
    require(all(run[k] == history[k] for k in ("case", "width", "height", "slices", "fps"))
            and run["samples"] == base["spp"] and run["noise"] == base["noise"]
            and base["temporal"] == run.get("temporal", True)
            and base.get("edge_samples", min(64, base["spp"]) if base["noise"] else 0)
            == run.get("edge_samples", min(64, run["samples"]) if run["noise"] else 0)
            and run.get("shutter", .42) == history["shutter"]
            and base["device"] == "cpu" and base["seed"] == 0
            and history["shutter"] == .42 and base["denoise"] and not run["replay"], "different settings")
    group = run["groups"]["B"][0]
    require(group["label"] == "B0", "wrong take")
    require(history["worker_sha256"] == run["worker"], "different CPU worker builds")
    start = history.get("first", 0)
    indices = capture_indices(start, history["frame_count"], run["first"], run["frames"], base["temporal"])
    checks = []
    require(len(base["frames"]) == len(indices) and len(group["frames"]) == run["frames"],
            "missing or extra poses")
    for i, j in enumerate(indices):
        a, b = base["frames"][i], group["frames"][j]
        cpu = checked(root/history["case"]/(mode+"-0")/f"frame-{i:04d}.png",
                      a, i, run["fps"], start, "cpu")
        gpu = checked(capture/"B0"/f"frame-{j:04d}.png", b, j, run["fps"], run["first"], "gpu")
        q, _ = residuals(gpu, cpu, run["width"], run["height"], None)
        checks.append(dict(frame=start+i, cpu=a["sha256"], gpu=b["sha256"],
                           passed=q["rmse"] <= 1 and q["within_two"] >= .995, **q))
    require(len(checks) == history["frame_count"], "incomplete capture")
    return dict(case=run["case"], width=run["width"], height=run["height"], mode=mode,
                cpu_worker=history["worker_sha256"], gpu_worker=run["worker"],
                resident=bool(run.get("resident")), checks=checks)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("take", type=Path, help="uncut report from takes.py")
    option = p.add_mutually_exclusive_group()
    option.add_argument("--capture", type=Path, help="hardware.py directory, B0 compared to the CPU")
    option.add_argument("--controls", type=Path, help="separate CPU report with reference and repeat seeds")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    doc = json.loads(args.take.read_bytes())
    result = (match(args.take.parent, doc, args.capture) if args.capture else brief(args.take.parent, doc, args.controls))
    with args.out.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")
    print(args.out, "verified", flush=True)
    if args.capture:
        require(all(q["passed"] for q in result["checks"]), "CPU/GPU mismatch (see report)")


if __name__ == "__main__":
    main()
