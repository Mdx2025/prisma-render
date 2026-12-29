"""Separate-process scale controls: identical lighting, camera, quality and workers."""

import argparse
import json
import math
from pathlib import Path
import platform
import resource
from statistics import median
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "studio")]
from cli import Session
from studio.create import Scene, lighting
from studio.landscape import landscape


def build(name, n, width):
    if name == "plates":
        scene = Scene(eye=[125, 139, 211], target=[0, 50, 0], fov=36)
        scene.material("gold", "polishedBrass")
        scene.material("obsidian", color=[0.02, 0.03, 0.04], metal=0.75, rough=0.25)
        for i in range(n):
            a = math.tau * i / n
            scene.part(
                f"plate{i}",
                "box",
                "obsidian" if i % 4 else "gold",
                size=[119 / n, 84, 18],
                corner=0,
                pos=[41 * math.sin(a), 50 + 8 * math.sin(a * 5), 41 * math.cos(a)],
                rot=[0, math.degrees(a), 0],
            )
        levels = {}
    else:
        scene = Scene(eye=[140, 340, 455], target=[0, 116, -260], fov=41)
        scene.material("trunk", color=[0.14, 0.065, 0.025], metal=0, rough=0.52)
        scene.material("leaf", color=[0.021, 0.084, 0.06], metal=0, rough=0.68)
        sites = [[(i % 50 - 24.5) * 65, 0, 224 - 65 * (i // 50)] for i in range(n)]
        levels = landscape(
            scene, "lot", sites, list(scene.materials), width=width if name == "lod" else None
        )
    scene.data["instancing"] = "always"
    return scene.data, levels


def one(args):
    start = perf_counter()
    scene, levels = build(args.case, args.one, args.width)
    build_ms = (perf_counter() - start) * 1000
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as w:
        session = Session(w)
        start = perf_counter()
        stats = session.update(scene)
        update_ms = (perf_counter() - start) * 1000
        config = lighting(scene["camera"], 900 if levels else 175)
        config.update(bounces=6)
        shots = []
        for i in range(args.runs + 1):
            path = args.out / f"{args.case}-{args.one}-{i}.png"
            s = session.frame(
                dict(
                    out=str(path),
                    device="cpu",
                    width=args.width,
                    workers=args.workers,
                    spp=args.spp,
                    photo=config,
                )
            )
            if i:
                shots.append(s["render_ms"])
        w.stdin.close()
    unit = 1 if sys.platform == "darwin" else 1024
    return dict(
        case=args.case,
        count=args.one,
        width=args.width,
        spp=args.spp,
        levels=levels,
        workers=args.workers,
        generation_ms=build_ms,
        update_ms=update_ms,
        parts=stats["parts"],
        shapes=stats["shapes"],
        triangles=stats["triangles"],
        median_ms=median(shots),
        render_ms=shots,
        worker_peak_bytes=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * unit,
        python_peak_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--counts", nargs="+", type=int, default=[64, 640, 6400])
    p.add_argument("--width", type=int, default=160)
    p.add_argument("--spp", type=int, default=8)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--one", type=int, help=argparse.SUPPRESS)
    p.add_argument("--case", choices=["plates", "native", "lod"])
    a = p.parse_args()
    if min(a.counts) < 1 or a.runs < 1 or (a.one is not None and (a.one < 1 or not a.case)):
        p.error("use positive counts and runs, and a case for each measurement")
    if a.one:
        print(json.dumps(one(a)))
        return
    a.out.mkdir(parents=True, exist_ok=False)
    print(json.dumps(dict(host=platform.platform(), cpu=platform.processor())), flush=True)
    for n in a.counts:
        for case in [a.case] if a.case else ["plates", "native", "lod"]:
            subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--out",
                    str(a.out),
                    "--case",
                    case,
                    "--one",
                    str(n),
                    "--width",
                    str(a.width),
                    "--spp",
                    str(a.spp),
                    "--workers",
                    str(a.workers),
                    "--runs",
                    str(a.runs),
                ],
                check=True,
            )


if __name__ == "__main__":
    main()
