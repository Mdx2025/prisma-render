"""Measure single-image product fitting against a known, square Studio render."""

from argparse import ArgumentParser
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
from cli import Session
from export import png
from model import read
from vision import Reference, coverage, iou, normalize


def mask_image(path, w, mask):
    line = (b"\xff\xff\xff", b"\x1b\x60\x69")
    path.write_bytes(png(w, b"".join(line[b] for b in mask)))


def oblique(worker, scene, folder):
    s = Session(worker, scene.parent)
    model = read(scene)
    box = s.update(model)["bounds_mm"]
    center = [(x + y) * .5 for x, y in zip(box, box[3:])]
    distance = 12 * max(y - x for x, y in zip(box, box[3:]))
    x, y, z = center
    side = distance / math.sqrt(2)
    s.update(dict(model, camera=dict(eye=[x + side, y, z + side], target=center, fov=7.5)))
    mask, info = coverage(s, 384)
    if not info["visible_pixels"] or info["border_pixels"]:
        raise ValueError("adjust the validation camera: empty or clipped object")
    mask_image(folder, 384, mask)
    return normalize(mask, 384, 384)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--height", type=float, default=150)
    parser.add_argument("--threshold", type=int, default=32)
    parser.add_argument("--revolve", action="store_true")
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--spp", type=int, default=16)
    args = parser.parse_args()
    out = args.out
    out.mkdir(exist_ok=False, parents=True)
    kit = out / "kit"
    # Fit with only the image. The validation mesh is not an input.
    command = [sys.executable, ROOT / "studio/cli.py", "product", args.image,
               "--out", kit, "--studio-contour", "--threshold", str(args.threshold),
               "--height", str(args.height), "--width", str(args.width), "--spp", str(args.spp)]
    if args.revolve:
        command.append("--revolve")
    result = json.loads(subprocess.check_output(command))
    ref = Reference(args.image, args.threshold, studio_contour=True)
    if ref.w != ref.h:
        raise ValueError("use a square Studio image")
    plain = Reference(args.image, args.threshold)
    with subprocess.Popen([ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        session = Session(worker, args.original.parent)
        scene = session.update(read(args.original))
        if scene.get("notes"):
            raise ValueError("incomplete validation model")
        truth, info = coverage(session, ref.w)
        if info["border_pixels"] or not info["visible_pixels"]:
            raise ValueError("use a fully framed model")
        mask_image(out / "reference.png", ref.w, truth)
        mask_image(out / "corner.png", ref.w, plain.mask)
        mask_image(out / "contour.png", ref.w, ref.mask)
        target = oblique(worker, args.original, out / "target.png")
        model = oblique(worker, kit / "scene.json", out / "predicted.png")
    report = dict(
        image_sha256=ref.digest,
        threshold=args.threshold,
        width=ref.w,
        reference=ref.method,
        corner_iou=iou(plain.mask, truth),
        contour_iou=iou(ref.mask, truth),
        fit=result["fit"]["mode"],
        fit_iou=result["worst_iou"],
        oblique_iou=iou(target, model),
    )
    print(json.dumps(report), flush=True)
    (out / "scores.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
