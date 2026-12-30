"""Alternate serial and overlapped preparation, launching a fresh process every time.

Keep each original report and PNG set locally. A compact summary carries the
per-frame times, common hashes and sampled memory peaks, not a quality verdict.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from statistics import median
import subprocess
import sys

from takes import quantiles, require

HERE = Path(__file__).resolve().parent


def read_take(path, scene, overlap, noise=.16, edge_samples=32):
    raw = (path / "evidence.json").read_bytes()
    run = json.loads(raw)
    wall = json.loads((path / "elapsed.json").read_bytes())
    require(wall["report_sha256"] == sha256(raw).hexdigest(), "unrelated timing record")
    settings = ("case", "first", "frames", "width", "height", "samples", "fps", "slices", "shutter",
                "noise", "edge_samples", "temporal", "pairs", "replay")
    require([run[k] for k in settings] == [scene, 0, 48, 1920, 1080, 192, 24, 2, .42, noise, edge_samples, False, 1, False],
            "wrong recording settings")
    take, = run["groups"]["B"]
    frames = take["frames"]
    require(not run["groups"]["A"] and len(frames) == len({f["sha256"] for f in frames}) == 48,
            "missing or duplicate images")
    key = ("worker", "shader", "measured_shader", "host", "controller", "resident")
    hardware = frames[0]["adapter"], frames[0]["backend"]
    for i, f in enumerate(frames):
        require(f["ok"] and f["device"] == "gpu" and not f["fallback"] and not f["reused"] and f["resident"]
                and f["frame"] == i and math.isclose(f["time"], i/24) and f["batch_size"] == 16
                and hardware == (f["adapter"], f["backend"]) and f["overlapped_slices"] == int(overlap)
                and 0 < f["render_ms"] <= f["total_ms"], "wrong frame, device or scheduling")
    same = dict({k: run[k] for k in key}, adapter=hardware[0], backend=hardware[1],
                hashes=[f["sha256"] for f in frames], samples=[f["samples_taken"] for f in frames])
    times = [f["total_ms"] for f in frames]
    total = wall["launch_to_last_png"]
    q = quantiles([ms / 1000 for ms in times])
    require([wall[k] for k in ("width", "height", "frames", "first", "cold_s")] ==
            [1920, 1080, 48, 0, times[0]/1000], "wrong film or cold start")
    require(wall["device"] == "gpu" and wall["mode"] == "adaptive" and wall["quality_qualified"] is None
            and wall["seconds"] == q and total + .1 >= sum(times)/1000 and take["wall_s"] == wall["wall_s"]
            and wall["last_png_sha256"] == frames[-1]["sha256"] and wall["case"] == scene
            and wall["timing"] is (q["median"] <= 8 and q["p95"] <= 10 and total < 480)
            and wall["all_under_10"] is (q["maximum"] < 10)
            and wall["at_most_10"] == sum(ms <= 10000 for ms in times), "wrong clock")
    return same, dict(wall, overlap=overlap, total_ms=times)


def pairs(folder, scene, capture, noise=.16, edge_samples=32):
    require(0 < noise <= 1 and 1 <= edge_samples <= 192, "invalid sampling budget")
    common = None
    rows = []
    for i, order in enumerate(((False, True), (True, False), (False, True))):
        pair = {}
        for overlap in order:
            name = "parallel" if overlap else "serial"
            path = folder / f"{scene}-{i}-{name}"
            if capture:
                subprocess.run([sys.executable, HERE/"measure.py", path, "--case", scene, "--gpu", "--resident",
                                "--no-history", "--noise", str(noise), "--edge-samples", str(edge_samples),
                                "--width", "1920",
                                "--height", "1080", "--spp", "192", "--frames", "48"], check=True,
                               env=dict(os.environ, PRISMA_WEBGPU_OVERLAP=str(int(overlap))))
            identity, row = read_take(path, scene, overlap, noise, edge_samples)
            require(common is None or common == identity, "different build, adapter, budget or pixels")
            common = identity
            pair[name] = row
        rows.append(pair)

    def stats(name):
        samples = [p[name] for p in rows]
        return dict(median_launch_s=median(x["launch_to_last_png"] for x in samples),
                    timing_passes=sum(x["timing"] for x in samples),
                    every_frame_under_10=sum(x["all_under_10"] for x in samples),
                    worst_s=max(x["seconds"]["maximum"] for x in samples))
    return dict(scene=scene, noise=noise, edge_samples=edge_samples, identity=common, pairs=rows, serial=stats("serial"),
                parallel=stats("parallel"), quality_qualified=None)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--scene", choices=("field", "perfume", "clock", "micro"), required=True)
    parser.add_argument("--noise", type=float, default=.16)
    parser.add_argument("--edge-samples", type=int, default=32)
    parser.add_argument("--capture", action="store_true", help="run six complete takes on a physical GPU")
    args = parser.parse_args()
    summary = pairs(args.folder.resolve(), args.scene, args.capture, args.noise, args.edge_samples)
    text = json.dumps(summary, allow_nan=False, indent=2)
    if args.capture:
        with (args.folder / (args.scene + "-pairs.json")).open("x") as f:
            f.write(text + "\n")
        print(summary["serial"], summary["parallel"])
    else:
        print(text)
