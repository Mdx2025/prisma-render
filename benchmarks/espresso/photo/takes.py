"""Espresso V2. Generate editable Studio recipes, not pre-lit geometry."""

import argparse
import json
import math
import os
import random
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def dial(path):
    # Ink printed on the same ivory face as the raised enamel indices.
    strokes = {
        "0": [[(0, 1), (1, 0), (3, 0), (4, 1), (4, 6), (3, 7), (1, 7), (0, 6), (0, 1)]],
        "1": [[(0, 2), (2, 0), (2, 7)], [(0, 7), (4, 7)]],
        "2": [[(0, 1), (1, 0), (3, 0), (4, 1), (4, 3), (0, 7), (4, 7)]],
        "3": [[(0, 0), (4, 0), (1.9, 3), (3.5, 3), (4, 4), (4, 6), (3, 7), (0, 7)]],
        "B": [
            [
                (0, 0),
                (0, 7),
                (3, 7),
                (4, 6),
                (4, 4.5),
                (3, 3.5),
                (0, 3.5),
                (3, 3.5),
                (4, 2.5),
                (4, 1),
                (3, 0),
                (0, 0),
            ]
        ],
        "A": [[(0, 7), (2, 0), (4, 7)], [(1, 4.5), (3, 4.5)]],
        "R": [
            [(0, 7), (0, 0), (3, 0), (4, 1), (4, 3), (3, 4), (0, 4)],
            [(2, 4), (4, 7)],
        ],
    }
    w = 768
    rgb = bytearray([255]) * (w * w * 3)

    def label(text, x, y, size):
        step = size * w / 46 / 7
        for i, ch in enumerate(text):
            for points in strokes[ch]:
                for a, b in zip(points, points[1:]):
                    steps = math.ceil(math.dist(a, b) * step * 1.5)
                    for j in range(steps + 1):
                        u, v = (p + (q - p) * j / steps for p, q in zip(a, b))
                        X = (
                            w / 2
                            + x * w / 46
                            + (u - 2 + (i - (len(text) - 1) / 2) * 6) * step
                        )
                        Y = w / 2 + y * w / 46 - (v - 3.5) * step
                        radius = step * 0.52
                        for iy in range(int(Y - radius), int(Y + radius) + 2):
                            for ix in range(int(X - radius), int(X + radius) + 2):
                                if (ix - X) ** 2 + (iy - Y) ** 2 <= radius**2:
                                    at = 3 * (iy * w + ix)
                                    rgb[at : at + 3] = bytes((27, 30, 28))

    for digit in range(4):
        a = math.radians(135 - 90 * digit)
        label(str(digit), -11.7 * math.sin(a), 11.7 * math.cos(a), 3.9)
    label("BAR", 0, -7.8, 2.05)
    path.write_bytes(f"P6\n{w} {w}\n255\n".encode() + rgb)


def product():
    s = json.loads((HERE.parent / "espresso.json").read_text())
    p = s["parts"]
    m = s["materials"]
    m["chrome"].update(rough=0.077, color=[0.67, 0.69, 0.71])
    m["steel"].update(rough=0.19)
    m["brush"].update(
        rough=0.33, anisotropy=0.67, metal=0.85, color=[0.285, 0.26, 0.24]
    )
    m["brass"].update(rough=0.22, color=[0.81, 0.51, 0.21])
    m["walnut"].update(color=[0.21, 0.067, 0.021], rough=0.34, coat=0.29)
    m["enamel"].update(coat=0.46, metal=0.08)
    m["porcelain"].update(color=[0.87, 0.83, 0.75], rough=0.21, coat=0.32)
    m["ivory"].update(color=[0.71, 0.67, 0.54])
    m["crema"].update(color=[0.635, 0.273, 0.066])
    m["extract"] = dict(color=[0.18, 0.042, 0.006], rough=0.09, metal=0)
    m["bubble"] = dict(color=[0.26, 0.08, 0.012], rough=0.12, metal=0)
    m["water"] = dict(color=[0.98, 0.99, 1], rough=0, metal=0, ior=1.333)
    p["holder"]["rot"] = [0, -4, -4]
    p["needle"]["size"] = [1.5, 20.8, 0.58]
    p["needle"]["material"] = "ink"
    p["boiler"]["sides"] = 208
    p["head"]["sides"] = 156
    # These circular edges carry the strongest reflection highlights.
    # Keep the hexagonal nuts flat, but resolve the rims in the close-up.
    for name in (
        "foot",
        "socket",
        "footTrim",
        "lowerBead",
        "seal",
        "lip",
        "lidRim",
        "gaugeShell",
        "bezel",
        "crystal",
        "flange",
        "flangeShoulder",
        "headBand",
        "headTop",
        "portGasket",
        "portRim",
        "basket",
    ):
        p[name]["sides"] = 128
    p["basket"]["smooth"] = True
    p["tray"]["sides"] = 32
    m["obsidian"].update(rough=0.51, color=[0.008, 0.006, 0.004])
    p["demitasse"].update(
        sides=144,
        profile=[
            [13.8, 0],
            [16.1, 0],
            [16.8, 0.44],
            [17, 1.7],
            [17, 2.65],
            [17.5, 3.42],
            [19.75, 5.8],
            [22, 8.8],
            [24.25, 13],
            [26, 17.5],
            [27.45, 23],
            [28.65, 30],
            [29.5, 37.8],
            [29.8, 41.85],
            [29.45, 42.65],
            [28.92, 43.08],
            [28.19, 43.19],
            [27.62, 43.01],
            [27.12, 42.52],
            [26.95, 42],
            [26.13, 32],
            [25.1, 24],
            [23.65, 18.2],
            [21.6, 13.5],
            [19.1, 10.45],
            [15.02, 8.3],
            [11, 7.35],
            [0, 7.35],
        ],
    )
    p["cupLine"].update(radius=29.46, tube=0.31, sides=128)
    # Embed both end caps in the porcelain. A longer top anchor crosses
    # the inner wall and appears as a white chip in the crema.
    p["ear"].update(
        path=[[-27.95, 36, 0]]
        + [
            [
                -30 - 13 * math.sin(math.radians(i)),
                22 + 14 * math.cos(math.radians(i)),
                0,
            ]
            for i in range(0, 181, 9)
        ]
        + [[-22.1, 12, 0]],
        sides=32,
        radius=3.15,
    )
    p["cup"]["rot"] = [0, -16, 0]
    # A still during extraction. Match the nozzle and the cup in world space.
    p["liquid"] = {"parent": "cup"}
    p["brew"].update(pos=[0, 31.5, 0], radius=26, height=6)
    p["extract"] = dict(
        parent="group",
        shape="lathe",
        material="extract",
        pos=[0, 67.6, 0],
        profile=[
            [2.05, 0],
            [1.45, 1.4],
            [1.09, 2.15],
            [0.83, 3.5],
            [0.78, 6.3],
            [0.88, 11],
            [0.98, 14],
            [1.25, 18.7],
            [1.28, 21.5],
            [1.65, 23.25],
            [2.25, 24.2],
        ],
        smooth=True,
        sides=40,
    )
    del p["swirl"]
    p["foam"] = dict(
        parent="liquid",
        shape="lathe",
        material="crema",
        pos=[0, 35, 0],
        smooth=True,
        sides=152,
        profile=[
            [25.86, -1.25],
            [26.45, -0.2],
            [26.55, 1.36],
            [26.3, 1.17],
            [25.84, 0.62],
            [25.15, 0.24],
            [24, 0.12],
            [20, 0.07],
            [16, 0.08],
            [13, 0.15],
            [11, 0.11],
            [9, 0.06],
            [7, 0.14],
            [6, 0.18],
            [5, 0.13],
            [4, 0.09],
            [3.3, 0.21],
            [2.7, 0.31],
            [2.2, 0.26],
            [1.6, -0.02],
            [1.15, -0.38],
            [0, -0.68],
        ],
    )
    rng = random.Random(771)
    for i in range(226):
        a = rng.random() * math.tau
        r = rng.uniform(19, 25) if i < 157 else rng.uniform(3.2, 22)
        size = 0.065 + 0.38 * rng.random() ** 4
        p[f"cell{i}"] = dict(
            parent="liquid",
            shape="sphere",
            material="bubble",
            sides=10,
            radius=size,
            pos=[
                r * math.cos(a),
                35.15 + 0.14 * max(0, r - 24) - 0.34 * size,
                r * math.sin(a),
            ],
        )
    for i in range(24):
        a = rng.uniform(-1.3, 1.3)
        size = rng.uniform(0.15, 0.82)
        p[f"dew{i}"] = dict(
            parent="group",
            shape="sphere",
            material="water",
            sides=16,
            radius=size,
            pos=[32 * math.sin(a), rng.uniform(119, 133), 32 * math.cos(a)],
        )
    for i, (x, z, size) in enumerate(
        [
            (-32.3, 96, 0.82),
            (-31.5, 97.5, 0.45),
            (-30.6, 95.1, 0.32),
            (19, 95, 0.55),
            (22.8, 94.4, 1.22),
            (23.7, 96.2, 0.36),
            (24.7, 93, 0.39),
            (17.6, 96.9, 0.24),
            (32, 76, 1.1),
            (31.7, 78, 0.45),
            (32.5, 80, 0.35),
        ]
    ):
        p[f"drop{i}"] = dict(
            parent="frame",
            shape="sphere",
            material="water",
            sides=20,
            radius=size,
            pos=[x, 33.3, z],
        )
    return s


def countertop(scene):
    p = scene["parts"]
    # A turned walnut tamper on a machined steel base and a matching saucer.
    p["tamper"] = {"pos": [-151, 0, -26]}
    p["press"] = dict(
        parent="tamper",
        shape="cylinder",
        radius=27,
        height=13,
        bevel=1.6,
        sides=96,
        material="steel",
    )
    p["press"]["pos"] = [0, 6.5, 0]
    p["collar"] = dict(
        parent="tamper",
        shape="lathe",
        material="brass",
        profile=[[22, 12], [22, 14], [19, 16], [15, 17], [13, 22]],
        sides=64,
        smooth=True,
    )
    p["palm"] = dict(
        parent="tamper",
        shape="lathe",
        material="walnut",
        profile=[
            [13.4, 21],
            [13, 25],
            [12, 34],
            [13, 40],
            [17, 48],
            [21, 53],
            [24, 58],
            [25, 64],
            [24, 69],
            [22, 73],
            [16, 76],
            [8, 77],
            [0, 77],
        ],
        smooth=True,
        sides=72,
    )
    p["saucer"] = dict(
        shape="lathe",
        material="porcelain",
        pos=[152, 0, 53],
        profile=[
            [27, 0],
            [29, 0],
            [30, 2],
            [47, 5],
            [53, 9],
            [58, 13],
            [58, 14],
            [57, 15],
            [53, 14],
            [50, 12],
            [45, 9],
            [30, 5],
            [0, 5],
        ],
        sides=88,
        smooth=True,
    )
    p["saucerLine"] = dict(
        parent="saucer",
        shape="torus",
        material="brass",
        pos=[0, 14.5, 0],
        radius=57.8,
        tube=0.38,
        sides=96,
        steps=8,
    )
    p["secondCup"] = {"parent": "saucer", "pos": [0, 5, 0], "rot": [0, 170, 0]}
    for key in ("demitasse", "cupLine", "ear"):
        p["spare" + key] = {**p[key], "parent": "secondCup"}


def take(name, folder):
    scene = product()
    cfg = json.loads((HERE / "studio.json").read_text())
    if name != "studio":
        del cfg["sweep"]
    cfg["textures"].update(
        ivory={"color": os.path.relpath(folder / "dial.ppm", ROOT), "scale_mm": 46},
        crema={"pattern": "foam"},
        extract={"pattern": "liquid"},
    )
    if name == "studio":
        scene["camera"] = dict(eye=[414, 330, 794], target=[0, 144, 12], fov=26.9)
    if name == "morning":
        countertop(scene)
        scene["camera"] = dict(eye=[-365, 321, 750], target=[0, 134, 14], fov=32)
        cfg.update(
            rotation=95,
            gain=1.24,
            ev=-0.91,
            floor_radius=440,
            marble=True,
            floor=[0.385, 0.366, 0.32],
            floor_rough=0.38,
            f_stop=5.6,
            focus_mm=806,
            lights=[
                dict(
                    pos=[462, 422, 94],
                    target=[0, 120, 0],
                    size=[265, 500],
                    radiance=[7.6, 5.5, 3.59],
                )
            ],
        )
    if name == "macro":
        scene["camera"] = dict(eye=[-64, 154, 246], target=[-10, 70, 70], fov=27)
        cfg.update(
            rotation=113,
            gain=1.1,
            ev=-0.88,
            f_stop=13,
            floor_radius=420,
            marble=True,
            floor=[0.4, 0.33, 0.27],
            lights=[
                dict(
                    pos=[-240, 155, 130],
                    target=[0, 65, 80],
                    size=[105, 211],
                    radiance=[4.9, 4.5, 4.3],
                ),
                dict(
                    pos=[142, 187, 152],
                    target=[0, 67, 70],
                    size=[56, 116],
                    radiance=[3.8, 3.5, 3.38],
                ),
                dict(
                    pos=[120, 221, -120],
                    target=[0, 85, 60],
                    size=[100, 226],
                    radiance=[3.7, 3.6, 3.5],
                ),
            ],
        )
    return scene, cfg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="write the scenes and settings without rendering",
    )
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--spp", type=int, default=128)
    parser.add_argument(
        "--shots",
        nargs="+",
        choices=["studio", "morning", "macro"],
        default=["studio", "morning", "macro"],
    )
    args = parser.parse_args()
    if not (1 <= args.width <= 4096 and 1 <= args.spp <= 256):
        parser.error("width must be 1..4096 and spp must be 1..256")
    if len(set(args.shots)) != len(args.shots):
        parser.error("each shot must have a unique name")
    folder = args.out.resolve()
    folder.mkdir(parents=True)
    dial(folder / "dial.ppm")
    for name in args.shots:
        scene, settings = take(name, folder)
        data = folder / f"{name}.json"
        config = folder / f"{name}-photo.json"
        data.write_text(json.dumps(scene, indent=2) + "\n")
        config.write_text(json.dumps(settings, indent=2) + "\n")
        if args.prepare_only:
            continue
        subprocess.run(
            [
                ROOT / "prisma",
                "render",
                data,
                "--photo",
                config,
                "--width",
                str(args.width),
                "--spp",
                str(args.spp),
                "--out",
                folder / f"{name}.png",
            ],
            check=True,
            cwd=ROOT,
        )


if __name__ == "__main__":
    main()
