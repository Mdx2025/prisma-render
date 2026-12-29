"""Render a 5 second edit and exploded view from a 150 mm --bottle kit.

The exploded view is an illustration, not a simulated pour or assembly path.
The exported final GLB contains the three parts in their seated positions.
"""
import argparse
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"studio"))
import export
from bottle import adjust
from cli import Session
from model import read, require


def ease(i, start, stop):
    u = min(1., max(0., (i-start)/(stop-start)))
    return u*u*u*(10 + u*(-15 + 6*u))


def pose(original, level, i):
    yaw = 45 * ease(i, 0, 51)
    scale = 1 - .2 * ease(i, 7, 33)
    rise = 5 * ease(i, 34, 54)
    parts = original["parts"]
    data = adjust(original, dict(turn=yaw))
    if scale != 1:
        data = adjust(data, dict(cap_scale=scale))
    def seat(p):
        return p["pos"][1] - p["height"]*.5

    require(abs(seat(parts["bottle_cap"])-seat(data["parts"]["bottle_cap"])) < 1e-6,
            "cap moved off its seat")
    if rise:
        data = adjust(data, dict(level_mm=level+rise))
    require(parts["bottle_shell"] == data["parts"]["bottle_shell"], "unexpected shell edit")

    spread = ease(i, 56, 78) - ease(i, 91, 119)
    if spread:
        # Offset along camera right. Do not confuse these local exploded
        # transforms with edits to the fitted profiles or to the cap seat.
        d = (max(r for r, h in parts["bottle_shell"]["profile"]) * 2.12) * spread
        x, _, z = data["camera"]["eye"]
        norm = hypot(x, z)
        shown = dict(data["parts"])
        for name, sign in (("bottle_shell", -1), ("bottle_fill", 1)):
            shown[name] = dict(shown[name], pos=[sign*d*z/norm, 0, -sign*d*x/norm])
        cap = shown["bottle_cap"]
        shown["bottle_cap"] = dict(cap, pos=[0, cap["pos"][1]+12*spread, 0])
        target = data["camera"]["target"]
        eye = [b+(a-b)*(1+.12*spread) for a, b in zip(data["camera"]["eye"], target)]
        data = dict(data, parts=shown, camera=dict(data["camera"], eye=eye))
    return data, dict(frame=i, yaw=yaw, cap_scale=scale, level_mm=level+rise, exploded=spread)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kit", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--height", type=int, default=288)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--spp", type=int, default=32)
    p.add_argument("--keyframes", action="store_true", help="only 6 diagnostic frames")
    args = p.parse_args()
    require(16 <= args.height <= 4096 and 1 <= args.spp <= 256, "invalid sample budget")
    original = read(args.kit/"scene.json")
    source = read(args.kit/"report.json")["fit"]
    require(source["assumed"]["height_mm"] == 150, "use a 150 mm --bottle kit")
    rig = dict(read(args.kit/"photo.json"), hide_panels=True)
    level = source["level_mm"]
    for i in range(120):
        pose(original, level, i)
    args.out.mkdir(parents=True, exist_ok=False)
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        session = Session(worker)
        for i in ([0, 17, 33, 55, 82, 119] if args.keyframes else range(120)):
            scene, info = pose(original, level, i)
            session.update(scene)
            path = args.out / ("frame-%04d.png" % i)
            record = session.frame(dict(photo=rig, width=args.height*3//2, height=args.height,
                                        spp=args.spp, workers=args.workers, out=str(path)))
            info.update(sha256=sha256(path.read_bytes()).hexdigest(), render_ms=record["render_ms"])
            print(json.dumps(info, allow_nan=False), flush=True)
        session.action(dict(save=str(args.out/"edited.json")))
        session.action(dict(export=str(args.out/"edited.glb")))
        back, _ = export.recipe(args.out/"edited.glb")
        require(back == scene and read(args.kit/"scene.json") == original, "GLB or source mismatch")


if __name__ == "__main__":
    main()
