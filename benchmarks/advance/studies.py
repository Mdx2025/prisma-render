"""Small, deterministic Photoreal challenges. Run from the repository root."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "studio")]
from cli import Session
from studio.create import Scene, key, lighting
from examples.create.studies import build
from studio.landscape import landscape, drift
from studio.fracture import shatter


DARK = [0.002, 0.003, 0.006]


def lamp(pos, size, power, target=(0, 55, 0)):
    return dict(pos=pos, target=list(target), size=size, radiance=power)


def field():
    s = Scene(eye=[17, 114, 163], target=[0, 17, 2], fov=27)
    s.material("magnetite", color=[0.38, 0.40, 0.42], rough=0.105, metal=0.96, coat=0.24)
    s.part(
        "pool",
        "ferrofluid",
        "magnetite",
        width=260,
        pos=[0, 17, 0],
        resolution=132,
        wavelength=12,
        field=1.1,
        radius=39,
        damping=0.12,
        refine=3,
    )
    rig = lighting(s.data["camera"], 200, DARK)
    rig.update(
        gain=0.022,
        ev=0.25,
        f_stop=22,
        focus_mm=185,
        lights=[
            lamp([-112, 103, 48], [28, 140], [16, 17, 19]),
            lamp([128, 90, -120], [28, 167], [40, 14, 4]),
            lamp([105, 136, 55], [66, 124], [4, 6, 8]),
            lamp([-152, 100, -99], [47, 120], [7, 11, 20]),
        ],
    )
    return s.data, rig, 1.25


def bubble():
    s = Scene(eye=[0, 74, 236], target=[0, 72, 0], fov=34)
    s.material("soap", color=[1, 1, 1], rough=0, metal=0, ior=1.335)
    s.part("shell", "sphere", "soap", pos=[0, 71, 0], sides=180, radius=55)
    rig = lighting(s.data["camera"], 165, DARK)
    rig.update(
        gain=0.008,
        ev=0.65,
        bounces=7,
        films={"soap": dict(nm=470, gradient=-8.4)},
        lights=[
            lamp([-143, 176, 26], [106, 183], [13, 13, 13]),
            lamp([124, 112, -37], [56, 180], [12, 12, 12]),
            lamp([17, 194, -85], [181, 21], [9, 9, 9]),
            lamp([4, 158, 173], [195, 82], [6, 6, 6]),
        ],
    )
    return s.data, rig, 0


def dew():
    s = build("berry")
    s["camera"].update(eye=[32, 53, 121], target=[0, 38, 16], fov=39)
    rng = random.Random(80)
    for ink in ("rose", "ruby"):
        s["materials"][ink].update(ior=1.36, metal=0, rough=0, coat=0)
    s["materials"]["water"] = dict(color=[1, 1, 1], rough=0, metal=0, ior=1.333)
    for name, part in list(s["parts"].items()):
        if not name.startswith("drupe_") or part["shape"] != "sphere":
            continue
        part["sides"] = 64
        x, y, z = part["pos"]
        for i in range(3):
            a = math.atan2(z, x) + rng.uniform(-0.7, 0.7)
            b = rng.uniform(-0.35, 0.95)
            q = rng.uniform(0.4, 1.55) ** 2
            r = part["radius"] + 0.86 * q
            pos = [
                x + r * math.cos(a) * math.cos(b),
                y + r * math.sin(b),
                z + r * math.sin(a) * math.cos(b),
            ]
            s["parts"][name + "_drop" + str(i)] = dict(
                shape="sphere", material="water", pos=pos, radius=q, sides=20
            )
    rig = lighting(s["camera"], 105, [0.025, 0.002, 0.003])
    rig.update(
        gain=0.065,
        bounces=18,
        f_stop=26,
        focus_mm=98,
        glass_rough=0.17,
        ev=-0.65,
        scattering={
            k: dict(distance_mm=2.8, forward=0.22, attenuation_mm=3.1) for k in ("rose", "ruby")
        },
        lights=[
            lamp([-69, 94, 36], [38, 95], [9, 8, 8]),
            lamp([67, 56, -45], [55, 89], [27, 18, 15]),
            lamp([28, 87, 112], [21, 35], [6, 5, 5]),
        ],
    )
    return s, rig, 0


def chocolate():
    s = build("splash")
    s["camera"].update(eye=[104, 67, 170], target=[0, 28, 0], fov=32)
    s["materials"]["water"] = dict(color=[0.085, 0.016, 0.004], rough=0.28, metal=0, coat=0.54)
    s["parts"]["pour"].update(
        resolution=102,
        viscosity=0.74,
        velocity=[138, -30, 18],
        lattice=8,
        pitch=5.2,
        surface_radius=2.0,
    )
    s["materials"]["ice"] = dict(color=[0.54, 0.24, 0.07], rough=0.37, metal=0)
    s["materials"]["glass"] = dict(color=[0.036, 0.012, 0.004], rough=0.24, metal=0.4)
    rig = lighting(s["camera"], 180, [0.105, 0.026, 0.007])
    rig.update(ev=0, gain=0.072)
    return s, rig, 0.16


def melt():
    s = Scene(eye=[57, 64, 126], target=[0, 13, 0], fov=30)
    s.material("cacao", color=[0.086, 0.021, 0.007], rough=0.245, metal=0, coat=0.42)
    s.material("plate", color=[0.18, 0.068, 0.022], rough=0.31, metal=0.83)
    s.part("disk", "cylinder", "plate", height=5, radius=70, pos=[0, 2.5, 0], sides=128, bevel=1)
    s.part(
        "block",
        "liquid",
        "cacao",
        width=115,
        pitch=4.5,
        pos=[0, 23, 0],
        floor=-18,
        viscosity=0.94,
        surface_radius=1.85,
        resolution=88,
        lattice=8,
        thermal=dict(
            initial_c=18, melt_c=31, latent_k=13, air_c=44, plate_c=72, transfer=3, diffusion=14
        ),
    )
    rig = lighting(s.data["camera"], 140, [0.04, 0.008, 0.003])
    rig.update(
        gain=0.112,
        ev=0.1,
        f_stop=16,
        focus_mm=144,
        lights=[
            lamp([-72, 108, 15], [27, 95], [10, 8, 6], [0, 15, 0]),
            lamp([105, 74, -82], [73, 44], [15, 10, 5], [0, 18, 0]),
        ],
    )
    return s.data, rig, 0.36


def shards():
    s = Scene(eye=[165, 130, 458], target=[0, 110, 0], fov=38)
    s.material("turquoise", color=[0.02, 0.32, 0.44], metal=0.57, rough=0.18, coat=0.29)
    shatter(
        s,
        "sliver",
        "turquoise",
        cells=21,
        seed=28,
        impulse=515,
        gravity=2250,
        seconds=0.55,
        centre=(0, 98, 0),
        fps=48,
        thickness=9,
        gap=0.007,
    )
    rig = lighting(s.data["camera"], 250, [0.015, 0.032, 0.036])
    rig.update(gain=0.35, ev=0.15)
    return s.data, rig, 0.108


def pressure():
    s = Scene(eye=[47, 90, 229], target=[0, 44, 0], fov=28)
    s.material("copper", color=[0.7, 0.16, 0.08], rough=0.195, metal=0.94, coat=0.14)
    s.part(
        "rubber",
        "membrane",
        "copper",
        radius=40,
        pressure=1.12,
        stiffness=0.38,
        pos=[0, 66, 0],
        resolution=4,
        floor=-66,
        inflate_seconds=0.73,
        acceleration=[0, -210, 0],
    )
    rig = lighting(s.data["camera"], 103, [0.024, 0.039, 0.072])
    return s.data, rig, 0.78


def clock():
    s = Scene(eye=[76, 214, 114], target=[0, 27, 0], fov=31)
    s.material("brass", "polishedBrass")
    s.material("case", color=[0.012, 0.017, 0.026], metal=0.74, rough=0.28)
    s.material("steel", color=[0.42, 0.44, 0.48], metal=1, rough=0.2)
    s.material("ruby", color=[0.36, 0.005, 0.012], metal=0.26, rough=0.13, coat=0.31)
    s.part("chassis", "cylinder", "case", radius=96, height=14, bevel=2, sides=144, pos=[0, 7, 0])
    # Two pitch circles with opposite angular velocities in a 32:20 ratio.
    for j, teeth in enumerate((32, 20)):
        pitch = 1.24 * teeth
        center = [-25 + j * (52 * 1.24), 23, 0]
        ink = "brass" if not j else "steel"
        parent = s.group(
            f"wheel{j}",
            motion=[
                key(i / 16, center, [0, (1 - 2 * j) * i * 360 / teeth + j * 180 / teeth, 0])
                for i in range(17)
            ],
        )

        def add(name, kind, material, **kwargs):
            s.part(f"{name}{j}", kind, material, parent=parent, **kwargs)

        add(
            "rim",
            "gear",
            ink,
            teeth=teeth,
            module=2.48,
            height=4,
            bore=7.5,
            backlash=0.05,
            sides=12,
        )
        add(
            "inset",
            "cylinder",
            "case",
            radius=pitch - 6,
            height=1,
            pos=[0, 2.1, 0],
            bevel=0.25,
            sides=128,
        )
        add("lip", "torus", ink, radius=pitch - 5, tube=0.45, pos=[0, 2.4, 0], sides=128)
        for i in range(4):
            add(
                f"bar_{i}_",
                "box",
                ink,
                size=[2.3, 1.1, 2 * pitch - 9],
                corner=0.43,
                bevel=0.26,
                pos=[0, 2.9, 0],
                rot=[0, i * 45, 0],
            )
        add("hub", "cylinder", ink, radius=8, height=9, bevel=0.52, sides=80)
        add("collar", "cylinder", "steel", radius=5, height=10, bevel=0.52, sides=80)
        add("bearing", "sphere", "ruby", radius=3.25, pos=[0, 4.3, 0], sides=64)
    rig = lighting(s.data["camera"], 144, DARK)
    rig.update(gain=0.32, ev=-0.25, f_stop=9, focus_mm=229)
    return s.data, rig, 0


def grove(kind):
    town = kind == "tower"
    s = Scene(eye=[140, 340 if town else 191, 455], target=[0, 116, -260], fov=41)
    s.material(
        "bark",
        color=[0.065, 0.073, 0.092] if town else [0.044, 0.023, 0.013],
        rough=0.27 if town else 0.72,
        metal=0.64 if town else 0,
    )
    palette = (
        [[0.98, 0.57, 0.22], [0.54, 0.58, 0.61], [0.22, 0.51, 0.68]]
        if town
        else [[0.025, 0.093, 0.058], [0.044, 0.12, 0.045], [0.015, 0.061, 0.052]]
    )
    for i, color in enumerate(palette):
        s.material(
            f"ink{i}", color=color, rough=0.23 if town else 0.57, metal=0.72 if town else 0.04
        )
    rng = random.Random(707)
    sites = []
    for z in range(44):
        for x in range(-20, 21):
            if town and (x % 5 == 0 or z % 6 == 4):
                continue
            jitter = 0 if town else 26
            u = x * 68 + rng.uniform(-jitter, jitter)
            if not town and abs(u - 86 * math.cos(0.28 * z)) < 58:
                continue
            sites.append([u, 0, 218 - 66 * z + rng.uniform(-jitter, jitter)])
    landscape(
        s, "lot", sites, list(s.materials), kind=kind, height=192, width=1080, error=0.45, seed=701
    )
    rig = dict(
        sky=dict(azimuth=101, elevation=14, size=3.5, haze=1.8, sun=3.2),
        haze=dict(density=0.19, color=[0.85, 0.86, 0.91], forward=0.72),
        bounces=7,
        gain=0.25,
        ev=0.15,
        floor=[0.062, 0.063, 0.052] if town else [0.126, 0.085, 0.028],
        floor_radius=10000,
        floor_rough=0.77,
        denoise=True,
        tonemap="agx",
        blue_noise=True,
    )
    return s.data, rig, 0


def forest():
    return grove("pine")


def canopy():
    """A dense treeline. Share each spruce across sites and break up the skyline."""
    s = Scene(eye=[-136, 550, 433], target=[64, 400, -360], fov=52)
    s.data["instancing"] = "always"
    s.material("bark", color=[0.095, 0.042, 0.019], rough=0.85, metal=0)
    for i, tint in enumerate(
        ([0.042, 0.111, 0.061], [0.026, 0.083, 0.073], [0.049, 0.116, 0.046], [0.082, 0.157, 0.078])
    ):
        s.material("forest" + str(i), color=tint, rough=0.7, metal=0)
    rng = random.Random(104)
    for row in range(24):
        for col in range(-14, 15):
            x = col * 151 + rng.uniform(-53, 53)
            z = 287 - 148 * row + rng.uniform(-59, 59)
            if abs(x + 175 - 175 * math.cos(row * 0.36)) < 91 and row < 9:
                continue
            site = f"site{row}_{col + 14}"
            variant = rng.randrange(4)
            h = 355 + 46 * variant
            level = 3 if row < 5 else 2 if row < 13 else 1
            y = 22 + 80 * math.sin(0.002 * x + 0.0018 * z) + 0.12 * abs(x) + 0.084 * -z
            s.part(
                site + "t",
                "lathe",
                "bark",
                sides=10,
                smooth=True,
                pos=[x, y - 50, z],
                profile=[
                    [h * 0.028, -760],
                    [h * 0.017, 0.17 * h],
                    [h * 0.004, 0.83 * h],
                    [h * 0.001, 0.999 * h],
                ],
            )
            s.part(
                site,
                "spruce",
                "forest" + str(variant),
                height=h,
                seed=820 + variant,
                detail=level,
                pos=[x, y - 50, z],
                rot=[0, rng.uniform(-180, 180), 0],
            )
    rig = dict(
        sky=dict(azimuth=163, elevation=10, size=3.7, haze=1.7, sun=1.55),
        haze=dict(
            density=0.13,
            color=[0.82, 0.9, 0.97],
            forward=0.48,
            puffs=[
                dict(center=[-420, 148, -749], radius=603, density=0.78),
                dict(center=[390, 212, -1304], radius=650, density=0.98),
            ],
        ),
        bounces=6,
        gain=0.35,
        ev=0.45,
        sample_clamp=3,
        floor=[0.048, 0.094, 0.032],
        floor_radius=15000,
        floor_rough=0.77,
        denoise=True,
        tonemap="agx",
        blue_noise=True,
    )
    return s.data, rig, 0


def city():
    return grove("tower")


def wish(filaments=68, strand=0.038):
    rng = random.Random(142)
    s = Scene(eye=[6, 172, 208], target=[4, 146, 0], fov=33)
    s.material("stem", color=[0.084, 0.101, 0.019], rough=0.61, metal=0)
    s.material("seed", color=[0.27, 0.091, 0.019], rough=0.51, metal=0)
    s.material("silk", color=[0.95, 0.864, 0.72], rough=0.49, metal=0)
    s.part(
        "branch",
        "sweep",
        "stem",
        path=[[-35, 0, 0], [-15, 95, 0], [-2, 120, 0], [0, 140, 0]],
        radius=2.05,
        smooth=True,
    )
    s.part("heart", "sphere", "stem", radius=9, pos=[0, 144, 0], sides=48)
    released = {}
    for i in range(132):
        y = 1 - 1.82 * (i + 0.5) / 132
        r, a = math.sqrt(1 - y * y), i * 2.399963
        direction = [r * math.cos(a), y, r * math.sin(a)]
        u, v = [-math.sin(a), 0, math.cos(a)], [y * math.cos(a), -r, y * math.sin(a)]
        base = s.group(f"seed{i}", pos=[x + 8 * d for x, d in zip([0, 144, 0], direction)])

        def point(h, q=0, theta=0):
            return [
                h * d + q * (math.cos(theta) * b + math.sin(theta) * c)
                for d, b, c in zip(direction, u, v)
            ]

        reach = rng.uniform(25, 31)
        s.part(
            base + "Pod",
            "sweep",
            "seed",
            parent=base,
            path=[point(0), point(5)],
            radius=0.64,
            sides=8,
        )
        s.part(
            base + "Stem",
            "sweep",
            "silk",
            parent=base,
            path=[point(5), point(reach)],
            radius=0.125,
            sides=6,
        )
        for k in range(filaments):
            theta, q = (k + rng.random() * 0.62) * math.tau / filaments, rng.uniform(5.2, 8.05)
            high = rng.uniform(3.6, 6.1)
            s.part(
                base + f"Hair{k}",
                "sweep",
                "silk",
                parent=base,
                path=[
                    point(reach),
                    point(reach + 0.78 * high, 0.52 * q, theta),
                    point(reach + high, q, theta + 0.09),
                ],
                radius=strand,
                sides=5,
            )
        if direction[0] > 0.48 and y > 0.03:
            released[base] = [rng.uniform(20, 55), rng.uniform(8, 28), rng.uniform(12, 78)]
    drift(s, released, seconds=2, fps=16, wind=[63, 9, 65], drag=0.94, gravity=[0, -14, 0])
    for name in released:
        motion = s.parts[name]["motion"]
        hold = rng.uniform(0.04, 0.69)
        for m in motion:
            m["time"] += hold
        motion.insert(0, dict(motion[0], time=0))
    rig = lighting(s.data["camera"], 165, DARK)
    rig.update(
        gain=0.008,
        ev=0.55,
        focus_mm=184,
        f_stop=11,
        lights=[
            lamp([-142, 206, -77], [62, 159], [23, 20, 15], [0, 142, 0]),
            lamp([123, 221, -34], [31, 119], [13, 22, 28], [0, 142, 0]),
            lamp([-15, 141, 93], [62, 52], [2, 1, 0.5], [0, 142, 0]),
        ],
    )
    return s.data, rig, 0.62


def micro():
    return wish(114, 0.008)


STUDIES = {
    fn.__name__: fn
    for fn in (
        field,
        bubble,
        dew,
        chocolate,
        clock,
        pressure,
        forest,
        city,
        wish,
        micro,
        melt,
        shards,
        canopy,
    )
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cases", choices=list(STUDIES), nargs="+", default=list(STUDIES))
    p.add_argument("--width", type=int, default=352)
    p.add_argument("--spp", type=int, default=32)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--device", choices=("cpu", "auto", "gpu"), default="cpu")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        session = Session(worker)
        for name in args.cases:
            model, lights, pose = STUDIES[name]()
            model, lights = json.loads(json.dumps([model, lights]))
            lights["detail"] = True
            for suffix, doc in (("", model), ("-light", lights)):
                (args.out / f"{name}{suffix}.json").write_text(json.dumps(doc, indent=2))
            layout = session.update(model, pose)
            path = args.out / f"{name}.png"
            opt = dict(workers=args.workers) if args.device == "cpu" else {}
            stats = session.frame(
                dict(
                    device=args.device,
                    width=args.width,
                    spp=args.spp,
                    out=str(path),
                    photo=lights,
                    **opt,
                )
            )
            print(
                json.dumps(
                    dict(
                        case=name,
                        pose=pose,
                        triangles=layout["triangles"],
                        update_ms=layout["update_ms"],
                        sha256=sha256(path.read_bytes()).hexdigest(),
                        **stats,
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
