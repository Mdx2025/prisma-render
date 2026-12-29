"""Compare complete moving Photoreal takes on CPU and WebGPU, frame by frame."""

import argparse
from hashlib import sha256
import json
from math import sqrt
from pathlib import Path
import subprocess
import sys

from quality import ROOT, compare, decode
from studies import STUDIES


def capture(args, case, temporal, target):
    model, light, _ = STUDIES[case]()
    light["detail"] = True
    target.mkdir()
    for name, data in (("scene", model), ("photo", light)):
        (target / (name + ".json")).write_text(json.dumps(data))
    hashes, stats = {}, {}
    for tag in ["cpu", "gpu"]:
        command = [
            sys.executable, ROOT / "studio/cli.py", "animate", target / "scene.json",
            "--photo", target / "photo.json", "--device", tag, "--out", target / tag,
            "--width", str(args.width), "--spp", str(args.spp), "--slices", str(args.slices),
            "--start", "0", "--end", "1", "--fps", str(args.frames), "--shutter", ".5",
        ]
        if args.allow_software and tag == "gpu":
            command.append("--allow-software")
        if temporal:
            command.append("--temporal")
        result = subprocess.run(command, text=True, stdout=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError(result.stdout[-512:])
        frames = [json.loads(line) for line in result.stdout.splitlines()]
        totals = frames.pop()
        if (totals["event"] != "animation" or totals["frames"] != args.frames
                or totals["device"] != tag or totals["rendered"] != args.frames
                or [f["frame"] for f in frames] != list(range(args.frames))
                or any(f["device"] != tag for f in frames)):
            raise ValueError("incomplete take or unexpected device")
        if tag == "gpu":
            adapters = {(f["adapter"], f["backend"], f["fallback"]) for f in frames}
            if len(adapters) != 1:
                raise ValueError("adapter changed during take")
            adapter, backend, software = adapters.pop()
            if software and (not args.allow_software or totals["render_ms"] is not None
                             or any(f["render_ms"] is not None for f in frames)):
                raise ValueError("invalid software result")
        stats[tag] = {k: totals[k] for k in ("moving_pixels", "reprojected_pixels") if k in totals}
        hashes[tag] = [sha256((target / tag / f"frame-{i:04d}.png").read_bytes()).hexdigest()
                       for i in range(args.frames)]
        if len(set(hashes[tag])) < 2:
            raise ValueError("not a moving take")

    # The error in the *change* between two frames detects transient
    # disagreements. It is not a flicker score against ground truth.
    previous = None
    for i in range(args.frames):
        a, b = (target / tag / f"frame-{i:04d}.png" for tag in ("cpu", "gpu"))
        metrics = compare(a, b, args.width)
        error = [x - y for x, y in zip(decode(a, args.width), decode(b, args.width))]
        delta = None
        if previous is not None:
            delta = sqrt(sum((x - y) ** 2 for x, y in zip(previous, error)) / len(error))
        previous = error
        yield dict(
            case=case, frame=i, fps=args.frames, temporal=temporal, width=args.width,
            spp=args.spp, slices=args.slices, adapter=adapter, backend=backend, software=software,
            sha256={tag: images[i] for tag, images in hashes.items()}, delta_rmse=delta,
            within_profile_image_limits=metrics["rmse"] <= 1 and metrics["within_two"] >= .995,
            **({"history_totals": stats} if temporal and i == 0 else {}), **metrics,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--width", type=int, default=96)
    parser.add_argument("--spp", type=int, default=12)
    parser.add_argument("--slices", type=int, default=3)
    parser.add_argument("--frames", type=int, default=6, help="poses over the first second")
    parser.add_argument("--temporal", action="store_true")
    parser.add_argument("--allow-software", action="store_true")
    parser.add_argument("--require-agreement", action="store_true")
    cases = ["clock", "field", "pressure", "micro"]
    parser.add_argument("--cases", choices=cases, nargs="+", default=cases)
    args = parser.parse_args()
    if not 2 <= args.frames <= 1000 or len(args.cases) != len(set(args.cases)):
        parser.error("specify 2 to 1000 frames and unique cases")
    args.out.mkdir(exist_ok=False, parents=True)
    failed = []
    with (args.out / "shutter.jsonl").open("x") as log:
        for case in args.cases:
            for row in capture(args, case, args.temporal, args.out / case):
                print(json.dumps(row), file=log, flush=True)
                print(case, row["frame"], row["within_profile_image_limits"], row["rmse"],
                      row["within_two"], row["delta_rmse"], flush=True)
                if not row["within_profile_image_limits"]:
                    failed.append(f"{case}:{row['frame']}")
    if failed and args.require_agreement:
        raise SystemExit("Outside image tolerance: " + ", ".join(failed))


if __name__ == "__main__":
    main()
