"""Recreate the five original fixed-sample controls, including both OBJ meshes.

Preserve the order of random draws and vertex emissions: this is a regression
fixture. Unlike the newer physics studies, the field is an analytic surface.
"""

import argparse
import json
from math import asin, atan2, copysign, cos, exp, hypot, pi, sin, sqrt, tau
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from studio.create import Scene, lighting


def lamp(p, w, h, c, t=[0, 62, 0]):
    return dict(pos=p, target=t, size=[w, h], radiance=c)


def make(name, folder):
    rng = random.Random(221)
    u = rng.uniform
    s = Scene(eye=[0, 68, 270], target=[0, 64, 0], fov=32)
    l = lighting(s.data["camera"], 140, [0.002, 0.003, 0.006])
    l.update(gain=0.07, ev=0.28, detail=True)
    if name == "Lens":
        s.material("glass", "opticalGlass")
        s.material("ink", color=[0.0005, 0.0005, 0.0005], metal=0, rough=0.7)
        s.material("ivory", color=[0.95, 0.91, 0.84], metal=0, rough=0.7)
        s.material("red", color=[0.77, 0.001, 0.001], metal=0, rough=0.54)
        s.part("world", "sphere", "glass", radius=51, sides=192, pos=[0, 64, 0])
        s.part("wall", "box", "ivory", pos=[0, 60, -165], size=[600, 400, 3])
        for i in range(23):
            s.part(
                "line" + str(i),
                "box",
                "ink",
                size=[380, 5, 1],
                pos=[0, 65 + 12 * (i - 11), -162],
                rot=[0, 0, 0],
            )
        s.part(
            "sun",
            "cylinder",
            "red",
            radius=44,
            height=2,
            sides=192,
            pos=[-46, 92, -157],
            rot=[90, 0, 0],
        )
        l.update(
            bounces=14,
            ev=0.0,
            lights=[
                lamp([-128, 160, 24], 60, 166, [13, 12, 11], [0, 60, -160]),
                lamp([170, 45, 0], 48, 174, [11, 11, 11], [0, 60, -160]),
            ],
        )
    if name == "Tide":
        s.data["camera"].update(eye=[80, 135, 258], target=[0, 51, 0], fov=36)
        for i in range(64):
            t = i / 63
            s.material(
                "m" + str(i),
                color=[0.008 + 0.09 * t**4, 0.02 + 0.58 * t**3, 0.1 + 0.7 * t],
                metal=0.49,
                coat=0.26,
                rough=0.23,
            )
            s.part(
                "page" + str(i),
                "box",
                "m" + str(i),
                pos=[0, 1 + 1.64 * i, 0],
                rot=[0, 205 * t - 52, 0],
                size=[105, 1.17, 52],
                corner=7,
                bevel=0.48,
                sides=6,
            )
        l.update(
            lights=[
                lamp([-110, 167, 63], 56, 151, [8, 10, 13]),
                lamp([165, 102, -62], 50, 150, [21, 24, 27]),
                lamp([36, 65, 154], 18, 117, [5, 5, 6]),
            ]
        )
    if name == "Bloom":
        s.data["import"] = "flower.obj"
        s.material("back", color=[0.001, 0.001, 0.001], metal=0, rough=1)
        s.part("wall", "box", "back", pos=[0, 100, -75], size=[650, 550, 3])
        s.data["camera"].update(eye=[-86, 146, 243], target=[0, 75, 12], fov=34)
        with open(folder / "flower.mtl", "w") as f:
            for i in range(9):
                print(
                    f"newmtl red{i}\nKd {u(0.41, 0.68)} {u(0.002, 0.007)} {u(0.012, 0.03)}\nPr .56",
                    file=f,
                )
        with open(folder / "flower.obj", "w") as f:
            print("mtllib flower.mtl", file=f)
            n = 1
            for k in range(9):
                print("usemtl red" + str(k), file=f)
                a = (k if k < 5 else k - 4.7) * tau / (5 if k < 5 else 4) + 0.36
                size = u(55, 64) if k < 5 else u(43, 52)
                nx = 96
                ny = 100
                for i in range(nx + 1):
                    t = i / nx
                    for j in range(ny + 1):
                        v = j / ny * 2 - 1
                        ang = (
                            a + v * (0.98 if k < 5 else 1.12) * (0.6 + 0.4 * sin(pi * t)) + 0.15 * t
                        )
                        r = (
                            6
                            + (size - 6) * t * (1 - 0.21 * v**4)
                            + t**4
                            * (sin(16 * v + k) + 0.7 * sin(31 * v + 3 * k) + 0.37 * sin(48 * v))
                        )
                        z = (
                            3
                            + (16 if k < 5 else 30) * t**1.2
                            + (5 + v * 8) * t
                            + 4 * sin(ang * 3 + k + t * 3) * t
                            + sin(v * 15 + t * 3 + k) * t * 1.58
                            + 0.37 * sin(33 * v + k + t + sin(10 * v)) * t
                            + 0.15 * sin(106 * v + 2 * t + sin(24 * v)) * t
                            + 1.1 * sin(6 * t + v * 3 + k) * t
                        )
                        print(
                            "v %.7f %.7f %.7f"
                            % (r * cos(ang) * 0.001, 0.077 + r * sin(ang) * 0.001, z * 0.001),
                            file=f,
                        )
                for i in range(nx):
                    for j in range(ny):
                        p = n + i * (ny + 1) + j
                        print("f", p, p + ny + 1, p + ny + 2, p + 1, file=f)
                n += (nx + 1) * (ny + 1)
        s.material("charcoal", color=[0.008, 0.004, 0.013], metal=0.14, rough=0.42)
        s.material("pollen", color=[0.86, 0.36, 0.021], metal=0.18, rough=0.39)
        s.material("leaf", color=[0.035, 0.075, 0.01], metal=0, rough=0.58)
        s.part(
            "stem",
            "sweep",
            "leaf",
            path=[[14, -2, -14], [5, 20, -11], [-3, 50, -8], [0, 77, 1]],
            radius=1.8,
            sides=32,
        )
        s.part("heart", "sphere", "charcoal", pos=[0, 77, 5], radius=10, sides=64)
        for i in range(720):
            a = 2.399963 * i
            r = 9.9 * sqrt((i + 0.5) / 720)
            s.part(
                "core" + str(i),
                "sphere",
                "charcoal",
                radius=u(0.38, 0.6),
                pos=[r * cos(a), 77 + r * sin(a), 5 + sqrt(100 - r * r)],
                sides=10,
            )
        for i in range(340):
            a = i * 2.39996
            r = u(10, 20)
            h = u(14, 22) - 0.53 * (r - 10)
            tip = [r * cos(a), 77 + r * sin(a), h]
            s.part(
                "fil" + str(i),
                "sweep",
                "charcoal",
                radius=u(0.09, 0.19),
                sides=6,
                path=[
                    [6 * cos(a), 77 + 6 * sin(a), 4],
                    [0.76 * r * cos(a + 0.09), 77 + 0.76 * r * sin(a + 0.09), h * 0.64],
                    tip,
                ],
            )
            s.part(
                "tip" + str(i),
                "sphere",
                "pollen" if u(0, 1) < 0.35 else "charcoal",
                pos=tip,
                radius=u(0.35, 0.68),
                sides=12,
            )
        l.update(
            gain=0.038,
            ev=0.14,
            lights=[
                lamp([-125, 203, 58], 55, 125, [11, 10, 9]),
                lamp([166, 90, 0], 32, 130, [15, 12, 11]),
                lamp([50, 35, 165], 80, 100, [1.8, 1.7, 1.7]),
            ],
        )
    if name == "Lens":
        for k in ["eye", "target"]:
            s.data["camera"][k][1] += 130
        for p in s.parts.values():
            if "pos" in p:
                p["pos"][1] += 130
            else:
                p["pos"] = [0, 130, 0]
        for light in l["lights"]:
            for k in ["pos", "target"]:
                light[k] = list(light[k])
                light[k][1] += 130
    if name == "Field":
        s.data["import"] = "flux.obj"
        s.data["camera"].update(eye=[68, 111, 178], target=[0, 9, 0], fov=32)
        with open(folder / "flux.mtl", "w") as f:
            print("newmtl oil\nKd .061 .076 .094\nPm .91\nPr .135\nPc .35", file=f)
        with open(folder / "flux.obj", "w") as f:
            print("mtllib flux.mtl\nusemtl oil", file=f)
            m = 540
            for i in range(m + 1):
                x = (i / m - 0.5) * 184
                for j in range(m + 1):
                    z = (j / m - 0.5) * 184
                    x0 = x
                    z0 = z
                    x += copysign(max(0, abs(x) - 68) ** 2 * 1.2, x)
                    z += copysign(max(0, abs(z) - 68) ** 2 * 1.2, z)
                    d = hypot(x, z)
                    a = atan2(z, x)
                    xx = x + 0.016 * d * sin(3 * a)
                    zz = z + 0.016 * d * cos(4 * a)
                    pitch = 13.4
                    v = zz / (pitch * sqrt(0.75))
                    w = xx / pitch - v * 0.5
                    h = (cos(tau * v) + cos(tau * w) + cos(tau * (v + w)) + 1.5) / 4.5
                    y = (
                        1
                        + 10 * exp(-((d / 32) ** 2))
                        + 24 * exp(-((d / 39) ** 3.7)) * (1 - sqrt(max(0, 1 - h**1.15) + 0.001))
                        + 0.75 * sin(0.6 * d - 0.4) * exp(-(((d - 45) / 15) ** 2))
                    )
                    print("v %.7f %.7f %.7f" % (x * 0.001, y * 0.001, z * 0.001), file=f)
                    x = x0
                    z = z0
            for i in range(m):
                for j in range(m):
                    p = 1 + i * (m + 1) + j
                    print("f", p, p + 1, p + m + 2, p + m + 1, file=f)
        l.update(
            gain=0.019,
            ev=0.22,
            lights=[
                lamp([-171, 124, 26], 43, 180, [15, 16, 18]),
                lamp([164, 82, -119], 34, 175, [32, 13, 3]),
                lamp([85, 135, 59], 60, 110, [3, 4, 5]),
                lamp([-178, 102, -108], 78, 118, [8, 12, 20]),
            ],
            f_stop=16,
            focus_mm=204,
        )
    if name == "Wish":
        s.data["camera"].update(eye=[0, 170, 277], target=[0, 170, 0], fov=33)
        s.material("silver", color=[0.84, 0.78, 0.63], metal=0.08, rough=0.49)
        s.material("gold", color=[0.41, 0.2, 0.046], metal=0.05, rough=0.53)
        s.material("jade", color=[0.034, 0.068, 0.008], metal=0, rough=0.52)
        c = [-19, 163, 0]
        s.part(
            "stem",
            "sweep",
            "jade",
            radius=1.65,
            sides=24,
            path=[
                [-19 + 14 * sin(1.8 * i / 44) - 14 * i / 44, 163 - 97 * i / 44, -8 * i / 44]
                for i in range(45)
            ],
        )
        s.part("heart", "sphere", "gold", radius=8, sides=64, pos=c)

        def seed(i, base, a, h, k=1):
            n = [cos(a) * cos(h), sin(h), sin(a) * cos(h)]
            X = [sin(a), 0, -cos(a)]
            Y = [-cos(a) * sin(h), cos(h), -sin(a) * sin(h)]

            def p(t, x=0, y=0):
                return [b + k * (t * d + x * f + y * g) for b, d, f, g in zip(base, n, X, Y)]

            sz = u(33, 37)
            s.part(f"grain{i}", "sweep", "gold", radius=0.51 * k, sides=8, path=[p(7), p(14)])
            s.part(
                f"rod{i}",
                "sweep",
                "silver",
                radius=0.119 * k,
                sides=6,
                path=[p(13), p(22, 0.34), p(sz)],
            )
            for j in range(68):
                angle = tau * j / 68 + u(-0.03, 0.03)
                span = u(7.5, 12)
                reach = u(4, 11)

                def air(t):
                    w = angle + t * 0.14
                    return p(
                        sz + reach * (1.64 * t - 0.64 * t * t), t * span * cos(w), t * span * sin(w)
                    )

                s.part(
                    f"h{i}_{j}",
                    "sweep",
                    "silver",
                    radius=k * u(0.024, 0.055),
                    sides=4,
                    path=[air(t / 5) for t in range(6)],
                )

        for i in range(139):
            h = asin(-0.945 + 1.945 * (i + 0.5) / 139)
            a = 2.399963 * i + u(-0.04, 0.04)
            if 0.86 * cos(a) * cos(h) + 0.48 * sin(h) > 0.84:
                continue
            seed(i, c, a, h)
        seed(189, [14, 180, 16], 0.15, 1.28, 0.86)
        seed(190, [36, 210, -9], -0.24, 0.77, 0.72)
        seed(191, [44, 158, 30], 0.07, 1.37, 0.64)
        l.update(
            gain=0.014,
            floor=[0.001, 0.003, 0.004],
            ev=0.21,
            f_stop=10,
            focus_mm=259,
            lights=[
                lamp([-159, 217, -92], 38, 128, [18, 21, 23], c),
                lamp([145, 233, -71], 47, 135, [36, 31, 21], c),
                lamp([57, 190, 126], 53, 62, [2, 1.7, 1.3], c),
            ],
        )
    return s.data, l


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/originals"))
    folder = parser.parse_args().out
    folder.mkdir(exist_ok=False, parents=True)
    for name in ("Lens", "Wish", "Bloom", "Tide", "Field"):
        scene, light = make(name, folder)
        for suffix, data in [("", scene), ("-lit", light)]:
            (folder / f"{name}{suffix}.json").write_text(json.dumps(data))


if __name__ == "__main__":
    main()
