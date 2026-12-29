"""Record one real-adapter calibration and its auto-selected replay."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter

from quality import compare, decode
from studies import ROOT, STUDIES


def invoke(*args):
    start = perf_counter()
    proc = subprocess.run([sys.executable, ROOT / "studio/cli.py", *map(str, args)],
                          stdout=subprocess.PIPE, text=True)
    elapsed = (perf_counter() - start) * 1000
    if proc.returncode:
        raise SystemExit(proc.stdout or "no answer from Studio")
    frames = [json.loads(line) for line in proc.stdout.splitlines()]
    if not all(r["ok"] for r in frames):
        raise SystemExit(frames[-1])
    return frames[-1], elapsed


def record(args):
    probe, _ = invoke("devices")
    if not probe["gpu_available"] or probe["software"]:
        raise SystemExit(probe["reason"] or "a hardware adapter is required")
    folder = args.out
    folder.mkdir(parents=True, exist_ok=False)
    scene, lights, pose = STUDIES[args.case]()
    lights["detail"] = True
    recipes = [folder / "scene.json", folder / "photo.json"]
    for path, doc in zip(recipes, (scene, lights)):
        path.write_text(json.dumps(doc, allow_nan=False))
    inputs = [recipes[0], "--photo", recipes[1], "--width", args.width, "--spp", args.spp]
    if args.take:
        inputs += ["--start", 0, "--end", 1, "--fps", 6, "--shutter", 0.5, "--slices", 3]
        if args.temporal:
            inputs += ["--temporal"]
    else:
        inputs += ["--time", pose]
    route = folder / "profile.json"
    cfg, setup = invoke("calibrate-take" if args.take else "calibrate", *inputs,
                        "--runs", args.runs, "--out", route)
    profile = json.loads(route.read_bytes())
    if cfg.get("notes") or profile["software"] or profile["adapter"] != probe["adapter"]:
        raise SystemExit("not a matching, complete hardware calibration")
    picked = profile["recommendation"]
    alternate = "gpu" if picked == "cpu" else "cpu"
    captures = {}
    for tag in (picked, alternate):
        selected = ["--device", "auto", "--auto-profile", route] if tag == picked else ["--device", tag]
        dest = folder / (tag if args.take else tag + ".png")
        meta, elapsed = invoke("animate" if args.take else "render", *inputs, *selected, "--out", dest)
        if (meta["device"] != tag or meta.get("software") or meta.get("fallback")
                or meta.get("notes") or meta.get("frames", 1) != (6 if args.take else 1)):
            raise SystemExit("device or asset changed during replay")
        pictures = sorted(dest.glob("frame-*.png")) if args.take else [dest]
        if len(pictures) != (6 if args.take else 1):
            raise SystemExit("incomplete replay")
        for i in profile.get("pilot_frames", [0]):
            hashes = profile["sha256"][tag]
            expected = hashes[str(i)] if args.take else hashes
            if sha256(decode(pictures[i], args.width)).hexdigest() != expected:
                raise SystemExit(f"{tag} changed between calibration and replay at {i}")
        captures[tag] = dict(
            requested=meta["requested_device"], render_ms=meta["render_ms"],
            process_ms=round(elapsed, 3), sha256=[sha256(p.read_bytes()).hexdigest() for p in pictures],
            paths=pictures,
        )
    pairs = zip(captures["cpu"].pop("paths"), captures["gpu"].pop("paths"))
    errors = [compare(cpu, gpu, args.width) for cpu, gpu in pairs]
    # Omit timestamp and machine-dependent fingerprint. The observation is not a portable route.
    for key in ("created", "key"):
        profile.pop(key)
    return dict(
        case=args.case, pose=None if args.take else pose, temporal=args.temporal,
        host=platform.platform(), logical_cpus=os.cpu_count(), triangles=cfg["triangles"],
        video_memory=probe["video_memory"],
        worker_sha256=sha256((ROOT / "build/studio").read_bytes()).hexdigest(),
        inputs=[sha256(p.read_bytes()).hexdigest() for p in recipes],
        profile=profile, calibration_ms=round(setup, 3), replay=captures,
        median_ratio=median(profile["cpu_ms"]) / median(profile["gpu_ms"]),
        differences=errors,
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--case", choices=STUDIES, default="field")
    parser.add_argument("--width", type=int, default=256)
    parser.add_argument("--spp", type=int, default=24)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--take", action="store_true", help="six poses with three shutter slices")
    parser.add_argument("--temporal", action="store_true")
    args = parser.parse_args()
    if args.temporal and not args.take:
        parser.error("--temporal needs --take")
    if args.take and args.spp % 3:
        parser.error("the six-frame take needs spp divisible by three")
    if not 1 <= args.width <= 8192 or not 1 <= args.spp <= 256 or not 3 <= args.runs <= 21:
        parser.error("expected 1..8192 pixels, 1..256 samples and 3..21 repetitions")
    result = record(args)
    (args.out / "measurement.json").write_text(json.dumps(result, allow_nan=False, indent=2) + "\n")
    print(args.case, result["profile"]["recommendation"], "CPU/GPU", round(result["median_ratio"], 3))


if __name__ == "__main__":
    main()
