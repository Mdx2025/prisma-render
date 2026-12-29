"""Compare two CPU runs. Linear float RGB before exposure, not display PNGs."""

import argparse
import json
import math
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from check_scenes import exr, png


def load(archive, name, idx, renderer, width, folder):
    member = f"{name}-{renderer}-{idx}.exr"
    path = folder / "shot.exr"
    path.write_bytes(archive.read(member))
    pixel = exr(path)
    frame = [c for y in range(width) for x in range(width) for c in pixel(x, y)]
    assert all(math.isfinite(x) for x in frame) and max(frame) - min(frame) > 0.025
    return frame


def rmse(test, ref):
    assert len(test) == len(ref)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(test, ref)) / len(ref))


def timings(stats):
    assert len(stats["ms"]) >= 3 and min(stats["ms"]) > 0
    assert median(stats["ms"]) == stats["median_ms"]
    return [round(v, 3) for v in stats["ms"]]


def display(path, frame, width):
    # Both linear, scene-referred EXRs get exactly the same display transfer.
    # All statistics are computed *before* this transform.
    def srgb(x):
        v = min(1.0, max(0.0, x))
        return round(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055))

    path.write_bytes(png(width, bytes(map(srgb, frame))))


def evaluate(a, b, folder, previews=None):
    p, c = json.loads(a.read("prisma.json")), json.loads(b.read("cycles.json"))
    if p.get("reference_seed") != 229:
        raise ValueError("make a new Studio reference with the independent seed")
    assert p["cases"] == c["cases"] and p["options"] == c["options"]
    width, last = p["options"]["width"], p["options"]["repeat"]
    results = []
    for name, case in p["cases"].items():
        if not name.isascii() or not name.isalnum():
            raise ValueError("invalid control name")
        assert len(p["stats"][name]["ms"]) == len(c["stats"][name]["ms"]) == last
        assert case["triangles"] == c["stats"][name]["triangles"]
        raw, ref = [load(a, name, i, "prisma", width, folder) for i in (last, last + 1)]
        cy, high = [load(b, name, i, "cycles", width, folder) for i in (last, last + 1)]
        if previews:
            for tag, image in (
                ("prisma", raw),
                ("cycles", cy),
                ("prisma-ref", ref),
                ("cycles-ref", high),
            ):
                display(previews / f"{name}-{tag}.png", image, width)
        # Coverage is a diagnostic, not a segmentation truth. Near-flat surfaces
        # can be as bright as the world. Check the full matched references too.
        left = {i for i in range(width * width) if abs(ref[3 * i] - 0.15625) > 0.015}
        right = {i for i in range(width * width) if abs(high[3 * i] - 0.15625) > 0.015}
        assert left and right, name
        results.append(
            dict(
                case=name,
                **case,
                prisma_ms=timings(p["stats"][name]),
                cycles_ms=timings(c["stats"][name]),
                prisma_self_rmse=round(rmse(raw, ref), 6),
                cycles_self_rmse=round(rmse(cy, high), 6),
                cross_reference_rmse=round(rmse(ref, high), 6),
                mask_iou=round(len(left & right) / len(left | right), 5),
            )
        )
    return dict(blender=c["blender"], options=p["options"], reference_seed=229, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio")
    parser.add_argument("cycles")
    parser.add_argument("--previews", type=Path, help="write matched sRGB views of both EXR pairs")
    args = parser.parse_args()
    if args.previews:
        args.previews.mkdir(parents=True, exist_ok=False)
    with ZipFile(args.studio) as a, ZipFile(args.cycles) as b, TemporaryDirectory() as temp:
        print(json.dumps(evaluate(a, b, Path(temp), args.previews), indent=2))
