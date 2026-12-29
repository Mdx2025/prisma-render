"""Front-only component trial. Fit and score in separate directories/processes.

COIL-100 files are inputs, never distributed with Prisma. A score is not a
material vote. Read the selection and camera assumptions in the protocol.
"""

from argparse import ArgumentParser
from collections import deque
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
from cli import Session
from components import fit_parts
from box_boundary import top_seam
from create import orbit
from model import read, require
from sessions import Documents
from vision import Reference, coverage, fit, iou, normalize

DEVELOPMENT = {"container": [26, 71], "carton": [46, 67], "mug": [10, 45]}
RESERVED = {"container": [5, 24, 61, 92], "carton": [1, 31, 54, 79], "mug": [16, 43, 59, 81]}
FOLLOWUP = {"container": [50, 70, 72, 95], "carton": [39, 84, 96, 98], "mug": [11, 89, 97]}
PITCH = 18
MASK = 12


def photo(folder, index, angle):
    return Reference(folder / f"obj{index}__{angle}.png", MASK, keep_rgb=not angle, isolate=True)


def dump(dest, row):
    with dest.open("x") as stream:
        json.dump(row, stream, indent=2, allow_nan=False)
        stream.write("\n")


def gap(mask, side=160):
    """Largest enclosed opening, excluding components touching a border."""
    seen = bytearray(mask)
    largest = 0
    for first in range(len(mask)):
        if seen[first]:
            continue
        seen[first] = 1
        todo, outside, size = deque([first]), False, 0
        while todo:
            pos = todo.popleft()
            y, x = divmod(pos, side)
            size += 1
            if min(x, y) == 0 or max(x, y) == side-1:
                outside = True
            for b in (pos-side, pos+side, pos-1, pos+1):
                if 0 <= b < len(mask) and not seen[b]:
                    todo.append(b)
                    seen[b] = 1
        if not outside:
            largest = max(largest, size)
    return largest


def pose(session, data, angle):
    view = orbit(data["camera"], degrees=angle, keys=2)[-1]
    camera = {k: view[k] for k in ("eye", "target", "fov")}
    session.update(dict(data, camera=camera))
    mask, stats = coverage(session, width=320)
    require(not stats["border_pixels"] and stats["visible_pixels"], "unscorable projection")
    return normalize(mask, 320, 320)


def camera(session, scene):
    # Same camera policy for every method. Bounds, never a reserved view,
    # establish a conservative film size; pose is fixed for the whole orbit.
    lo = session.stats["bounds_mm"][:3]
    hi = session.stats["bounds_mm"][3:]
    center = [(a+b)/2 for a, b in zip(lo, hi)]
    distance = 7 * math.dist(lo, hi)
    pitch = math.radians(PITCH)
    delta = [0, distance*math.sin(pitch), distance*math.cos(pitch)]
    return dict(scene, camera=dict(target=center, eye=[a+b for a, b in zip(center, delta)], fov=10))


def build(session, front, folder, cases):
    folder.mkdir(parents=True, exist_ok=False)
    for family, ids in cases.items():
        for index in ids:
            image = photo(front, index, 0)
            record = dict(id=index, family=family, front=image.digest)
            for route in ("existing", "parts"):
                try:
                    mode = family
                    if route == "parts":
                        ratio = None
                        if cases == FOLLOWUP and family == "carton":
                            ratio, _ = top_seam(image, list(image.rows())[::-1], math.sin(math.radians(PITCH)))
                        data, report = fit_parts(session, image, 150, family, elevation=PITCH, depth=ratio)
                    else:
                        mode = {"container": "lathe", "carton": "hull", "mug": "auto"}[family]
                        data, _, report = fit(session, image, 150, mode)
                    data = camera(session, data)
                    path = folder / f"{index}-{route}.json"
                    dump(path, data)
                    record[route] = dict(sha256=sha256(path.read_bytes()).hexdigest(),
                                         selected=report.get("selected", {}).get("mode", mode))
                except ValueError as error:
                    record[route] = {"error": str(error)}
            dump(folder / f"{index}.json", record)
            print(record, flush=True)


def editing(session, family, scene):
    docs = Documents()
    ref = docs.request(session, dict(op="open", scene=scene))
    parts = scene["parts"]
    body = next((k for k, p in parts.items() if "shape" in p), None)
    key = next(k for k, p in parts.items() if "parent" not in p)
    results = {}

    def check(label, action, verify):
        nonlocal ref
        if action is None:
            results[label] = False
            return
        try:
            edited = docs.request(session, dict(op="edit", **ref, **action))
        except ValueError:
            results[label] = False
            return
        after = docs.request(session, dict(op="snapshot", **edited))["scene"]
        results[label] = bool(verify(after))
        ref = docs.request(session, dict(op="undo", **edited))
        back = docs.request(session, dict(op="snapshot", **ref))["scene"]
        require(json.dumps(back) == json.dumps(scene), "undo failed")

    def paint(k):
        return dict(finish=dict(part=k, name="newFinish", change=dict(rough=.68))) if k in parts else None

    def isolated(doc, k):
        return (doc["parts"] == {**parts, k: dict(parts[k], material="newFinish")}
                and doc["materials"]["newFinish"]["rough"] == .68
                and all(doc["materials"][p] == m for p, m in scene["materials"].items()))

    if family == "carton":
        p = parts[body]
        change = None
        if "size" in p:
            depth = p["size"][2]*1.15
            change = {"set": {f"parts.{body}.size.2": depth}}
        check("depth", change, lambda d: d["parts"][body]["size"] == [*p["size"][:2], depth])
        check("finish", paint(body), lambda d: isolated(d, body))
        width = session.stats["bounds_mm"][3]-session.stats["bounds_mm"][0]
        check("duplicate", dict(copy=dict(source=key, target="twin", offset=[width+10, 0, 0])),
              lambda d: len(d["parts"]) == 2*len(parts)
              and d["parts"]["twin"]["pos"][0]-parts[key].get("pos", [0]*3)[0] > width)
    else:
        if family == "container":
            k = "jar_cap"
            old = parts.get(k)
            def short(d):
                p = d["parts"][k]
                return (math.isclose(p["height"], old["height"]*.8)
                        and abs(p["pos"][1]-old["pos"][1]+old["height"]*.1) <= .1
                        and d["parts"] == {**parts, k: p})
            check("lid", dict(adjust=dict(bottle="jar", cap_scale=.8)) if old else None, short)
        else:
            k = "grip"
            node = parts[key]
            check("turn", {"set": {"parts."+key: dict(node, rot=[0, 90, 0])}},
                  lambda d: d["parts"][key]["rot"][1] == 90 and all(
                      part.get("parent") == key for name, part in d["parts"].items() if key != name))
        check("finish", paint(k), lambda d: isolated(d, k))
        check("camera", dict(adjust=dict(turn=45)), lambda d: d["parts"] == parts
              and d["camera"]["eye"] != scene["camera"]["eye"])
    return results


def score(session, inputs, folder, cases):
    rows = []
    for family, ids in cases.items():
        for index in ids:
            rec = read(folder / f"{index}.json")
            refs = {a: photo(inputs, index, a) for a in (0, 45, 90)}
            require(rec["front"] == refs[0].digest and rec["family"] == family, "front changed")
            for route in ("existing", "parts"):
                row = dict(id=index, family=family, route=route, shape=False, edited=False, joint=False)
                rows.append(row)
                if "error" in rec[route]:
                    row["error"] = rec[route]["error"]
                    continue
                path = folder / f"{index}-{route}.json"
                require(sha256(path.read_bytes()).hexdigest() == rec[route]["sha256"], "recipe changed")
                data = read(path)
                row["recipe_sha256"] = rec[route]["sha256"]
                masks = {a: pose(session, data, a) for a in refs}
                scores = {a: iou(masks[a], refs[a].normalized) for a in refs}
                complete = True
                if family == "mug":
                    # A seam or a pinhole is not a hand opening.
                    row["handle_pixels"] = gap(masks[0])
                    row["reference_handle_pixels"] = gap(refs[0].normalized)
                    complete = row["handle_pixels"] >= max(80, .35*row["reference_handle_pixels"])
                edits = editing(session, family, data)
                row["views_pass"] = scores[45] >= .85 and (family == "container" or scores[90] >= .85)
                shape = complete and row["views_pass"]
                if family == "container" and "jar_cap" not in data["parts"]:
                    shape = False
                row.update(iou=scores, edits=edits, shape=shape, edited=all(edits.values()),
                           joint=shape and all(edits.values()))
    totals = {route: {k: sum(row[k] for row in rows if row["route"] == route)
                      for k in ("shape", "edited", "joint")} for route in ("existing", "parts")}
    return dict(count=len(rows)//2, totals=totals, pitch=PITCH, mask_threshold=MASK,
                material_votes=None, results=rows)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("step", choices=("fit", "score"))
    p.add_argument("photos", type=Path)
    p.add_argument("recipes", type=Path)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--dev", action="store_true")
    group.add_argument("--followup", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    cases = DEVELOPMENT if args.dev else FOLLOWUP if args.followup else RESERVED
    with subprocess.Popen([ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        s = Session(worker)
        if args.step == "fit":
            build(s, args.photos, args.recipes, cases)
        else:
            require(args.out, "supply --out for results")
            report = score(s, args.photos, args.recipes, cases)
            dump(args.out, report)
            print(report["totals"])


if __name__ == "__main__":
    main()
