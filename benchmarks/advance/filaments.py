"""Measure the energy of isolated 16 µm filaments; audit 120 seed poses."""

import argparse
from collections import Counter
import json
from math import dist, isfinite
from pathlib import Path
import subprocess
import sys

from studies import ROOT, micro, Session
from model import sample, track

sys.path.insert(0, str(ROOT / "tests"))
from check_scenes import exr


def audit(parts):
    # Same 5-second time mapping as motion.py --seconds 5 --cases micro.
    parents = {f"seed{i}": parts[f"seed{i}"] for i in range(132)}
    hairs = {k: v for k, v in parts.items() if "Hair" in k}
    assert Counter(v["parent"] for v in hairs.values()) == dict.fromkeys(parents, 114)
    assert all(v["radius"] == 0.008 and v["shape"] == "sweep" for v in hairs.values())
    paths = {k: track(v["motion"]) for k, v in parents.items() if v.get("motion")}
    assert paths
    min_gap = float("inf")
    for frame in range(120):
        pos = [
            sample(paths[k], frame / 60)[0] if k in paths else v["pos"] for k, v in parents.items()
        ]
        min_gap = min(min_gap, min(dist(p, q) for i, p in enumerate(pos) for q in pos[i + 1 :]))
    assert min_gap > 0
    return dict(
        seeds=len(parents),
        flying=len(paths),
        frames=120,
        hairs=len(hairs),
        diameter_um=16,
        min_center_distance_mm=min_gap,
    )


def measure(worker, scene, photo, args):
    s = Session(worker)
    # Isolate the filaments over black, taking the upper-back softboxes
    # outside the frame. This measures radiance, not display tone mapping.
    scene["parts"] = {k: v for k, v in scene["parts"].items() if "Hair" in k or "shape" not in v}
    lights = photo["lights"][:2]
    light = dict(
        f_stop=photo["f_stop"],
        focus_mm=photo["focus_mm"],
        lights=lights,
        bounces=photo["bounces"],
        gain=0,
        floor_radius=0,
        blue_noise=True,
        energy=True,
        denoise=False,
    )
    s.update(scene, 0.62)
    stats = []
    for spp in (args.spp, args.reference):
        seed = 229 if spp == args.reference else 0
        path = args.out / f"hair-{spp}.exr"
        info = s.frame(
            dict(
                width=args.width,
                spp=spp,
                workers=args.workers,
                device="cpu",
                photo=dict(light, seed=seed),
                out=str(path),
            )
        )
        pixel = exr(path)
        energy = 0.0
        for y in range(args.width):
            for x in range(args.width):
                r, g, b = pixel(x, y)
                energy += 0.2126 * r + 0.7152 * g + 0.0722 * b
        assert isfinite(energy) and energy > 0 and pixel(0, 0) == (0.0, 0.0, 0.0)
        stats.append(dict(spp=spp, seed=seed, energy=energy, ms=info["render_ms"]))
    deviation = abs(stats[0]["energy"] / stats[1]["energy"] - 1)
    return dict(width=args.width, threads=args.workers, isolated=stats, relative_error=deviation)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--spp", type=int, default=48)
    p.add_argument("--reference", type=int, default=256)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if not 1 <= args.spp < args.reference <= 256:
        p.error("require 1 <= spp < reference <= 256")
    args.out.mkdir(parents=True, exist_ok=False)
    model, rig, _ = micro()
    model, rig = json.loads(json.dumps([model, rig]))
    report = audit(model["parts"])
    print(json.dumps(report), flush=True)
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        report.update(measure(worker, model, rig, args))
    (args.out / "filaments.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
    if report["relative_error"] >= 0.03:
        raise SystemExit("Filament energy error exceeds target")
