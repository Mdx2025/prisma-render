"""Compose independent Studio frame partitions. No daemon or network required."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from animation import frame_count, resume_records
from cli import save
from model import require

CLI = Path(__file__).with_name("cli.py")


def collect(folders, frames):
    """Collect receipt-verified CPU shards copied from separate machines."""
    outputs, fingerprint = {}, None
    for folder in folders:
        manifest = folder / "take.json"
        require(
            not folder.is_symlink() and manifest.is_file() and not manifest.is_symlink(),
            "expected a resumable CPU shard",
        )
        key = json.loads(manifest.read_text())["key"]
        require(
            isinstance(key, str) and len(key) == 64 and fingerprint in (None, key),
            "shards were made from different inputs",
        )
        fingerprint = key
        for index in resume_records(folder, key, frames):
            require(index not in outputs, "duplicate frame across shards")
            file = folder / f"frame-{index:04d}.png"
            outputs[index] = (
                file,
                json.loads(file.with_suffix(".json").read_text())["sha256"],
                "cpu",
            )
    return outputs


def publish(output, frames, jobs, stats):
    require(len(jobs) == frames and all(i in jobs for i in range(frames)), "missing farm frames")
    # No public result directory until every shard and checksum has passed.
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        target = Path(temp) / "take"
        target.mkdir()
        records = []
        for i in range(frames):
            file, expected, device = jobs[i]
            require(file.is_file() and not file.is_symlink(), "invalid frame path")
            body = file.read_bytes()
            checksum = sha256(body).hexdigest()
            require(
                checksum == expected and body.startswith(b"\x89PNG\r\n\x1a\n"), "invalid farm frame"
            )
            save(str(target / f"frame-{i:04d}.png"), body)
            records.append(dict(index=i, sha256=checksum, device=device))
        save(str(target / "farm.json"), json.dumps(dict(stats, frames=records), indent=2).encode())
        require(not os.path.lexists(output), "choose a new output directory")
        target.rename(output)


def run_lane(options):
    index, device, args, folder = options
    command = [
        sys.executable,
        CLI,
        "animate",
        args.scene,
        "--photo",
        args.photo,
        "--width",
        str(args.width),
        "--spp",
        str(args.spp),
        "--slices",
        str(args.slices),
        "--shutter",
        str(args.shutter),
        "--start",
        str(args.start),
        "--end",
        str(args.end),
        "--fps",
        str(args.fps),
        "--device",
        device,
        "--shards",
        str(len(args.devices)),
        "--shard",
        str(index),
        "--out",
        str(folder),
    ]
    if args.height is not None:
        command.extend(["--height", str(args.height)])
    if device == "cpu":
        command.extend(["--workers", str(args.workers)])
    if args.camera:
        command.extend(["--camera", args.camera])
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError("farm partition failed: " + (result.stdout + result.stderr)[-512:])
    events = [json.loads(line) for line in result.stdout.splitlines()]
    final = events.pop()
    require(
        final.get("event") == "animation"
        and final["device"] == device
        and not final["software"]
        and final["frames"] == len(events),
        "incorrect device or frame count",
    )
    frames = {}
    for item in events:
        i = item["frame"]
        require(
            i not in frames and item["device"] == device and i % len(args.devices) == index,
            "incorrect frame partition",
        )
        file = folder / f"frame-{i:04d}.png"
        frames[i] = (file, sha256(file.read_bytes()).hexdigest(), device)
    return frames, {k: final[k] for k in ("device", "frames", "rendered", "reused", "shard")}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="action", required=True)
    merge = actions.add_parser("merge", help="combine disjoint --resume CPU directories")
    merge.add_argument("folders", type=Path, nargs="+")
    merge.add_argument("--frames", type=int, required=True)
    run = actions.add_parser("run", help="independent local lanes; GPU means hardware only")
    run.add_argument("scene")
    run.add_argument("--photo", required=True)
    run.add_argument("--camera")
    run.add_argument("--devices", choices=["cpu", "gpu"], nargs="+", required=True)
    run.add_argument("--workers", type=int, default=2, help="render threads per CPU lane")
    run.add_argument("--slices", type=int, default=1)
    run.add_argument("--shutter", type=float, default=0.5)
    run.add_argument("--start", type=float, default=0)
    run.add_argument("--fps", type=float, default=24)
    run.add_argument("--end", type=float, required=True)
    run.add_argument("--width", type=int, required=True)
    run.add_argument("--height", type=int)
    run.add_argument("--spp", type=int, required=True)
    for section in (merge, run):
        section.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    start = perf_counter()
    require(not os.path.lexists(a.out), "choose a fresh output")
    if a.action == "merge":
        require(a.frames > 0, "expected at least one frame")
        records = collect(a.folders, a.frames)
        stats = dict(action=a.action, partitions=len(a.folders))
        publish(a.out, a.frames, records, stats)
    else:
        count = frame_count(a.start, a.end, a.fps)
        n = len(a.devices)
        require(
            1 <= n <= min(32, count) and a.devices.count("gpu") <= 1,
            "use one lane per partition, at most one WebGPU adapter",
        )
        # Keep competing jobs on distinct workers. Never combine pixel sums
        # from different integrators. A failing device invalidates the take.
        with TemporaryDirectory() as temp, ThreadPoolExecutor(max_workers=n) as pool:
            outputs, lanes = {}, []
            for frames, info in pool.map(
                run_lane, [(i, mode, a, Path(temp) / str(i)) for i, mode in enumerate(a.devices)]
            ):
                outputs.update(frames)
                lanes.append(info)
            stats = dict(
                action=a.action,
                lanes=lanes,
                width=a.width,
                height=a.width if a.height is None else a.height,
                spp=a.spp,
                fps=a.fps,
                shutter=a.shutter,
                slices=a.slices,
            )
            publish(a.out, count, outputs, stats)
    print(
        json.dumps(dict(ok=True, out=str(a.out), wall_ms=1000 * (perf_counter() - start), **stats))
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps(dict(ok=False, error=str(exc))))
        sys.exit(1)
