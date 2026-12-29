"""Opt-in scale and motion tools. Generate ordinary, editable millimetre scenes."""

import math
import random
import re


def _valid(ok, message):
    if not ok:
        raise ValueError(message)


def _finite(vec):
    return (
        isinstance(vec, (tuple, list))
        and len(vec) == 3
        and all(type(x) in (float, int) and math.isfinite(x) for x in vec)
    )


def projected_sides(center, radius, cameras, width, error=0.4, maximum=96):
    """Quantize circular detail once over a list of shots. No per-frame LOD switches.

    Use the closest edge of the bounding sphere as a conservative depth for a
    front-facing circle. This is a screen-space heuristic, not a visibility cull.
    """
    _valid(_finite(center) and math.isfinite(radius) and radius > 0, "invalid bounding sphere")
    _valid(
        type(width) is int
        and 1 <= width <= 8192
        and math.isfinite(error)
        and error > 0
        and type(maximum) is int
        and 6 <= maximum <= 4096,
        "invalid detail budget",
    )
    levels = 0
    for camera in cameras:
        eye, target, fov = camera["eye"], camera["target"], camera["fov"]
        _valid(_finite(eye) and _finite(target) and 1 <= fov <= 150, "invalid camera")
        axis = [b - a for a, b in zip(eye, target)]
        length = math.hypot(*axis)
        _valid(length > 0, "empty camera direction")
        depth = sum((a - b) * c for a, b, c in zip(center, eye, axis)) / length - radius
        if depth <= 0:
            levels = maximum
            continue
        pixels = radius * width / (2 * depth * math.tan(math.radians(fov) / 2))
        # Radius of the segment left out by an n-sided regular polygon.
        angle = math.acos(max(-1, 1 - error / pixels))
        levels = max(levels, math.ceil(math.pi / angle) if angle else maximum)
    _valid(levels > 0, "provide at least one camera")
    n = 6
    while n < levels:
        n *= 2
    return min(maximum, n)


def _publish(scene, parts, prefix):
    _valid(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", prefix), "invalid prefix")
    _valid(not scene.parts.keys() & parts.keys(), "duplicate part")
    _valid(
        all(
            "material" not in item or item["material"] in scene.materials for item in parts.values()
        ),
        "undefined material",
    )
    scene.parts.update(parts)
    scene.data["instancing"] = "always"


def landscape(
    scene,
    prefix,
    centers,
    materials,
    *,
    kind="pine",
    seed=7,
    width=None,
    error=0.4,
    cameras=None,
    height=180,
):
    """Scatter pine or tower families, sharing shapes across repeatable size classes.

    No automatic reduction unless width is supplied. To lock LOD across a moving
    shot, pass its camera samples up front. Centers are ground positions in mm.
    """
    _valid(kind in ("pine", "tower") and len(materials) >= 2, "expected bark/wall plus finishes")
    _valid(1 <= height <= 1000000, "invalid height")
    cameras = tuple(cameras) if cameras is not None else (scene.data["camera"],)
    rng, parts, levels = random.Random(seed), {}, {}
    for i, base in enumerate(centers):
        _valid(_finite(base), "invalid center")
        name = f"{prefix}{i}"
        tier = rng.randrange(6)
        h = height * (0.72 + 0.096 * tier)
        foliage = rng.choice(materials[1:])
        center = [base[0], base[1] + h * 0.5, base[2]]
        sides = (
            projected_sides(center, h * 0.54, cameras, width, error) if width is not None else 96
        )
        levels[sides] = levels.get(sides, 0) + 1
        parts[name] = dict(pos=list(base), rot=[0, rng.randrange(360) if kind == "pine" else 0, 0])
        if kind == "pine":
            parts[name + "_wood"] = dict(
                parent=name,
                shape="cylinder",
                material=materials[0],
                pos=[0, 0.45 * h, 0],
                radius=0.021 * h,
                height=0.9 * h,
                sides=max(6, sides // 3),
            )
            # Both silhouettes and normals change along the reaches of each bough.
            layers = 12
            profile = [[0.018 * h, 0.2 * h]]
            for j in range(layers):
                t = j / layers
                y = (0.2 + 0.78 * t) * h
                rad = h * (0.018 + 0.154 * (1 - t)) * (1 + 0.055 * math.cos(4 * j + tier))
                profile.extend([[rad, y + 0.006 * h], [0.6 * rad, y + 0.06 * h]])
            profile.append([0.001 * h, h])
            parts[name + "_crown"] = dict(
                parent=name, shape="lathe", material=foliage, profile=profile, sides=sides
            )
        else:
            w = height * (0.175 + 0.025 * (tier % 3))
            parts[name + "_walls"] = dict(
                parent=name,
                shape="box",
                material=materials[0],
                size=[w, h, 0.87 * w],
                pos=[0, h / 2, 0],
                corner=w * 0.04,
                bevel=w * 0.013,
                sides=max(2, sides // 6),
            )
            parts[name + "_spire"] = dict(
                parent=name,
                shape="box",
                material=foliage,
                size=[w * 0.8, 0.1 * h, 0.72 * w],
                pos=[0, 1.05 * h, 0],
            )
            if sides >= 12:
                parts[name + "_floors"] = dict(
                    parent=name,
                    shape="box",
                    material=foliage,
                    size=[w * 1.04, 0.011 * h, 0.92 * w],
                    pos=[0, 0.045 * h, 0],
                    repeat=dict(count=16, step=[0, 0.062 * h, 0]),
                )
    _valid(parts, "empty landscape")
    _publish(scene, parts, prefix)
    return levels


def drift(
    scene,
    bodies,
    *,
    seconds=1,
    fps=24,
    gravity=(0, -9810, 0),
    wind=(0, 0, 0),
    drag=0,
    floor=None,
    restitution=0.25,
):
    """Bake independent tracers or unparented groups. Positions and velocities in mm and mm/s.

    Integrate v' = gravity + drag*(wind - v) analytically; split at floor
    impacts. Tracers do not collide with each other. Return contacts per id.
    """
    _valid(
        len(bodies)
        and 0 < seconds <= 3600
        and type(fps) is int
        and 1 <= fps <= 240
        and 0 <= drag <= 1000
        and 0 <= restitution <= 1
        and _finite(gravity)
        and _finite(wind)
        and (floor is None or math.isfinite(floor)),
        "invalid trajectory",
    )
    frames = math.ceil(seconds * fps)
    _valid(seconds / frames >= 0.001, "step too small")
    dt = seconds / frames

    def step(p, v, t):
        # Stable at zero drag, including constant acceleration.
        if drag * t < 1e-4:
            second = t * t * (0.5 - drag * t / 6 + (drag * t) ** 2 / 24)
            first = t - drag * second
        else:
            first = -math.expm1(-drag * t) / drag
            second = (t - first) / drag
        a = [g + drag * (u - speed) for g, u, speed in zip(gravity, wind, v)]
        return (
            [x + t * y + second * z for x, y, z in zip(p, v, a)],
            [y + first * z for y, z in zip(v, a)],
        )

    baked, contacts = {}, {}
    for name, velocity in bodies.items():
        node = scene.parts[name]
        p, v = node.get("pos", [0, 0, 0]), velocity
        _valid(
            not {"repeat", "mirror", "motion", "parent"} & node.keys()
            and _finite(p)
            and _finite(v),
            "use single, unparented tracers with finite velocities",
        )
        radius = node["radius"] if node.get("shape") == "sphere" else 0
        level = floor + radius if floor is not None else -math.inf
        _valid(p[1] >= level, "tracer starts below floor")
        hits, keys = 0, []
        for j in range(frames + 1):
            keys.append(dict(time=j * dt, pos=list(p), rot=list(node.get("rot", [0, 0, 0]))))
            if j == frames:
                break
            left = dt
            for _ in range(12):
                q, w = step(p, v, left)
                if q[1] >= level:
                    p, v = q, w
                    break
                if p[1] <= level and abs(v[1]) <= 1e-6:
                    p, v = q, w
                    p[1], v[1] = level, 0
                    break
                lo, hi = 0.0, left
                for _ in range(32):
                    mid = (lo + hi) * 0.5
                    if step(p, v, mid)[0][1] >= level:
                        lo = mid
                    else:
                        hi = mid
                p, v = step(p, v, hi)
                p[1], v[1] = level, -v[1] * restitution
                hits += 1
                left -= hi
            else:
                # Vanishing bounces settle. Horizontal motion must continue.
                p, v = step(p, v, left)
                p[1], v[1] = level, 0
        baked[name], contacts[name] = keys, hits
    for name, keys in baked.items():
        for attr in ("pos", "rot"):
            scene.parts[name].pop(attr, None)
        scene.parts[name]["motion"] = keys
    return contacts
