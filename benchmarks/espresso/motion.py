"""Direct a 10-second product study through the same public live session."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
from subprocess import PIPE, Popen

ROOT = Path(__file__).resolve().parents[2]
SCENE = ROOT / "benchmarks/espresso/espresso.json"
FPS = 24


def shot(seconds, source):
    def mix(a, b, t):
        return a + (b - a) * t

    def camera(angle, distance, y, target, fov):
        a = math.radians(angle)
        edits["camera.eye"] = [
            target[0] + math.sin(a) * distance,
            y,
            target[2] + math.cos(a) * distance,
        ]
        edits["camera.target"] = target
        edits["camera.fov"] = fov

    edits = {}
    if seconds < 2.5:
        u = seconds / 2.5
        camera(24 + 14 * u, 910 - 68 * u, 379 - 33 * u, [0, 140, 10], 27.9)
        time = seconds * 0.5
    elif seconds < 4.5:
        u = (seconds - 2.5) / 2
        camera(33 - 11 * u, 265 - 25 * u, 242 + 12 * u, [-6, 212, 24], 18)
        time = 1.25 + u
    elif seconds < 6.5:
        u = (seconds - 4.5) / 2
        camera(-16 + 19 * u, 305 - 18 * u, 162 - 29 * u, [-8, 66, 70], 23)
        time = 2.25 + 0.75 * u
    else:
        u = (seconds - 6.5) / 3.5
        amount = math.sin(math.pi * u) ** 2
        camera(
            40 - 16 * u,
            854 + 56 * u + 300 * amount,
            345 + 34 * u + 61 * amount,
            [0, 140, 10],
            27.9,
        )
        time = 3 + u
        for key, delta in {
            "frame": [0, -49, 0],
            "tower": [0, 38, -75],
            "cup": [0, 0, 85],
            "gauge": [-86, 91, 15],
            "group": [-28, 35, 40],
            "steam": [75, 10, -10],
        }.items():
            base = source["parts"][key]["pos"]
            edits["parts." + key + ".pos"] = [
                mix(x, x + d, amount) for x, d in zip(base, delta)
            ]
    # Pull the stream out of the nozzle, then let the tail fall into the cup
    # before the parts separate. Park the short remnant inside the nozzle.
    falling = max(0, min(1, (seconds - 1.26) / 0.16))
    length = 0.2 + 25.8 * falling * falling
    center = 92 - length / 2
    if 6.17 <= seconds < 6.36:
        length = 26 - 25.8 * ((seconds - 6.17) / 0.19) ** 2
        center = 66 + length / 2
    elif seconds >= 6.36:
        length, center = 0.2, 92
    edits["parts.extract.height"] = length
    edits["parts.extract.pos.1"] = center
    edits["parts.extract.radius"] = 0.88 + 0.058 * math.sin(15 * seconds)
    edits["parts.swirl.radius"] = 4.8 + 1.3 * math.sin(11 * seconds)
    return {"set": edits, "time": time}


def atmosphere(t):
    # Only the macro shot: light scattered in front of the first visible
    # surface. The volume is in the same world space as the cup.
    if not 4.5 <= t < 6.5:
        return {}
    return {
        "vapor": {"base": [-6, 70, 70], "height": 50, "density": 1.15, "seconds": t}
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--spp", type=int, default=8)
    parser.add_argument("--proof", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    source = json.loads(SCENE.read_text())
    with Popen(
        [ROOT / "prisma", "live", SCENE], stdin=PIPE, stdout=PIPE, text=True
    ) as worker:

        def call(request=None):
            if request:
                worker.stdin.write(json.dumps(request) + "\n")
                worker.stdin.flush()
            result = json.loads(worker.stdout.readline())
            if not result["ok"]:
                raise RuntimeError(result)
            return result

        call()
        with (args.output / "frames.jsonl").open("x") as log:
            for i in range(0, FPS * 10, 12 if args.proof else 1):
                scene = call(shot(i / FPS, source))
                path = args.output / f"frame-{i:03}.png"
                result = call(
                    {
                        "render": dict(
                            out=str(path),
                            width=args.width,
                            spp=args.spp,
                            depth=2,
                            **atmosphere(i / FPS),
                        )
                    }
                )
                digest = sha256(path.read_bytes()).hexdigest()
                log.write(
                    json.dumps(dict(frame=i, bvh=scene["bvh"], sha256=digest, **result))
                    + "\n"
                )
                log.flush()
                if i % 24 == 0:
                    print(i, digest, flush=True)
        worker.stdin.close()
        assert worker.wait(timeout=10) == 0


if __name__ == "__main__":
    main()
