"""Three-view reconstruction and a withheld 45-degree check. No external assets."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from math import cos, pi, sin
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
from cli import Session, edit
from create import Scene, orbit
from export import png
from vision import coverage, normalize, iou


def object_model(style):
    # An offset neck and two different half-widths test the sign of the
    # right camera and distinguish a fitted form from a surface of revolution.
    s = Scene(eye=[0, 75, 2400], target=[0, 75, 0], fov=4.55)
    s.material("jade", color=[.06, .28, .23], rough=.3, metal=0)
    if style == "carton":
        s.part("body", "box", "jade", pos=[0, 66, 0], size=[82, 132, 48], corner=6, bevel=4)
        s.part("top", "box", "jade", pos=[18, 141, 0], size=[32, 18, 34], corner=3, bevel=2)
        return s.data
    profile = []
    for i in range(81):
        t = i/80
        bulb = (.5 + .5*cos(2*pi*(t-.35))) ** 1.45
        neck = .5 - .5*cos(pi*min(1, max(0, (t-.55)/.35)))
        if style == "flask":
            taper = .5 - .5*cos(pi*min(1, max(0, (t-.62)/.20)))
            profile.append([150*t, -12*taper, 5*sin(2*pi*t),
                            37 + 4*sin(pi*t) - 23*taper, 23 - 9*taper])
        else:
            profile.append([150*t, 8*(neck-.5), 9*neck-4.5,
                            20 + 29*bulb + 3*sin(pi*t), 15 + 21*bulb])
    s.part("form", "loft", "jade", profile=profile, sides=96)
    return s.data


def inspect(session, model, folder, training):
    folder.mkdir()
    camera = orbit(model["camera"], 1, 90, 3)[1]
    camera.pop("time")
    labels = ("front", "right", "top") if training else ("held",)
    session.update(model if training else edit(model, {"camera": camera}))
    for name in labels:
        mask, stats = coverage(session, 512, side=name == "right", top=name == "top")
        assert stats["visible_pixels"] and not stats["border_pixels"]
        rgb = b"".join(bytes((28, 98, 94) if value else (255, 255, 255)) for value in mask)
        (folder / (name + ".png")).write_bytes(png(512, rgb))
    return normalize(mask, 512, 512)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--style", choices=("vase", "flask", "carton"), default="vase")
    p.add_argument("--width", type=int, default=320)
    p.add_argument("--spp", type=int, default=16)
    p.add_argument("--frames", type=int, default=0)
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(exist_ok=False, parents=True)
    inputs, kit = out/"inputs", out/"kit"
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        session = Session(proc)
        source = object_model(args.style)
        inspect(session, source, inputs, True)
        command = [sys.executable, ROOT/"studio/cli.py", "product", inputs/"front.png",
                   "--side", inputs/"right.png", "--top", inputs/"top.png", "--out", kit,
                   "--min-iou", ".88", "--height", "150", "--finish", "lacquer",
                   "--width", str(args.width), "--spp", str(args.spp), "--frames", str(args.frames)]
        run = subprocess.run(command, stdout=subprocess.PIPE, text=True)
        if run.returncode:
            raise ValueError(run.stdout)
        report = json.loads((kit/"report.json").read_text())
        for name, digest in report["sha256"].items():
            assert sha256((kit/name).read_bytes()).hexdigest() == digest
        model = json.loads((kit/"scene.json").read_text())
        # Use the same unseen pinhole camera after fitting, not the display orbit.
        a = inspect(session, source, out/"truth", False)
        b = inspect(session, edit(model, {"camera": source["camera"]}), out/"prediction", False)
        summary = dict(style=args.style, held_out_iou=iou(a,b), fit=report["fit"]["selected"],
                       frames=args.frames, camera=report["framing"])
        print(json.dumps(summary))
        assert summary["held_out_iou"] > .85
        (out/"scores.json").write_text(json.dumps(summary, indent=2)+"\n")


if __name__ == "__main__":
    main()
