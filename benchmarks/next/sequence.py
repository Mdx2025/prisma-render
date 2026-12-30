"""Score one uncut physical take against stateless, possibly sharded CPU controls.

A shard is never a timing sample. Form the time series before computing changes
of the residual; otherwise a bad transition can disappear at a block boundary.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from receipts import checked
from schedule import read_take
from takes import CASES, paired_quality, quality_summary, require, residuals


def adaptive_count(event, settings):
    """Equal budgets need not produce the same stopping mask on two devices."""
    pixels = settings["width"] * settings["height"]
    count = event["samples_taken"]
    require(type(count) is int and 0 < count <= pixels * 192
            and abs(event["mean_spp"] - count / pixels) <= .000501,
            "inconsistent adaptive sample count")
    return count


def controls(paths, settings):
    keys = ("case", "width", "height", "fps", "shutter", "slices")
    frames = {mode: {} for mode in ("reference", "fixed", "adaptive")}
    span = range(settings["first"], settings["first"] + settings["frames"])
    reports = []
    for path in paths:
        raw = path.read_bytes()
        data = json.loads(raw)
        n, start = data["frame_count"], data["first"]
        require(type(n) is int and type(start) is int and n >= 2 and start in span and start+n-1 in span,
                "CPU report outside the comparison interval")
        require(all(data[k] == settings[k] for k in keys) and data["worker_sha256"] == settings["worker"],
                "different worker, camera, scene or shutter")
        used = []
        for take in data["takes"]:
            label = take["mode"]
            if label == "repeat" or take["temporal"]:
                continue  # Independent noise study or a separate stateful arm.
            mode = "fixed" if label == "no_history" else label
            require(mode in frames and mode not in used and take["repeat"] == 0 and
                    take["device"] == "cpu" and len(take["frames"]) == n, "wrong CPU take")
            ref = mode == "reference"
            adaptive = mode == "adaptive"
            require(take["spp"] == (256 if ref else 192) and take["denoise"] is (not ref)
                    and take["temporal"] is False and take["seed"] == (229 if ref else 0)
                    and take["noise"] == (settings["noise"] if adaptive else 0)
                    and take.get("edge_samples", 0) == (settings["edge_samples"] if adaptive else 0),
                    "wrong CPU seed, filtering or sample budget")
            used.append(mode)
            folder = path.parent/data["case"]/(label+"-0")
            for i, event in enumerate(take["frames"]):
                require(start+i not in frames[mode], "overlapping CPU poses")
                png = checked(folder/f"frame-{i:04d}.png", event, i, data["fps"], start, "cpu")
                count = adaptive_count(event, settings) if adaptive else None
                frames[mode][start+i] = (png, event["sha256"], count)
        require(used, "unused report or stateful controls")
        reports.append(dict(first=start, count=n, modes=used, threads=data["workers"], sha256=sha256(raw).hexdigest()))
    for arm in frames.values():
        require(set(arm) == set(span) and len({digest for _, digest, _ in arm.values()}) == len(span),
                "missing coverage or repeated CPU frames")
    return frames, reports


def score(frames, settings):
    span = range(settings["first"], settings["first"] + settings["frames"])
    width, height = settings["width"], settings["height"]
    summaries = {}
    rows = [dict(frame=i, images={k: arm[i][1] for k, arm in frames.items()}) for i in span]
    for arm in ("fixed", "adaptive", "gpu"):
        if arm not in frames:
            continue
        previous = None
        for i, row in zip(span, rows):
            row[arm], previous = residuals(frames[arm][i][0], frames["reference"][i][0], width, height, previous)
        report = quality_summary([row[arm] for row in rows])
        report["peak_rmse_frame"] += settings["first"]
        if arm != "fixed":
            report["within_5_percent"] = paired_quality(summaries["fixed"], report)
        summaries[arm] = report
    if "gpu" in frames:
        for i, row in zip(span, rows):
            q, _ = residuals(frames["gpu"][i][0], frames["adaptive"][i][0], width, height, None)
            row["samples_taken"] = {arm: frames[arm][i][2] for arm in ("adaptive", "gpu")}
            row["parity"] = dict(rmse=q["rmse"], peak=q["peak"], within_two=q["within_two"],
                                 passed=q["rmse"] <= 1 and q["within_two"] >= .995)
    return rows, summaries


def sequence(capture, paths):
    raw = (capture/"evidence.json").read_bytes()
    settings = json.loads(raw)
    scene = settings["case"]
    require(scene in CASES and 0 < settings["noise"] <= 1 and 1 <= settings["edge_samples"] <= 192,
            "unknown scene or adaptive settings")
    take, = settings["groups"]["B"]
    require(take["label"] == "B0" and take["query_passes"] == 1 and take["batch"] == 16,
            "use the production traversal")
    overlap = bool(take["frames"][0]["overlapped_slices"])
    identity, clock = read_take(capture, scene, overlap, settings["noise"], settings["edge_samples"])
    digest = sha256(raw).hexdigest()
    require(clock["report_sha256"] == digest, "capture changed")
    imgs, reports = controls(paths, settings)
    imgs["gpu"] = {i: (checked(capture/"B0"/f"frame-{i:04d}.png", event, i, 24, 0, "gpu"),
                       event["sha256"], adaptive_count(event, settings))
                   for i, event in enumerate(take["frames"])}
    rows, summary = score(imgs, settings)
    return dict(case=scene, width=1920, height=1080, worker=identity["worker"], shader=identity["shader"],
                capture_sha256=digest, adapter=identity["adapter"], overlap=overlap, timing=clock["timing"],
                noise=settings["noise"], edge_samples=settings["edge_samples"], spp=192, reference_spp=256,
                seed=0, reference_seed=229, temporal=False, blocks=reports, rows=rows, quality=summary,
                parity_frames=sum(r["parity"]["passed"] for r in rows))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="measure.py folder with all its original B0 PNGs")
    parser.add_argument("controls", type=Path, nargs="+", help="takes.py reports, complete no-history coverage")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = sequence(args.capture, args.controls)
    with args.out.open("x") as f:
        print(json.dumps(result, indent=2, allow_nan=False), file=f)
    print("Matched-budget parity:", result["parity_frames"], "/ 48")
    print("Within 5% of fixed:", result["quality"]["gpu"]["within_5_percent"])
    print("Single-take time:", result["timing"], "absolute quality:", result["quality"]["gpu"]["strict"])
    require(result["parity_frames"] == 48, "device parity failed; see report")


if __name__ == "__main__":
    main()
