"""Alternate two worker builds on the exact same Studio jobs (stdlib only)."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
from cli import Session
from model import read


def shot(session, options):
    started = perf_counter()
    result = session.frame(options)
    elapsed = perf_counter() - started
    assert result["device"] == "cpu" and result["backend"] == "photoreal"
    checksum = sha256(Path(result["path"]).read_bytes()).hexdigest()
    return dict(render_ms=result["render_ms"], wall_s=elapsed, sha256=checksum)


def run(args, folder, scene, config):
    workers = {"base": args.base, "candidate": args.candidate}
    sessions, processes = {}, []
    try:
        for tag, worker in workers.items():
            p = subprocess.Popen([worker], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            processes.append(p)
            s = sessions[tag] = Session(p, scene.parent)
            info = s.update(read(scene))
            print(json.dumps(dict(tag=tag, case=scene.stem, event="update", **info)), flush=True)
        opts = dict(
            photo=read(config), device="cpu", workers=args.workers, width=args.width, spp=args.spp
        )
        rows = {tag: [] for tag in workers}
        hashes = set()
        for trial in range(-args.warmup, args.runs):
            for tag in reversed(workers) if trial % 2 else workers:
                out = folder / f"{scene.stem}-{tag}-{trial}.{args.format}"
                data = shot(sessions[tag], dict(opts, out=str(out)))
                hashes.add(data["sha256"])
                print(
                    json.dumps(dict(tag=tag, case=scene.stem, trial=trial, event="frame", **data)),
                    flush=True,
                )
                if trial >= 0:
                    rows[tag].append(data["render_ms"])
        times = {k: median(v) for k, v in rows.items()}
        print(
            json.dumps(
                dict(
                    case=scene.stem,
                    event="median",
                    identical=len(hashes) == 1,
                    speedup=times["base"] / times["candidate"],
                    **times,
                )
            ),
            flush=True,
        )
        if len(hashes) != 1:
            raise ValueError(f"{scene.stem}: pixel mismatch")
    finally:
        for p in processes:
            p.stdin.close()
            p.stdout.close()
            p.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/studio")
    parser.add_argument(
        "--job", nargs=2, type=Path, action="append", required=True, metavar=("SCENE", "PHOTO")
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--width", type=int, default=256)
    parser.add_argument("--spp", type=int, default=48)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--format", choices=("png", "ppm", "exr"), default="png")
    args = parser.parse_args()
    if args.warmup < 0 or args.runs < 1:
        parser.error("expected nonnegative warmup and positive runs")
    args.out.mkdir(parents=True, exist_ok=False)
    print(
        json.dumps(
            dict(event="host", host=platform.platform(), parameters=vars(args)), default=str
        ),
        flush=True,
    )
    for scene, photo in args.job:
        run(args, args.out, scene, photo)
