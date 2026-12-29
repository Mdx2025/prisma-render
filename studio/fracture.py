"""Planar breakable solids. Bake a convex Voronoi panel into editable 3D parts.

Motion is constrained to XY, with free in-plane rotation. This is a discrete
rigid-body integrator for a thin panel, not a general mesh fracture solver.
"""

from math import ceil, cos, degrees, hypot, isfinite, sin
from random import Random
import re


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _add(a, b, weight):
    return a[0] + b[0] * weight, a[1] + b[1] * weight


def _clip(points, centre, other):
    """Sutherland-Hodgman clip against the (centre, other) bisector."""
    n = _sub(other, centre)
    d = (_dot(other, other) - _dot(centre, centre)) * 0.5
    result = []
    a = points[-1]
    sa = _dot(a, n) - d
    for b in points:
        sb = _dot(b, n) - d
        if sa * sb < 0:
            result.append(_add(a, _sub(b, a), sa / (sa - sb)))
        if sb <= 0:
            result.append(b)
        a, sa = b, sb
    return result


def _mass(points):
    twice = x = y = moment = 0.0
    for a, b in zip(points[-1:] + points[:-1], points):
        w = _cross(a, b)
        twice += w
        x += w * (a[0] + b[0])
        y += w * (a[1] + b[1])
        moment += w * (_dot(a, a) + _dot(a, b) + _dot(b, b))
    if twice < 0.001:
        raise ValueError("degenerate shard")
    p = x / (3 * twice), y / (3 * twice)
    return p, twice / 2, moment / 12 - twice / 2 * _dot(p, p)


class _Body:
    def __init__(self, poly, scale, strike, impulse, rng):
        self.p, area, inertia = _mass(poly)
        if inertia <= 0 or any(hypot(*_sub(p, poly[i - 1])) < 0.001 for i, p in enumerate(poly)):
            raise ValueError("degenerate shard; change the seed")
        self.outline = [[(x - self.p[0]) * scale, (y - self.p[1]) * scale] for x, y in poly]
        self.mass = area * scale**2
        self.inv = 1 / self.mass
        self.spin_inv = 1 / (inertia * scale**4)
        self.radius = max(hypot(*p) for p in self.outline)
        d = _sub(self.p, strike)
        k = impulse / max(self.radius, hypot(*d))
        self.v = d[0] * k, d[1] * k + 0.6 * impulse
        self.w = rng.uniform(-0.4, 0.4) * impulse / self.radius
        self.angle = 0.0
        self.keys = []

    def points(self):
        c, s = cos(self.angle), sin(self.angle)
        return [(self.p[0] + c * x - s * y, self.p[1] + c * y + s * x) for x, y in self.outline]

    def speed(self, contact, axis):
        return _dot(self.v, axis) + self.w * _cross(_sub(contact, self.p), axis)

    def inverse(self, contact, axis):
        return self.inv + self.spin_inv * _cross(_sub(contact, self.p), axis) ** 2

    def impulse(self, contact, axis, j):
        self.v = _add(self.v, axis, self.inv * j)
        self.w += self.spin_inv * j * _cross(_sub(contact, self.p), axis)


def _contact(a, b):
    """SAT: shallowest face penetration and the opposite support point."""
    if hypot(*_sub(a.p, b.p)) > a.radius + b.radius:
        return None
    left, right = a.points(), b.points()
    best = None
    for sign, one, two in ((1, left, right), (-1, right, left)):
        for i, end in enumerate(one):
            dx, dy = _sub(end, one[i - 1])
            n = dy, -dx
            p = min(two, key=lambda v: _dot(n, v))
            depth = -_dot(n, _sub(p, end))
            if depth <= 0:
                return None
            size = hypot(dx, dy)
            if best is None or depth / size < best[0]:
                best = depth / size, p, (sign * n[0] / size, sign * n[1] / size)
    return best


def _resolve(a, b, hit, restitution, friction):
    """Normal impulse plus tangential Coulomb friction. None denotes the floor."""
    depth, contact, n = hit
    relative = b.speed(contact, n) - (a.speed(contact, n) if a else 0.0)
    if relative < 0:
        normal = 0
        for axis in (n, (-n[1], n[0])):
            v = b.speed(contact, axis) - (a.speed(contact, axis) if a else 0.0)
            mass = b.inverse(contact, axis) + (a.inverse(contact, axis) if a else 0.0)
            if axis == n:
                normal = j = -v * (1 + (restitution if v < -25 else 0)) / mass
            else:
                j = max(-normal * friction, min(normal * friction, -v / mass))
            if a:
                a.impulse(contact, axis, -j)
            b.impulse(contact, axis, j)
    share = a.inv / (a.inv + b.inv) if a else 0
    if a:
        a.p = _add(a.p, n, -depth * share)
    b.p = _add(b.p, n, depth * (1 - share))


def shatter(
    scene,
    prefix,
    material,
    *,
    width=160,
    height=100,
    thickness=4,
    cells=14,
    centre=(0, 90, 0),
    strike=(0, 80),
    seed=11,
    impulse=420,
    gap=0.002,
    floor=0,
    gravity=9810,
    restitution=0.36,
    friction=0.3,
    seconds=0.75,
    fps=32,
):
    """Split one thin panel at t=0 and bake a bounded planar collision study.

    Dimensions are mm, initial impulse is a radial speed in mm/s, gravity is
    mm/s². Gap shrinks each cell by a fraction about its own centroid.
    """
    if not (
        isinstance(prefix, str)
        and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,39}", prefix)
        and material in scene.materials
        and type(cells) is int
        and 2 <= cells <= 48
        and type(seed) is int
        and type(fps) is int
        and 1 <= fps <= 120
        and len(centre) == 3
        and len(strike) == 2
    ):
        raise ValueError("invalid panel")
    values = (
        *centre,
        *strike,
        width,
        height,
        thickness,
        impulse,
        gap,
        floor,
        gravity,
        restitution,
        friction,
        seconds,
    )
    if not (
        all(type(v) in (float, int) and isfinite(v) and abs(v) <= 100000 for v in values)
        and 5 <= width <= 5000
        and 5 <= height <= 5000
        and 0.1 <= thickness <= 500
        and 0 <= gap < 0.2
        and 0 <= restitution <= 1
        and 0 <= friction <= 1
        and gravity >= 0
        and 0 <= impulse <= 5000
        and centre[1] - 0.5 * height >= floor
        and 1 <= round(seconds * fps) <= 127
    ):
        raise ValueError("invalid fracture parameters")
    rng = Random(seed)
    x, y, z = centre
    x0, y0, x1, y1 = x - width / 2, y - height / 2, x + width / 2, y + height / 2
    sites = [(rng.uniform(x0, x1), rng.uniform(y0, y1)) for _ in range(cells)]
    bodies = []
    for site in sites:
        poly = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for neighbour in sites:
            if site != neighbour:
                poly = _clip(poly, site, neighbour)
        bodies.append(_Body(poly, 1 - gap, strike, impulse, rng))
    frames = round(seconds * fps)
    steps = max(
        ceil(240 / fps),
        ceil((2 * impulse + gravity * frames / fps) / (fps * min(b.radius for b in bodies))),
    )
    if steps * frames * cells**2 > 4_000_000:
        raise ValueError("fracture work budget exceeded")
    dt = 1 / (fps * steps)
    hits = 0
    for i in range(frames + 1):
        for b in bodies:
            b.keys.append(dict(time=i / fps, pos=[*b.p, z], rot=[-90, 0, degrees(b.angle)]))
        if i == frames:
            break
        for _ in range(steps):
            for b in bodies:
                b.v = b.v[0], b.v[1] - gravity * dt
                b.p = _add(b.p, b.v, dt)
                b.angle += dt * b.w
            for _ in range(3):
                for j, b in enumerate(bodies):
                    for a in bodies[:j]:
                        hit = _contact(a, b)
                        if hit:
                            _resolve(a, b, hit, restitution, friction)
                            hits += 1
                # A later pair can push an already solved body below the floor.
                # Always finish a complete sweep against the static boundary.
                for b in bodies:
                    p = min(b.points(), key=lambda q: q[1])
                    if p[1] < floor:
                        _resolve(None, b, (floor - p[1], p, (0, 1)), restitution, friction)
    parts = {
        prefix + str(i): dict(
            shape="extrude", material=material, outline=b.outline, height=thickness, motion=b.keys
        )
        for i, b in enumerate(bodies)
    }
    if parts.keys() & scene.parts.keys():
        raise ValueError("duplicate part")
    scene.parts.update(parts)
    return dict(
        cells=cells,
        contact_steps=hits,
        area_mm2=sum(b.mass for b in bodies),
        frames=frames,
        substeps=steps,
    )
