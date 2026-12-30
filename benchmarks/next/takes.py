"""Separate image quality, shot time and the independent-reference noise floor."""

import argparse
from array import array
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "benchmarks/advance"), str(ROOT / "studio"), str(ROOT)]
import motion
from animation import frame_count
from cli import Session
from create import orbit
from examples.create.studies import studio_lights
from author import study
from filters import edges
from model import require
from quality import decode_png

CASES = ("field", "perfume", "clock", "micro")
DEFAULT_MODES = ("reference", "repeat", "fixed", "adaptive", "no_history", "no_filter")
VARIANTS = (*DEFAULT_MODES, "vertex")
QUALITY = ("rmse", "edge_mae", "residual_change")


def quantiles(values):
    values = sorted(values)
    require(values and all(math.isfinite(v) for v in values), "missing or invalid observation")
    return dict(median=median(values), p95=values[math.ceil(.95*len(values))-1], maximum=max(values))


def rms(values):
    return math.sqrt(sum(x*x for x in values)/len(values))


def residuals(path, ref, width, height, previous):
    original = decode_png(ref.read_bytes(), width, height)
    image = decode_png(path.read_bytes(), width, height)
    err = array("h", (a-b for a, b in zip(original, image)))
    ref_edges, current = edges(original, width), edges(image, width)
    n = ref_sum = sample_sum = error = 0
    for a, b in zip(ref_edges, current):
        if a >= 16:
            n += 1
            ref_sum += a
            sample_sum += b
            error += abs(a-b)
    require(n, "reference has no measurable edges")
    q = dict(rmse=rms(err), edge_mae=error/n, edge_ratio=sample_sum/ref_sum,
             within_two=sum(abs(x) <= 2 for x in err)/len(err), peak=max(map(abs, err)))
    if previous is not None:
        q["residual_change"] = math.sqrt(sum((a-b)**2 for a, b in zip(err, previous))/len(err))
    return q, err


def configure(session, case, args):
    if case == "perfume":
        data = study("perfume")
        session.update(data)
        opts = dict(photo=studio_lights("perfume", data, 150),
                    camera=orbit(data["camera"], seconds=2, degrees=45, keys=9))
    else:
        opts = motion.setup(session, case, argparse.Namespace(
            seconds=2, fps=24, workers=args.workers, slices=2, width=args.width,
            spp=args.spp, no_history=False, out=args.out))
    require(not session.stats.get("notes"), "incomplete study")
    # The wider gate can see a real softbox. Do not remove it from reflection,
    # lighting, shadow queries or the reference/candidate comparison.
    opts["photo"].update(hide_panels=args.width > args.height, detail=True, denoise=True)
    return opts


def exclusive_end(first, n):
    # CLI start and end are independent decimal inputs. Moving end down
    # just one ULP still creates five frames for 16:20. End halfway between
    # the last center and the next one. Poses and shutter stay unchanged.
    end = (first + n - .5) / 24
    require(frame_count(first/24, end, 24) == n, "inexact shot boundary")
    return end


def render(session, args, case, opts, label, repeat=0, warmup=False):
    ref = label in ("reference", "repeat")
    adaptive = label == "adaptive"
    device = "cpu" if ref else args.device
    photo = dict(opts["photo"], seed={"reference": 229, "repeat": 719}.get(label, 0),
                 denoise=not ref and label != "no_filter", oidn=False)
    photo.pop("noise", None)
    photo.pop("edge_samples", None)
    if adaptive:
        photo.update(noise=args.noise, edge_samples=min(args.edge_samples, args.spp))
    samples = args.ref_spp if ref else args.spp
    n = 1 if warmup else args.frames
    folder = args.out/case/(label+"-"+str(repeat)+("-warmup" if warmup else ""))
    output = StringIO()
    params = dict(opts, width=args.width, height=args.height, start=args.first/24,
                  end=exclusive_end(args.first, n), fps=24, shutter=.42, slices=2, spp=samples,
                  workers=args.workers if device == "cpu" else 0, profile=True,
                  temporal=not ref and label != "no_history" and not args.no_history, photo=photo, device=device,
                  out=str(folder))
    if label == "vertex":
        params["vertex_history"] = True
    if args.resident and device == "gpu" and photo["denoise"]:
        params["resident"] = True
    start = perf_counter()
    with redirect_stdout(output):
        status = session.animate(params)
    elapsed = perf_counter()-start
    events = [json.loads(line) for line in output.getvalue().splitlines()]
    require(len(events) == n == status["rendered"] and status["device"] == device
            and not status["software"] and not status["reused"] and status["slices"] == 2
            and (status["width"], status["height"]) == (args.width, args.height), "unexpected take")
    for i, event in enumerate(events):
        require(event["frame"] == i and event["ok"] and not event["reused"]
                and event["device"] == device and not event.get("fallback")
                and math.isclose(event["time"], (args.first+i)/24)
                and 0 < event["render_ms"] <= event["total_ms"], "invalid frame receipt")
        path = Path(event.pop("path"))
        require(path == folder / f"frame-{i:04d}.png" and path.stat().st_size == event["bytes"],
                "wrong frame or missing bytes")
        event["sha256"] = sha256(path.read_bytes()).hexdigest()
    require(len({e["sha256"] for e in events}) == n, "duplicated moving frame")
    seconds = quantiles(e["total_ms"]/1000 for e in events)
    timing = dict(seconds=seconds, wall_s=elapsed, under_10=sum(e["total_ms"] < 10000 for e in events))
    if n == 48 and (args.width, args.height) == (1920, 1080):
        timing.update(call_timing=seconds["median"] <= 8 and seconds["p95"] <= 10 and elapsed < 480,
                      all_under_10=seconds["maximum"] < 10)
    if params["temporal"] and "vertex" in args.modes:
        timing["history"] = {key: status.get(key, 0)
                             for key in ("reprojected_pixels", "moving_pixels", "mapped_pixels")}
    print(case, folder.name, timing, flush=True)
    return dict(mode=label, repeat=repeat, device=device, spp=samples, temporal=params["temporal"],
                seed=photo["seed"], denoise=photo["denoise"], noise=photo.get("noise", 0),
                edge_samples=photo.get("edge_samples", 0),
                **timing, frames=events)


def compare(folder, actual, reference, args, *, reference_folder=None):
    prior = None
    for i, event in enumerate(actual["frames"]):
        name = f"frame-{i:04d}.png"
        crop = folder/(actual["mode"]+"-"+str(actual["repeat"]))/name
        gt = (reference_folder or folder)/"reference-0"/name
        require(sha256(gt.read_bytes()).hexdigest() == reference["frames"][i]["sha256"]
                and sha256(crop.read_bytes()).hexdigest() == event["sha256"], "frame changed")
        event["quality"], prior = residuals(crop, gt, args.width, args.height, prior)
    measurements = [e["quality"] for e in actual["frames"]]
    actual["quality"] = quality_summary(measurements)


def quality_summary(measurements):
    summary = {k: quantiles(q[k] for q in measurements if k in q) for k in QUALITY}
    summary["edge_ratio_min"] = min(q["edge_ratio"] for q in measurements)
    summary["edge_ratio_max"] = max(q["edge_ratio"] for q in measurements)
    summary["peak_rmse_frame"] = max(range(len(measurements)), key=lambda i: measurements[i]["rmse"])
    summary["strict"] = (summary["rmse"]["maximum"] <= 2.5
                         and .8 <= summary["edge_ratio_min"] and summary["edge_ratio_max"] <= 1.15
                         and summary["residual_change"]["median"] <= 2
                         and summary["residual_change"]["maximum"] <= 3.5)
    return summary


def paired_quality(fixed, proposed):
    return all(proposed[k][stat] <= 1.05*fixed[k][stat]
               for k in QUALITY for stat in ("median", "p95"))


def run(args, case):
    result = dict(case=case, width=args.width, height=args.height, fps=24, first=args.first, frame_count=args.frames,
                  slices=2, shutter=.42, workers=args.workers, platform=platform.platform(),
                  worker_sha256=sha256((ROOT/"build/studio").read_bytes()).hexdigest(), takes=[])
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        s = Session(worker)
        opts = configure(s, case, args)
        if args.pairs:
            order = [("reference", 0), ("repeat", 0)]
            for i in range(args.pairs):
                pair = ("fixed", "adaptive") if i % 2 == 0 else ("adaptive", "fixed")
                order.extend((label, i) for label in pair)
        else:
            order = [(label, 0) for label in args.modes]
        for label, i in order:
            if args.pairs and label in ("fixed", "adaptive") and i == 0:
                warm = render(s, args, case, opts, label, i, True)
                result.setdefault("first_frames", {})[label] = warm["wall_s"]
            take = render(s, args, case, opts, label, i)
            result["takes"].append(take)
            (args.out/case/(label+"-"+str(i)+".json")).write_text(json.dumps(take, allow_nan=False))
    records = {(t["mode"], t["repeat"]): t for t in result["takes"]}
    reference = records.get(("reference", 0))
    if reference:
        for (mode, i), take in records.items():
            if take is not reference:
                compare(args.out/case, take, reference, args)
        for (mode, i), take in records.items():
            base = records.get(("fixed", i))
            if mode in ("adaptive", "vertex") and base:
                take["within_5_percent"] = paired_quality(base["quality"], take["quality"])
    if (args.width, args.height, args.frames, args.spp, args.ref_spp, args.pairs) == (1920, 1080, 48, 192, 256, 3):
        pairs = [records[("adaptive", i)] for i in range(3)]
        # A persistent worker times the animate call, not process launch.
        # Passing a screen is not physical-device or quality qualification.
        result["all_pairs_screen"] = all(t["call_timing"] and t["within_5_percent"] for t in pairs)
    (args.out/(case+".json")).write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    p.add_argument("--modes", nargs="+", choices=VARIANTS, default=DEFAULT_MODES)
    p.add_argument("--first", type=int, default=0, help="first pose, counted from zero")
    p.add_argument("--frames", type=int, default=4, help="2..48 consecutive frames at 24 fps")
    p.add_argument("--pairs", type=int, choices=(1, 2, 3), help="replace modes with warm fixed/adaptive pairs and references")
    p.add_argument("--width", type=int, default=160)
    p.add_argument("--height", type=int, default=90)
    p.add_argument("--spp", type=int, default=192)
    p.add_argument("--ref-spp", type=int, default=256)
    p.add_argument("--resident", action="store_true", help="GPU film (filtered candidates only)")
    p.add_argument("--noise", type=float, default=.06)
    p.add_argument("--edge-samples", type=int, default=64)
    p.add_argument("--no-history", action="store_true")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    require(0 < args.noise <= 1 and 1 <= args.edge_samples <= 256, "invalid adaptive options")
    require("vertex" not in args.modes or not (args.no_history or args.pairs),
            "vertex history needs an unpaired temporal take")
    if args.no_history:
        args.modes = [mode for mode in args.modes if mode != "no_history"]
        require(args.modes or args.pairs, "no modes selected")
    require(not args.resident or args.device == "gpu", "resident needs --device gpu")
    require(0 <= args.first <= 46 and 2 <= args.frames <= 48-args.first and 0 < args.noise <= 1, "invalid shot")
    require(len(set(args.cases)) == len(args.cases) and len(set(args.modes)) == len(args.modes),
            "repeated case or mode")
    args.out.mkdir(exist_ok=False, parents=True)
    for case in args.cases:
        run(args, case)


if __name__ == "__main__":
    main()
