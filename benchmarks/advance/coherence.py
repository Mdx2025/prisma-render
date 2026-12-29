"""Compare animation errors with and without temporal history in moving views."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from io import StringIO
from math import sqrt
from pathlib import Path
from statistics import median
import subprocess
import json

from motion import ROOT, Session, setup, decode


def compare(ref, frames):
    # RGB8 residuals relative to the matching high-sample pose. Subtracting
    # successive residuals is not the same as penalising all image motion.
    n = len(ref[0])
    previous = None
    errors, deltas = [], []
    for a, b in zip(ref, frames):
        residual = [x-y for x,y in zip(a,b)]
        errors.append(sqrt(sum(x*x for x in residual)/n))
        if previous is not None:
            deltas.append(sqrt(sum((x-y)**2 for x,y in zip(residual,previous))/n))
        previous = residual
    return dict(median_rmse=median(errors), worst_rmse=max(errors),
                median_residual_delta=median(deltas), worst_residual_delta=max(deltas),
                rmse=errors, residual_delta=deltas)


def run(session, name, args):
    args.seconds = 5 if name == "micro" else 2
    args.no_history = True
    args.slices = 2
    args.fps = 24
    config = setup(session, name, args)
    results, stats = {}, {}
    # Twelve consecutive shutter intervals in the middle of the take. All
    # times and the lens path are fixed, even when the sample count changes.
    start = args.seconds/2 - .25
    for tag, spp, temporal in (("reference", args.reference, False),
                               ("single", args.spp, False), ("history", args.spp, True)):
        folder = args.out/(name+"-"+tag)
        opts = dict(config, start=start, end=start+.5, spp=spp, out=str(folder), temporal=temporal)
        if tag == "reference":
            opts["photo"] = dict(config["photo"], seed=229)
        with redirect_stdout(StringIO()):
            info = session.animate(opts)
        assert info["rendered"] == 12 and info["device"] == "cpu"
        stats[tag] = {k:info.get(k,0) for k in ("render_ms","reprojected_pixels","moving_pixels")}
        results[tag] = [decode(folder/f"frame-{i:04d}.png",args.width) for i in range(12)]
    assert results["single"][0] == results["history"][0], "history leaked from an earlier take"
    record = dict(case=name, width=args.width, spp=args.spp, reference=args.reference,
                  fps=args.fps, frames=12, start=start, stats=stats,
                  seed=config["photo"].get("seed", 0), reference_seed=229,
                  single=compare(results["reference"],results["single"]),
                  history=compare(results["reference"],results["history"]))
    print(json.dumps(record), flush=True)
    return record


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cases", nargs="+", choices=("clock","micro","field"),
                        default=("clock","micro","field"))
    parser.add_argument("--width", type=int, default=160)
    parser.add_argument("--spp", type=int, default=16)
    parser.add_argument("--reference", type=int, default=128)
    parser.add_argument("--workers", type=int, default=4)
    a = parser.parse_args()
    if not 2 <= a.spp < a.reference <= 256 or a.spp%2 or a.reference%2:
        parser.error("choose even sample counts, with a higher-sample reference")
    a.out.mkdir(parents=True, exist_ok=False)
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as worker:
        s = Session(worker)
        summary = [run(s,name,a) for name in a.cases]
        (a.out/"coherence.json").write_text(json.dumps(summary, indent=2)+"\n")
