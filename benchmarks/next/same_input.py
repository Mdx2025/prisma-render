"""One RGB front view, three CPU routes. Never pass the truth recipe to a fit."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter

from bottles import ROOT, Session, Scene, adjust, require, lighting
from bottle import fit_bottle
from vision import Reference, fit, review
from product import compose


def routes(session, ref):
    scene, _, result = fit(session, ref, 150, "lathe")
    scene["materials"]["finish"].update(rough=.29, coat=.32)
    yield "single", scene, result
    # Fixed baseline assumptions, not optimised against this input's hidden views.
    d = 150*ref.aspect()
    s = Scene(eye=[0, 75, 1350], target=[0, 75, 0], fov=7.63)
    s.material("glass", "opticalGlass")
    s.material("cap", "rubber")
    s.material("amber", color=[.99, .44, .12], ior=1.34, rough=0, metal=0)
    s.bottle("bottle", "glass", "cap", 150, d, min(3, d*.04), liquid="amber", fill=.75)
    session.update(s.data)
    yield "generator", s.data, review(session, ref)
    yield "observed", *fit_bottle(session, ref, 150)


def compare(args, session):
    ref = Reference(args.source, 10, studio_contour=True, keep_rgb=True)
    report = dict(input_sha256=sha256(args.source.read_bytes()).hexdigest(),
                  width=args.width, spp=args.spp, workers=args.workers, cases={})
    shots = {}
    start = perf_counter()
    for name, scene, result in routes(session, ref):
        cost = (perf_counter()-start)*1000
        require(result["reference_sha256"] == report["input_sha256"], "changed input")
        shots[name] = scene
        report["cases"][name] = dict(
            fit_and_review_ms=cost, iou_front=result["silhouette_iou"],
            parts=[k for k, p in scene["parts"].items() if "shape" in p])
        start = perf_counter()
    # Compose once, then fix the same centre, field of view and studio lights.
    compose(session, shots["observed"], 3)
    camera = session.model.data["camera"]
    rig = lighting(camera, 150, [.18, .18, .18])
    rig.pop("hdri", None)
    rig.update(gain=.32, detail=True, floor_radius=1800)
    (args.out/"photo.json").write_text(json.dumps(rig, indent=2)+"\n")
    for name, scene in shots.items():
        shot = adjust(dict(scene, camera=camera), {"turn": 45})
        session.update(shot)
        info = review(session)
        require(not info["border_pixels"] and info["visible_pixels"], "clipped or missing product")
        session.action(dict(save=str(args.out/(name+".json"))))
        path = args.out/(name+".png")
        job = session.frame(dict(out=str(path), width=args.width, spp=args.spp,
                                 workers=args.workers, photo=rig))
        report["cases"][name].update(render_ms=job["render_ms"],
                                      sha256=sha256(path.read_bytes()).hexdigest())
        if name == "single":
            continue
        # A generator already supplies separate parts; fitting is about where
        # the boundaries are. The cylinder itself is not the new feature.
        p = shot["parts"]["bottle_cap"]
        changed = adjust(shot, {"cap_scale": .8})
        q = changed["parts"]["bottle_cap"]
        delta = q["pos"][1] - q["height"]/2 - (p["pos"][1] - p["height"]/2)
        require(abs(delta) <= .1, "cap lost its seat")
        report["cases"][name].update(seat_delta_mm=delta, uncorrected_mm=.1*p["height"])
    (args.out/"comparison.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    print(report)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--width", type=int, default=384)
    p.add_argument("--spp", type=int, default=32)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    args.out.mkdir(parents=True)
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        compare(args, Session(proc))
