"""Independent volume and topology controls for optional booleans."""

from check_studio import ROOT, run, decode, topology
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import json


def check(path, holes, expected=None):
    doc, accessor = decode(path)
    primitive = doc["meshes"][0]["primitives"][0]
    points = accessor(primitive["attributes"]["POSITION"])
    indices = [i for i, in accessor(primitive["indices"])]
    faces = list(zip(*[iter(indices)] * 3))
    topology(points, faces, holes)
    if expected is not None:
        volume = 0
        for i, j, k in faces:
            a, b, c = points[i], points[j], points[k]
            volume += (
                sum(
                    a[l] * (b[l - 2] * c[l - 1] - c[l - 2] * b[l - 1]) for l in range(3)
                )
                / 6
            )
        assert math.isclose(volume * 1e9, expected, rel_tol=1.0e-5), volume


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    example = ROOT / "benchmarks/espresso/bracket.json"
    run("export", example, "--out", folder / "bore.glb")
    check(folder / "bore.glb", 1)
    doc = json.loads(example.read_text())
    obj = doc["parts"]["mount"]
    obj["left"] = dict(shape="box", size=[20, 10, 10])
    obj["right"] = dict(shape="box", size=[20, 10, 10], pos=[10, 0, 0])
    scene = folder / "scene.json"
    for op, vol in (("union", 3000), ("difference", 1000), ("intersection", 1000)):
        obj["op"] = op
        scene.write_text(json.dumps(doc))
        path = folder / (op + ".glb")
        run("export", scene, "--out", path)
        check(path, 0, vol)
    obj["right"]["pos"] = [65, 0, 0]
    scene.write_text(json.dumps(doc))
    run("validate", scene, ok=False)
    print(
        "PASS boolean union, difference, intersection, empty result and nested through-bore"
    )
