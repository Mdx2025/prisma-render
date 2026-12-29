"""Real 3D shutter sequences; write Studio's lossless frames and measurements."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from statistics import median
import subprocess
from contextlib import redirect_stdout
from io import StringIO

from studies import ROOT, STUDIES, Session
from quality import decode

# Time is absolute. The last key is the end of the programmed move.
TRACKS = {
    "melt": [
        ([62, 78, 135], [0, 23, 0], 32),
        ([57, 64, 126], [0, 13, 0], 30),
        ([22, 46, 148], [0, 8, 0], 39),
    ],
    "shards": [
        ([0, 92, 335], [0, 95, 0], 32),
        ([110, 105, 465], [0, 90, 0], 37),
        ([165, 140, 660], [0, 71, 0], 41),
    ],
    "field": [
        ([1, 119, 179], [0, 17, 0], 29),
        ([19, 106, 161], [0, 18, 2], 26),
        ([41, 71, 129], [3, 21, 7], 21),
    ],
    "clock": [
        ([64, 218, 116], [3, 26, 0], 35),
        ([42, 165, 107], [6, 26, 0], 27),
        ([-6, 143, 96], [12, 25, 0], 22),
    ],
    "wish": [
        ([6, 172, 208], [4, 146, 0], 33),
        ([15, 163, 198], [19, 146, 12], 31),
        ([26, 166, 222], [34, 153, 31], 35),
    ],
}
# Pan away from the flower and follow the near tuft of seed 50. These
# targets are millimetre-space marks on its baked 3D wind trajectory.
TRACKS["micro"] = [
    ([6, 172, 208], [2, 144, 16], 34),
    ([10, 167, 209], [11, 148, 21], 32),
    ([20, 174, 212], [45, 158, 59], 30),
    ([36, 187, 219], [91, 166, 110], 24),
    ([77, 191, 222], [123, 168, 145], 23),
]


def setup(session, name, args):
    scene, photo, _ = STUDIES[name]()
    scene, photo = json.loads(json.dumps([scene, photo]))
    photo["detail"] = True
    # More depth of field than the stand-alone macro.
    photo.update(f_stop=24)
    if name == "micro":
        # Track focus with the camera, not a fixed plane on the flower.
        # Keep the rim outside the *whole* frustum during the dolly.
        photo.pop("focus_mm")
        photo["f_stop"] = 32
        photo["lights"][1].update(
            pos=[230, 275, 108], target=[72, 161, 81], size=[48, 110],
            radiance=[25, 39, 46],
        )
        photo["lights"][2].update(
            pos=[-64, 116, 158], target=[38, 149, 82], radiance=[3, 1.9, 1.2],
        )
    if name in ("clock", "wish", "micro"):
        for part in scene["parts"].values():
            for key in part.get("motion", []):
                key["time"] *= args.seconds / (1 if name == "clock" else 2)
    controls = [
        dict(time=args.seconds * i / (len(TRACKS[name]) - 1), eye=eye, target=target, fov=fov)
        for i, (eye, target, fov) in enumerate(TRACKS[name])
    ]
    session.update(scene, 0)
    options = dict(
        photo=photo,
        start=0,
        end=args.seconds,
        fps=args.fps,
        shutter=0.42,
        slices=args.slices,
        camera=controls,
        temporal=not args.no_history,
        width=args.width,
        spp=args.spp,
        out=str(args.out / name),
        workers=args.workers,
    )
    return options


def take(session, name, args):
    options = setup(session, name, args)
    (args.out / f"{name}-options.json").write_text(json.dumps(options, indent=2))
    records = StringIO()
    with redirect_stdout(records):
        info = session.animate(options)
    frames = [json.loads(line) for line in records.getvalue().splitlines()]
    assert info["device"] == "cpu" and len(frames) == args.fps * args.seconds
    assert [row["frame"] for row in frames] == list(range(len(frames)))
    with (args.out / f"{name}.pngstream").open("xb") as stream:
        for row in frames:
            path = Path(row["path"])
            rgb = decode(path, args.width)
            assert max(rgb) - min(rgb) > 20
            body = path.read_bytes()
            row["sha256"] = sha256(body).hexdigest()
            stream.write(body)
    assert len({row["sha256"] for row in frames}) == len(frames)
    timings = [row["render_ms"] for row in frames]
    info.update(name=name, render_median_ms=median(timings), render_max_ms=max(timings))
    (args.out / f"{name}.json").write_text(json.dumps(dict(info=info, frames=frames), indent=2))
    print(json.dumps(info), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--cases", choices=list(TRACKS), default=["field", "clock", "wish"], nargs="+"
    )
    parser.add_argument("--width", type=int, default=480)
    parser.add_argument("--spp", type=int, default=32)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--slices", type=int, default=2)
    parser.add_argument("--seconds", type=int, default=2)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--no-history", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        session = Session(worker)
        for case in args.cases:
            take(session, case, args)
