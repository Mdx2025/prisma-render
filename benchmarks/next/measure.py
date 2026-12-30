"""Measure one take from subprocess launch to the final PNG, not video encoding.

Use in place of hardware.py --single --pairs 1, or one CPU takes.py mode.
Sample memory out of process. Never turn an isolated timing into a claim
about quality, a set of repeats, or a different machine.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, time_ns

from takes import CASES, ROOT, quantiles, require
from device import video_memory

HERE = Path(__file__).resolve().parent


def subtree_rss(pid):
    """Snapshot sum, not unique pages. Best effort on Linux."""
    pending = [pid]
    seen = set()
    rss = 0
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        path = Path("/proc")/str(key)
        try:
            fields = (path/"status").read_text().splitlines()
            for line in fields:
                if line.startswith("VmRSS:"):
                    rss += int(line.split()[1]) * 1024
            for file in (path/"task").glob("*/children"):
                pending.extend(int(v) for v in file.read_text().split())
        except (OSError, ValueError):
            # Workers can exit between the directory listing and read.
            continue
    return rss or None


def sample(proc, gpu):
    high = {}
    host = count = 0
    while proc.poll() is None:
        count += 1
        host = max(host, subtree_rss(proc.pid) or 0)
        if gpu:
            for reading in video_memory():
                key = reading["source"] + ":" + reading["device"]
                used = reading["total_bytes"] - reading["free_bytes"]
                high[key] = max(high.get(key, 0), used)
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
    require(proc.returncode == 0, "capture failed; no timing result")
    return dict(samples=count, subtree_rss_bytes=host or None, card_used_bytes=high or None)


def run(args):
    common = ["--width", args.width, "--height", args.height, "--first", args.first,
              "--frames", args.frames, "--spp", args.spp, "--workers", args.workers]
    adaptive = args.mode == "adaptive"
    if adaptive:
        common += ["--noise", args.noise, "--edge-samples", args.edge_samples]
    if args.no_history:
        common.append("--no-history")
    if args.gpu:
        command = [HERE/"hardware.py", args.out, "--scene", args.case, "--single", "--pairs", 1]
        if adaptive:
            command.append("--adaptive")
        if args.resident:
            command.append("--resident")
        folder = args.out/"B0"
    else:
        command = [HERE/"takes.py", "--out", args.out, "--cases", args.case, "--modes", args.mode]
        folder = args.out/args.case/(args.mode+"-0")
    before = monotonic()
    epoch = time_ns()
    with subprocess.Popen([sys.executable, *map(str, command + common)], cwd=ROOT) as proc:
        try:
            peaks = sample(proc, args.gpu)
        finally:
            if proc.poll() is None:
                proc.terminate()
    require(abs((time_ns() - epoch)*1e-9 - (monotonic()-before)) < .1, "system clock changed")
    report = (args.out/("evidence.json" if args.gpu else args.case+".json")).read_bytes()
    data = json.loads(report)
    take = data["groups"]["B"][0] if args.gpu else data["takes"][0]
    frames = take["frames"]
    require(len(frames) == args.frames, "wrong frame count")
    stop = epoch
    for i, frame in enumerate(frames):
        path = folder/f"frame-{i:04d}.png"
        require(path.stat().st_mtime_ns >= stop and sha256(path.read_bytes()).hexdigest() == frame["sha256"],
                "unreliable timestamp or file mismatch")
        stop = path.stat().st_mtime_ns
    elapsed = (stop-epoch)*1e-9
    seconds = [r["total_ms"] / 1000 for r in frames]
    require(elapsed + .1 >= sum(seconds), "clock does not span the reported frames")
    q = quantiles(seconds)
    timing = None
    if (args.width, args.height, args.frames) == (1920, 1080, 48):
        timing = q["median"] <= 8 and q["p95"] <= 10 and elapsed < 480
    receipt = dict(case=args.case, mode=args.mode, device="gpu" if args.gpu else "cpu",
                   width=args.width, height=args.height, frames=args.frames, first=args.first,
                   launch_to_last_png=elapsed, wall_s=take["wall_s"], sampled_peaks=peaks,
                   seconds=q, cold_s=seconds[0], at_most_10=sum(t <= 10 for t in seconds),
                   all_under_10=q["maximum"] < 10, timing=timing, quality_qualified=None,
                   last_png_sha256=frames[-1]["sha256"], report_sha256=sha256(report).hexdigest())
    with (args.out/"elapsed.json").open("x") as file:
        json.dump(receipt, file, indent=2, allow_nan=False)
        file.write("\n")
    print(json.dumps(receipt, allow_nan=False))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--case", choices=CASES, default="field")
    p.add_argument("--mode", choices=("adaptive", "fixed"), default="adaptive")
    p.add_argument("--gpu", action="store_true", help="physical adapter only")
    p.add_argument("--resident", action="store_true")
    p.add_argument("--no-history", action="store_true")
    p.add_argument("--width", type=int, default=160)
    p.add_argument("--height", type=int, default=90)
    p.add_argument("--spp", type=int, default=192)
    p.add_argument("--noise", type=float)
    p.add_argument("--edge-samples", type=int)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--frames", type=int, default=48)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    require(args.gpu or not args.resident, "resident requires --gpu")
    require(args.mode == "adaptive" or (args.noise is None and args.edge_samples is None), "fixed has no noise budget")
    if args.noise is None:
        args.noise = .06
    if args.edge_samples is None:
        args.edge_samples = 64
    args.out = args.out.resolve()
    run(args)
