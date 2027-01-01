"""Compile an editable product film to a deterministic CPU worker request."""

from dataclasses import dataclass
import math
from pathlib import Path

from model import count, fields, number, require
from . import assets

FABRICS = ("silk", "organza", "velvet", "satin", "cotton", "gauze", "lycra", "leather")
SHOTS = (
    "macro_glass",
    "macro_label",
    "macro_sweep",
    "hero_reveal",
    "orbital",
    "low_angle",
    "dolly_in",
    "rack_focus",
    "speed_ramp",
    "tracking",
    "impact",
    "fixed",
    "low_angle_impact",
)
# Sky, fabric, product, temperature in kelvin, softbox width, fill.
LOOKS = {
    "luxury_perfume": ("#ff9239", "#bb5925", "#ee5009", 5600, 0.55, 0.24),
    "dark_premium": ("#3c404b", "#414358", "#895445", 6400, 0.25, 0.12),
    "automotive": ("#9cb6c9", "#325579", "#c41b24", 7000, 0.32, 0.28),
    "jewelry": ("#817261", "#703c32", "#f3c77d", 5400, 0.12, 0.19),
    "cosmetics": ("#f4af9e", "#d58d7c", "#d59188", 6100, 0.86, 0.42),
    "soft_editorial": ("#e1d8c3", "#b5a690", "#9f8366", 6500, 0.92, 0.52),
    "technology": ("#4b88c6", "#326493", "#79cbdb", 7700, 0.32, 0.34),
    "golden_hour": ("#ffa638", "#ba5420", "#cc653a", 3700, 0.67, 0.22),
}
TYPES = ("bottle", "jar", "cylinder", "box", "sphere", "mesh")
SURFACES = ("glass", "fluted_glass", "metal", "ceramic", "matte")


def choice(value, options):
    require(isinstance(value, str) and value in options, "expected one of: " + ", ".join(options))
    return value


def flag(value):
    require(type(value) is bool, "expected boolean")
    return int(value)


def color(value):
    require(isinstance(value, str) and len(value) == 7 and value.startswith("#"), "expected #RRGGBB")
    raw = bytes.fromhex(value[1:])
    require(len(raw) == 3, "expected three colour channels")
    return [v / 255 for v in raw]


def scalar(data, key, default, low, high):
    return number(data.get(key, default), low, high)


def xyz(values, bound):
    require(isinstance(values, list) and len(values) == 3, "expected three coordinates")
    return [number(v, -bound, bound) for v in values]


def geometry(p, folder, h, r, kind):
    rings, vertices, faces = [], [], []
    if "profile" in p:
        require(kind in ("bottle", "jar", "cylinder"), "profile requires a revolved part")
        profile = p["profile"]
        require(isinstance(profile, list) and 2 <= len(profile) <= 512, "expected [height, radius] pairs")
        for pair in profile:
            require(isinstance(pair, list) and len(pair) == 2, "invalid ring")
            y, radius = pair
            rings.append((number(y, 0, h), number(radius, 0.001, 5000)))
        require(
            rings[0][0] == 0 and rings[-1][0] == h and all(a[0] < b[0] for a, b in zip(rings, rings[1:])),
            "profile must span 0..height in increasing order",
        )
        r = max(v for _, v in rings)
    elif kind == "mesh":
        require(isinstance(p.get("mesh"), str), "expected OBJ path")
        vertices, faces = assets.mesh(folder / p["mesh"], h)
        r = max(math.hypot(x, z) for x, _, z in vertices)
    elif kind == "box":
        d = scalar(p, "depth", 2 * r, 1, 5000) / 2
        vertices = [(x, y, z) for y in (0, h) for z in (-d, d) for x in (-r, r)]
        for i, j, k, l in (
            (0, 1, 3, 2),
            (4, 6, 7, 5),
            (0, 4, 5, 1),
            (2, 3, 7, 6),
            (1, 5, 7, 3),
            (0, 2, 6, 4),
        ):
            faces.extend([(i, j, k), (i, k, l)])
        r = math.hypot(r, d)
    elif kind == "sphere":
        r = h / 2
        rings = [
            (r * (1 - math.cos(i * math.pi / 48)), r * max(0.001, math.sin(i * math.pi / 48)))
            for i in range(49)
        ]
    else:
        bevel = scalar(p, "bevel", min(0.026 * h, 0.48 * r), 0, min(0.19 * h, 0.49 * r))
        top = (0.73 if kind == "bottle" else 0.97) * h
        rings = [(0, r)]
        if bevel > 0:
            rings = [(0, r - bevel), (0.25 * bevel, r - 0.32 * bevel), (bevel, r)]
        if kind == "bottle":
            rings += [
                (top, 0.885 * r),
                (0.77 * h, 0.844 * r),
                (0.79 * h, 0.77 * r),
                (0.81 * h, 0.42 * r),
                (0.83 * h, 0.42 * r),
                (0.835 * h, 0.46 * r),
                (0.986 * h, 0.46 * r),
                (h, 0.41 * r),
            ]
        else:
            if bevel > 0:
                rings.append((h - bevel, r))
            rings.append((h, r - bevel))
    require(0.05 <= r / h <= 3, "check height and radius of the load")
    return r, rings, vertices, faces


def schedule(cinematic, frames):
    fields(cinematic, "", "shots protect_label")
    items = cinematic.get("shots", ["low_angle"])
    require(isinstance(items, list) and 1 <= len(items) <= frames, "expected shots")
    shots, ends = [], [0]
    for i, item in enumerate(items):
        s = {"type": item} if isinstance(item, str) else item
        fields(
            s,
            "type",
            "frames azimuth elevation distance span target_x target_y eye_y aperture travel ramp",
        )
        name = choice(s["type"], SHOTS)
        duration = count(s.get("frames", (frames - ends[-1]) // (len(items) - i)), 1, frames)
        ends.append(ends[-1] + duration)
        vals = [
            math.radians(scalar(s, "azimuth", 24, -360, 360)),
            math.radians(scalar(s, "elevation", 0, -80, 80)),
        ]
        vals += [
            scalar(s, k, default, lo, hi)
            for k, default, lo, hi in (
                ("distance", 3.83, 1.1, 40),
                ("span", 1.326, 0.1, 20),
                ("target_x", 0.11, -5, 5),
                ("target_y", 0.545, -5, 5),
                ("eye_y", 0.139, -5, 5),
                ("aperture", 2.5, 0, 30),
                ("travel", 1, 0, 1.9),
                ("ramp", 0.38, 0, 1),
            )
        ]
        shots.append((name, ends[-2], ends[-1], *vals))
    require(ends[-1] == frames, "sum of shot frames must match duration * fps")
    return shots


@dataclass
class Recipe:
    fps: int
    frames: int
    release: float
    shots: list
    mass: float
    quality: int
    height_mm: float
    cap: float
    interaction: str
    spec: bytes

    def request(self, width, height, samples, refine, workers, selected, factor, inspector):
        line = [
            self.frames,
            self.fps,
            self.release,
            width,
            height,
            samples,
            refine,
            workers,
            factor,
            int(inspector),
            len(selected),
            *selected,
        ]
        return (" ".join(map(str, line)) + "\n").encode() + self.spec


def compile_recipe(data, folder):
    folder = Path(folder)
    fields(data, "product", "fabric liquid lighting cinematic animation version")
    count(data.get("version", 1), 1, 1)
    p, f, a, light, liquid = (
        data.get(key, {}) for key in ("product", "fabric", "animation", "lighting", "liquid")
    )
    fields(
        p,
        "type",
        "mass height radius depth profile mesh material color axis velocity omega "
        "drift twist release_height cap label finish bevel",
    )
    fields(
        f,
        "",
        "material color interaction suspension slack stiffness damping rail_mass "
        "mass friction drag wind clearance spread angle quality thickness gravity passes",
    )
    fields(a, "", "duration fps release shutter")
    fields(
        light,
        "",
        "preset movement start end temperature intensity softness fill background edge edge_height",
    )
    fields(liquid, "", "motion fill viscosity radius height resolution")
    fps = count(a.get("fps", 60), 1, 180)
    frames = round(scalar(a, "duration", 3, 0.001, 120) * fps)
    require(frames >= 1, "empty film")
    shots = schedule(data.get("cinematic", {}), frames)
    start = next((s[1] for s in shots if not s[0].startswith("macro_")), 0)
    release = scalar(a, "release", start / fps - 4 / 60, -5, frames / fps)
    lines = []

    def line(*values):
        lines.append(" ".join(str(v) for v in values) + "\n")

    sky, cloth, body, temp, softness, fill = LOOKS[choice(light.get("preset", "luxury_perfume"), LOOKS)]
    kind = choice(p["type"], TYPES)
    for key, allowed in (
        ("mesh", kind == "mesh"),
        ("depth", kind == "box"),
        ("bevel", kind in ("bottle", "cylinder", "jar") and "profile" not in p),
        ("radius", kind not in ("sphere", "mesh") and "profile" not in p),
    ):
        require(allowed or key not in p, f"{key} is not used for this geometry")
    h = scalar(p, "height", 164.4, 10, 2000)
    r = scalar(p, "radius", 0.325 * h, 0.5, 5000)
    r, rings, vertices, faces = geometry(p, folder, h, r, kind)
    mass = scalar(p, "mass", 0.35, 0.005, 100)
    material = choice(p.get("material", "fluted_glass"), SURFACES)
    axis = xyz(p.get("axis", [0.235, 0.91, -0.36]), 10)
    require(axis[1] > 0.1 and axis[1] > 0.35 * math.hypot(*axis), "use a predominantly upright axis")
    mode = choice(f.get("interaction", "two_way"), ("two_way", "free", "kinematic"))
    velocity = xyz(p.get("velocity", [0, 0, 0]), 10000)
    omega = xyz(p.get("omega", [0, 0, 0]), 1800)
    require(
        mode == "free" or not any([velocity[0], velocity[2], *omega]),
        "lateral launch or spin requires free interaction",
    )
    require(mode != "kinematic" or not velocity[1], "kinematic path controls velocity")
    line(
        h,
        r,
        mass,
        scalar(p, "release_height", 0.3382 * h, 0, 3 * h),
        scalar(p, "drift", 2, -h, h),
        math.radians(scalar(p, "twist", 1.49, -45, 45)),
        *axis,
        *velocity,
        *(math.radians(v) for v in omega),
    )
    fabric = choice(f.get("material", "silk"), FABRICS)
    quality = count(f.get("quality", 2), 1, 4)
    line(
        fabric,
        mode,
        quality,
        choice(f.get("suspension", "elastic"), ("elastic", "fixed")),
        scalar(f, "spread", 1, 0.3, 4),
        math.radians(scalar(f, "angle", 0, -360, 360)),
        scalar(f, "gravity", 220, 0, 40000),
        scalar(f, "mass", 0.13, 0.001, 100),
        scalar(f, "friction", 0.28 if mode == "free" else 0, 0, 2),
        scalar(f, "drag", 8.2, 0, 100),
        scalar(f, "clearance", 0.019 * r, 0, 0.25 * r),
        scalar(f, "slack", 0.1764 * h, 0, 3 * h),
        scalar(f, "stiffness", 4.65, 0, 100000),
        scalar(f, "damping", 2.71, 0, 5000),
        scalar(f, "rail_mass", 0.11, 0.001, 100),
        scalar(f, "thickness", 0, 0, 0.2 * r),
        count(f.get("passes", 10), 1, 32),
    )
    wind = f.get("wind", "gentle")
    if isinstance(wind, str):
        wind = {
            "amplitude": {"still": 0, "gentle": 67.2, "gust": 210}[
                choice(wind, ("still", "gentle", "gust"))
            ]
        }
    fields(wind, "", "amplitude frequency decay center radius")
    line(
        scalar(wind, "amplitude", 67.2, 0, 10000),
        scalar(wind, "frequency", 1, 0, 25),
        scalar(wind, "decay", 0.64, 0, 1),
        *xyz(wind.get("center", [0, 0, 0]), 100000),
        scalar(wind, "radius", 0, 0, 100000),
    )
    motion = choice(
        liquid.get("motion", "cinematic" if "glass" in material else "off"),
        ("off", "cinematic", "physical"),
    )
    inner_radius = scalar(liquid, "radius", 0.82 * r, 0.01, r)
    inner_height = scalar(liquid, "height", 0.8 * h, 0.01, h)
    across = count(liquid.get("resolution", 8), 4, 32)
    level = scalar(liquid, "fill", 0.72, 0, 1)
    require(motion == "off" or "glass" in material, "liquid needs a glass surface")
    if motion == "physical" and level:
        pitch = 2 * inner_radius / across
        require(
            1 <= pitch <= min(inner_height, 1000),
            "adjust liquid resolution or radius for a 1..height mm pitch",
        )
    line(motion, level, scalar(liquid, "viscosity", 0.15, 0, 1), inner_radius, inner_height, across)
    finish = p.get("finish", {})
    fields(finish, "", "ior grooves depth wall variation roughness wear absorption")
    cap = scalar(p, "cap", 0.826 if kind == "bottle" else (0.82 if kind == "jar" else 1), 0, 1)
    line(
        material,
        *color(p.get("color", body)),
        *color(f.get("color", cloth)),
        cap,
        scalar(finish, "ior", 1.52, 1, 2.6),
        count(finish.get("grooves", 144 if material == "fluted_glass" else 0), 0, 4096),
        scalar(finish, "depth", 0.85, 0, 1),
        scalar(finish, "wall", 0.056 * r, 0.01, r),
        scalar(finish, "variation", 0.35, 0, 1),
        scalar(finish, "roughness", 0.18, 0, 1),
        scalar(finish, "wear", 0.025, 0, 1),
        *color(finish.get("absorption", "#146bd9")),
    )
    label = p.get("label", {})
    if isinstance(label, str):
        label = {"file": label}
    fields(
        label,
        "",
        "file width height center angle thickness emboss foil varnish stock direct planar resolution",
    )
    require(not label or isinstance(label.get("file"), str) and label["file"], "expected label file")
    width = scalar(label, "width", r * 1.44, 0.1, 6 * r)
    height = scalar(label, "height", 0.219 * h, 0.1, h)
    path = folder / label["file"] if label else None
    w, rows, rgba = assets.label(path, width / height, count(label.get("resolution", 3072), 64, 4096))
    line(
        width,
        height,
        scalar(label, "center", 0.226 * h, 0, h),
        math.radians(scalar(label, "angle", 0, -360, 360)),
        scalar(label, "thickness", 0.12, 0, 4),
        scalar(label, "emboss", 0, -1, 1),
        scalar(label, "varnish", 0, 0, 1),
        choice(label.get("foil", "none"), ("none", "gold", "silver")),
        *color(label.get("stock", "#e5d9c5")),
        flag(label.get("direct", False)),
        flag(label.get("planar", kind == "box")),
        w,
        rows,
    )
    line(
        *color(light.get("background", sky)),
        choice(light.get("movement", "orbital"), ("fixed", "orbital", "sweep", "camera", "backlight")),
        math.radians(scalar(light, "start", -52, -720, 720)),
        math.radians(scalar(light, "end", 57, -720, 720)),
        scalar(light, "temperature", temp, 1800, 12000),
        scalar(light, "intensity", 1, 0, 10),
        scalar(light, "softness", softness, 0, 1),
        scalar(light, "fill", fill, 0, 1),
        flag(light.get("edge", True)),
        scalar(light, "edge_height", 0.078 * h, -4 * h, 4 * h),
        scalar(a, "shutter", 0.4, 0, 1),
        flag(data.get("cinematic", {}).get("protect_label", False)),
    )
    line(len(shots))
    for shot in shots:
        line(*shot)
    line(len(rings), len(vertices), len(faces))
    for row in rings + vertices + faces:
        line(*row)
    return Recipe(
        fps, frames, release, shots, mass, quality, h, cap, mode, "".join(lines).encode() + rgba
    )
