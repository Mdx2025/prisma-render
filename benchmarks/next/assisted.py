"""Assisted boxes. These images are not further blind single-view evidence."""

from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess

from holdout import ROOT, RESERVED, FOLLOWUP, PITCH, Session, camera, dump, editing, fit_parts, iou, photo, pose
from create import Scene
from export import png
from model import require
from vision import Reference, coverage


def third_view(session):
    # Independent rendered controls at near-orthographic scale. Compare in
    # an unused fourth pose; do not reuse any of them in the COIL totals.
    checks = []
    for sizes in ([72, 150, 32], [111, 150, 103], [204, 150, 44]):
        s = Scene(eye=[0, 75, 12000], target=[0, 75, 0], fov=1.4)
        s.material("ink", color=[.5, .1, .3], metal=0, rough=.5)
        s.part("parcel", "box", "ink", size=sizes, pos=[0, 75, 0])
        session.update(s.data)
        def capture(**kw):
            mask, meta = coverage(session, width=320, **kw)
            require(not meta["border_pixels"], "cropped reference")
            rgb = bytes(255*m for m in mask for _ in range(3))
            return Reference(png(320, rgb), 12, isolate=True, keep_rgb=True)
        front, side, top = capture(), capture(side=True), capture(top=True)
        reference = camera(session, s.data)
        candidate, info = fit_parts(session, front, 150, "carton", side=side, top=top)
        candidate = camera(session, candidate)
        score = iou(pose(session, reference, 45), pose(session, candidate, 45))
        ratio = info["observed"]["depth_to_width"]
        require(score >= .9 and abs(ratio-sizes[2]/sizes[0]) < .035,
                "incorrect three-view projection")
        checks.append(dict(size=sizes, estimated_depth_ratio=ratio, iou_45=score))
    return checks


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("photos", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--followup", action="store_true")
    args = p.parse_args()
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        s = Session(worker)
        result = dict(assisted=True, scored_view=45, inputs=[0, 90], boxes=[], synthetic=third_view(s))
        for i in (FOLLOWUP if args.followup else RESERVED)["carton"]:
            front = photo(args.photos, i, 0)
            side = photo(args.photos, i, 90)
            item = dict(id=i, reference_sha256=[front.digest, side.digest])
            try:
                scene, info = fit_parts(s, front, 150, "carton", elevation=PITCH, side=side)
                scene = camera(s, scene)
                estimate = pose(s, scene, 45)
                item.update(observed=info["observed"], edits=editing(s, "carton", scene),
                            iou_45=iou(estimate, photo(args.photos, i, 45).normalized))
            except ValueError as err:
                item["error"] = str(err)
            result["boxes"].append(item)
        dump(args.out, result)
        print(json.dumps(result))


if __name__ == "__main__":
    main()
