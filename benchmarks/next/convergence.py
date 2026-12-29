"""Measure the reference's own noise before interpreting a failed absolute screen.

Combine independent 256-sample renders in scene-linear light, not RGB8.
Both streams use the native shutter, camera, clamp, display curve and PNG
writer. Published budgets are prefixes of the same set of independent seeds.
"""

from argparse import ArgumentParser
from array import array
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from takes import CASES, ROOT, Session, compare, configure, paired_quality, render, require
from animation import CameraPath, slice_times
from model import tokens
import device
import export


def develop(session, args, photo, view, extra, totals, count):
    """Present the average as a sum of 256, preserving the worker's display transform."""
    # 256/count is exact at every reported power of four. The fourth
    # channel is used for variance only and the display filter is off.
    pixels = args.width*args.height
    body = array("f", [0])*(pixels*4)
    for k in range(3):
        body[k::4] = array("f", (x*(256/count) for x in totals[k::3]))
    packet = body.tobytes()
    cmd = device.develop(photo, args.width, 256, False, view, extra, packet, args.height)
    rgb = session.request(tokens(cmd), packet)
    require(len(rgb) == pixels*3, "short display reply")
    return export.png(args.width, rgb, args.height)


def stream(session, opts, args, start, budgets, root, original):
    camera = CameraPath(opts["camera"])
    data = session.model.data
    seeds = [start + j*1009 for j in range(budgets[-1])]
    rows = {n: dict(mode="reference" if start == 229 else "repeat", repeat=0,
                    seeds=seeds[:n], spp=n*256, frames=[]) for n in budgets}
    gate = device.gate(args.width, args.height)
    for frame in range(args.frames):
        center = args.first/24 + frame/24
        totals = array("d", [0])*(args.width*args.height*3)
        for number, seed in enumerate(seeds, 1):
            photo = dict(opts["photo"], denoise=False, oidn=False, seed=seed)
            photo.pop("noise", None)
            photo.pop("edge_samples", None)
            extra = session.photo(photo)
            for i, t in enumerate(slice_times(center, .42/24, 2)):
                if args.case != "perfume":
                    session.update(data, t, skip_unchanged=True)
                lens = session.model.camera.copy()
                pose = camera.sample(t)
                lens[:6], lens[9] = pose[:6], pose[6]
                view = [*lens, 0, 0, 0, 1, 0, 0]
                reply = session.request(tokens([*gate, "photo-slice-linear", i, 2, args.width, 256,
                                                args.workers, 2, *view, *extra]))
                if i == 0:
                    require(reply == ["slice"], "missing shutter pose")
            require(isinstance(reply, bytes) and len(reply) == len(totals)*4, "incomplete linear film")
            for i, sample in enumerate(array("f", reply)):
                totals[i] += sample
            if number not in rows:
                continue
            row = rows[number]
            image = develop(session, args, photo, view, extra, totals, number)
            digest = sha256(image).hexdigest()
            if number == 1:
                require(digest == original["frames"][frame]["sha256"],
                        "linear reference failed to reproduce the 256-sample control")
            target = root/str(row["spp"])/(row["mode"]+"-0")
            target.mkdir(parents=True, exist_ok=True)
            (target/f"frame-{frame:04d}.png").write_bytes(image)
            row["frames"].append(dict(sha256=digest))
        print(args.case, start, "pose", args.first+frame, "samples", budgets[-1]*256, flush=True)
    return rows


def study(args):
    budgets = [b for b in (1, 4, 16, 64) if b <= args.passes]
    require(2 <= args.frames <= 48 and 0 <= args.first <= 48-args.frames, "invalid pose range")
    require(1 <= args.workers <= 128 and 1 <= args.height <= args.width <= 8192, "invalid film or worker count")
    require(0 < args.noise <= 1 and 1 <= args.edge_samples <= 192, "invalid sampling budget")
    args.out.mkdir(parents=True)
    root = args.out/args.case
    result = dict(case=args.case, width=args.width, height=args.height, first=args.first,
                  frames=args.frames, shutter=.42, fps=24, slices=2, workers=args.workers,
                  worker_sha256=sha256((ROOT/"build/studio").read_bytes()).hexdigest(), comparisons=[])
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        session = Session(proc)
        opts = configure(session, args.case, args)
        regular = {mode: render(session, args, args.case, opts, mode)
                   for mode in ("reference", "repeat", "fixed", "adaptive")}
        a = stream(session, opts, args, 229, budgets, root, regular["reference"])
        b = stream(session, opts, args, 719, budgets, root, regular["repeat"])

    def hashes(row):
        return [r["sha256"] for r in row["frames"]]
    for mode in ("fixed", "adaptive"):
        r = regular[mode]
        result[mode] = dict(pngs=hashes(r), **{k: r[k] for k in ("spp", "seed", "temporal", "noise", "edge_samples")})
    for count in budgets:
        pair = dict(spp=count*256, first_seeds=a[count]["seeds"], second_seeds=b[count]["seeds"],
                    first_pngs=hashes(a[count]), second_pngs=hashes(b[count]))
        folder = root/str(count*256)
        for name, row in (("repeat", b[count]), ("fixed", regular["fixed"]), ("adaptive", regular["adaptive"])):
            compare(folder if name == "repeat" else root, row, a[count], args, reference_folder=folder)
            pair[name] = row["quality"]
        pair["relative"] = paired_quality(pair["fixed"], pair["adaptive"])
        result["comparisons"].append(pair)
    (args.out/"convergence.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--case", choices=CASES, required=True)
    p.add_argument("--width", type=int, default=160)
    p.add_argument("--height", type=int, default=90)
    p.add_argument("--first", type=int, default=24)
    p.add_argument("--frames", type=int, default=4)
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--noise", type=float, default=.06)
    p.add_argument("--edge-samples", type=int, default=64)
    p.add_argument("--no-history", action="store_true")
    p.add_argument("--passes", type=int, choices=(1, 4, 16, 64), default=16)
    p.set_defaults(device="cpu", resident=False, spp=192, ref_spp=256)
    study(p.parse_args())
