"""Compare bottle recipes with fixed cameras. The fitter only receives the front PNG."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
import export
from bottle import adjust
from cli import Session
from create import Scene, lighting
from model import read, require
from gltf_import import load_gltf
from sessions import Documents
from vision import coverage, iou


def reference(case):
    s = Scene(eye=[0, 75, 2050], target=[0, 75, 0], fov=5)
    s.material("glass", "opticalGlass")
    s.material("top", color=[.013, .022, .029], metal=.55, rough=.28)
    s.material("tint", color=[1, .42, .04] if case == "flask" else [.02, .6, .95],
               ior=1.34, rough=0, metal=0)
    if case == "flask":
        s.bottle("source", "glass", "top", diameter=72, thickness=2.7, liquid="tint", fill=.77)
    else:
        s.group("source")
        s.part("source_cap", "cylinder", "top", parent="source", height=34, radius=21,
               pos=[0, 133, 0], bevel=.7)
        s.part("source_shell", "lathe", "glass", parent="source", sides=96,
               profile=[[25, 0], [27, 2], [27, 106], [19, 111], [19, 116],
                        [16.5, 116], [16.5, 109], [24.5, 104], [24.5, 5]])
        s.part("source_fill", "lathe", "tint", parent="source", sides=96,
               profile=[[24.3, 5.2], [24.3, 54]])
    return s.data


def projected(session, data, parent, camera):
    # Isolate each part in a common camera. First-hit IDs on the complete
    # object would incorrectly mark all liquid behind glass as invisible.
    for suffix in ("shell", "cap", "fill"):
        parts = {k: data["parts"][k] for k in (parent, parent + "_" + suffix)}
        session.update(dict(data, parts=parts, camera=camera))
        mask, info = coverage(session, width=384)
        require(info["visible_pixels"] and not info["border_pixels"], "invalid part framing")
        yield mask


def check_kit(session, dest):
    data = read(dest / "scene.json")
    report = read(dest / "report.json")
    independent = load_gltf(dest / "model.glb")
    require(len(independent.geometries) == 3 and len(independent.instances) == 3,
            "a part did not survive binary glTF")
    lo, hi = independent.world_bounds()
    require(independent.instanced_triangles() == report["shot"]["triangles"]
            and max(abs(1000*a - b) for a, b in zip(lo + hi, report["shot"]["bounds_mm"])) < .01,
            "exported mesh differs from the fitted geometry")
    recovered, _ = export.recipe(dest / "model.glb")
    require(recovered == data, "GLB source did not round-trip")
    turned = adjust(recovered, {"turn": 45})
    require(turned == read(dest / "before-45.json"), "different 45 degree view")
    session.update(turned)
    path = dest.with_suffix(".restored.png")
    session.frame(dict(out=str(path), photo=read(dest / "photo.json"),
                       width=report["still"]["width"], height=report["still"]["height"],
                       spp=report["still"]["spp"]))
    require(path.read_bytes() == (dest / "before-45.png").read_bytes(),
            "different CPU image after GLB recovery")
    changed = read(dest / "after-45.json")
    cap = "bottle_cap"
    a, b = (doc["parts"][cap] for doc in (turned, changed))
    def seat(p):
        return p["pos"][1] - p["height"] / 2
    drift = abs(seat(a) - seat(b))
    require(drift <= .1 and abs(a["height"] * .8 - b["height"]) < 1e-6, "cap moved off seat")
    require(turned == dict(changed, parts={**changed["parts"], cap: a}), "sibling changed")
    docs = Documents()
    ref = docs.request(session, dict(op="open", scene=turned))
    ref = docs.request(session, dict(op="edit", **ref, adjust=dict(cap_scale=.8)))
    require(docs.request(session, dict(op="snapshot", **ref))["scene"] == changed, "different cap")
    ref = docs.request(session, dict(op="undo", **ref))
    restored = docs.request(session, dict(op="snapshot", **ref))["scene"]
    require(json.dumps(restored) == json.dumps(turned), "undo did not restore the recipe")
    level = report["fit"]["level_mm"]
    raised = adjust(data, {"level_mm": level + 5})
    session.update(raised)
    require(raised["parts"]["bottle_fill"]["profile"][-1][1] == level + 5,
            "liquid level did not change")
    require(data == dict(raised, parts={**raised["parts"], "bottle_fill": data["parts"]["bottle_fill"]}),
            "level change affected another part")
    # Piecewise linear clearance is smallest at a vertex of either profile.
    wall = raised["parts"]["bottle_shell"]["profile"][::-1]
    neck = next(k for k in range(len(wall) - 1) if wall[k + 1][1] <= wall[k][1])
    wall = wall[:neck + 1]
    def gap(liquid):
        require(wall[0][1] < liquid[0][1] < liquid[-1][1] < wall[-1][1], "bad fill limits")
        def r(points, y):
            for (x, a), (z, b) in zip(points, points[1:]):
                if y <= b:
                    return (x*(b-y) + z*(y-a)) / (b-a)
            raise ValueError("profile too short")
        return min(r(wall, y) - r(liquid, y) for _, y in liquid + wall
                   if liquid[0][1] <= y <= liquid[-1][1])
    clearance = min(gap(obj["parts"]["bottle_fill"]["profile"]) for obj in (data, raised))
    require(clearance > 0 and abs(seat(b) - wall[-1][1]) < .001, "broken seal or liquid escape")
    session.action(dict(save=str(dest.with_suffix(".raised.json"))))
    return data, dict(observed=report["fit"]["observed"], seat_error_mm=drift,
                      glb_identical=True, undo_identical=True, clearance_mm=clearance, level_delta_mm=5)


def trial(session, case, source, folder, width, spp):
    truth = None
    if source is None:
        truth = reference(case)
        source = folder / (case + ".png")
        session.update(truth)
        rig = lighting(truth["camera"], 150, [.63, .63, .63])
        rig.update(blue_noise=True, bounces=10, detail=True, denoise=True)
        session.frame(dict(photo=rig, width=512, spp=48, out=str(source)))
    dest = folder / case
    proc = subprocess.run([sys.executable, ROOT / "studio/cli.py", "product", source, "--bottle", "--height", "150",
                           "--width", str(width), "--spp", str(spp), "--out", dest],
                          stdout=subprocess.PIPE, text=True)
    if proc.returncode:
        return dict(error=proc.stdout.strip())
    data, result = check_kit(session, dest)
    if truth:
        scores = {}
        for turn in (0, 45):
            camera = adjust(truth, {"turn": turn})["camera"]
            fixed = list(projected(session, truth, "source", camera))
            actual = list(projected(session, data, "bottle", camera))
            scores[str(turn)] = dict(zip(("shell", "cap", "fill"),
                                         (iou(a, b) for a, b in zip(fixed, actual))))
        result["iou"] = scores
        result["shape_pass"] = min(scores["0"].values()) >= .90 and min(scores["45"].values()) >= .85
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--photos", nargs="*", type=Path, default=[])
    parser.add_argument("--labels", type=Path, help="reserved development boundaries as fractions of image height")
    parser.add_argument("--require-synthetic", action="store_true")
    parser.add_argument("--width", type=int, default=256)
    parser.add_argument("--spp", type=int, default=16)
    args = parser.parse_args()
    cases = [("flask", None), ("vial", None)] + [(p.stem, p) for p in args.photos]
    require(len({name for name, _ in cases}) == len(cases), "each input needs a distinct case name")
    annotation = read(args.labels) if args.labels else {}
    labels = annotation["bottles"] if args.labels else {}
    hashes = annotation.get("source_sha256", {})
    if "source_sha256" in annotation:
        require(hashes.keys() == labels.keys(), "missing source hashes in annotation")
    require(labels.keys() <= {p.name for p in args.photos}, "missing a labelled photograph")
    sources = {path.name: sha256(path.read_bytes()).hexdigest() for path in args.photos}
    require(all(sources[k] == v for k, v in hashes.items()), "different photograph under a labelled name")
    args.out.mkdir(parents=True)
    results = {}
    with subprocess.Popen([ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as w:
        session = Session(w)
        for case, source in cases:
            results[case] = trial(session, case, source, args.out, args.width, args.spp)
            if source is not None:
                digest = sha256(source.read_bytes()).hexdigest()
                require(digest == sources[source.name], "photograph changed during fitting")
                results[case]["input_sha256"] = digest
            print(case, results[case], flush=True)
    if args.labels:
        for name, marks in labels.items():
            result = results[Path(name).stem]
            if "error" in result:
                result["boundaries_pass"] = False
                continue
            obs = result["observed"]
            keys = ("top", "cap_end", "liquid_line", "bottom")
            require(len(marks) == 4, "expected top, cap end, liquid line and bottom")
            errors = [abs(obs[k] / obs["image_height"] - a) for k, a in zip(keys, marks)]
            result.update(boundary_errors=errors, boundaries_pass=all(
                a <= limit for a, limit in zip(errors, (.03, .03, .05, .03))))
            print(name, result["boundaries_pass"], [round(e, 4) for e in errors])
    if args.require_synthetic:
        require(all(results[case].get("shape_pass") for case in ("flask", "vial")), "synthetic fit failed")
    (args.out / "results.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
