"""Editable, axisymmetric bottles from an upright studio photograph.

Use a single coordinate system for the cap, wall and meniscus. Only the
external contour and colour transitions are evidence. Neither a wall gauge
nor a refractive index can be recovered from that evidence.
"""

import math
import struct
from statistics import median

from create import Scene, orbit
from model import fields, name, number, require, tokens
from vision import review


def _rgb(rows):
    return [median(c) for c in zip(*rows)]


def _observations(ref, guides):
    """Interior scanlines avoid edge highlights. Coordinates run down the image."""
    spans = list(ref.rows())[::-1]
    n = len(spans)
    require(n >= 48, "bottle too small: supply at least 48 rows of product")
    widths = [b - a + 1 for a, b in spans]
    require(median(widths) >= 10, "bottle too narrow")
    lines = []
    for i, (a, b) in enumerate(spans):
        start = ((ref.box[1] + i) * ref.w + a + widths[i] // 4) * 3
        end = start + 3 * max(1, widths[i] // 2)
        lines.append([median(ref.rgb[start + k:end:3]) for k in range(3)])

    # A reflection on a polished table can join the silhouette to the
    # bottom edge. Look for a bright, *local* glass base before the reflection.
    if ref.box[3] == ref.h - 1:
        band = max(2, n // 40)
        def valley(i):
            before = _rgb(lines[i - band:i - band // 2])
            after = _rgb(lines[i + band // 2:i + band])
            return min(math.dist(lines[i], c) for c in (before, after))
        end = max(range(3 * n // 5, n - band), key=valley)
        require(valley(end) >= 18, "cropped bottle: include the entire base")
        n = end + 1
        lines, widths = lines[:n], widths[:n]
    require(n >= 48, "bottle too small after excluding reflection")
    require(ref.box[1] and ref.box[0] and ref.box[2] < ref.w - 1, "cropped bottle")

    window = max(2, n // 70)
    if guides is not None:
        require(isinstance(guides, list) and len(guides) == 2 and all(type(k) is int for k in guides),
                "expected two integer guide rows from the top of the image")
        require(all(0 <= y < ref.source_height for y in guides), "guides outside the source image")
        # A reference samples every nth pixel starting at the top-left.
        # Choose its nearest row; never interpret source pixels as grid indices.
        step = ref.sample_step
        cap, line = (min(ref.h - 1, (y + step // 2) // step) - ref.box[1] for y in guides)
        require(2 <= cap < n // 2, "place the cap edge inside the upper half of the bottle")
        require(cap + 2 <= line < n - 2, "place the liquid line below the cap and above the glass base")
        stop = min(n, line + 4 * window)
        cap_rgb = _rgb(lines[min(window, cap - 1):cap])
        fill_rgb = _rgb(lines[min(line + window, stop - 1):stop])
        return widths, cap, line, cap_rgb, fill_rgb

    # A stopper seen through the neck can look like a longer cap. Follow
    # left-to-right bands over time in y, including their highlights. A
    # single median colour per row would mix wood and reflected glass.
    radius = max(2, n // 90)
    columns = []
    for i, (a, b) in enumerate(spans[:n // 3 + radius]):
        def sample(k):
            x = a + (b - a) * k // 16
            j = 3 * ((ref.box[1] + i) * ref.w + x)
            return ref.rgb[j:j + 3]
        columns.append([sample(k) for k in range(1, 16)])

    def joint(i):
        before = zip(*columns[i - radius:i])
        after = zip(*columns[i:i + radius])
        contrast = median(math.dist(_rgb(a), _rgb(b)) for a, b in zip(before, after))
        # Prefer the earlier of two comparable transitions (top of the
        # transparent neck rather than the unseen end of a cork).
        return contrast / (1 + 2 * i / n)

    first = max(radius, math.ceil(n * .025))
    cap = max(range(first, n // 3), key=joint)
    require(joint(cap) > 30, "no distinct cap boundary: try a clearer front photograph")

    # Prefer a change that persists in the liquid, not a bright line on the
    # neck. Suppress transitions between two similar shades of neutral grey.
    def level(i):
        above = _rgb(lines[i - 2 * window:i])
        below = _rgb(lines[i:i + 2 * window])
        bulk = _rgb(lines[i + 2 * window:i + 5 * window])
        difference = [a - b for a, b in zip(above, below)]
        chroma = max(difference) - min(difference)
        return chroma + .25 * math.dist(above, below) - .4 * math.dist(below, bulk)

    first = max(cap + 3 * window, n // 5)
    require(first < n - 6 * window, "not enough visible glass below the cap")
    line = max(range(first, n - 6 * window), key=level)
    require(level(line) >= 14, "no clear liquid level: need a visible fill line")
    return widths, cap, line, _rgb(lines[min(window, cap - 1):cap]), _rgb(lines[line + window:line + 4 * window])


def _radius(wall, y):
    for (r, a), (s, b) in zip(wall, wall[1:]):
        if a <= y <= b and a < b:
            return r + (s - r) * (y - a) / (b - a)
    raise ValueError("level outside the vessel")


def _curved(profile, request):
    """Use the worker's tessellation, preserving recipe precision at unchanged knots."""
    require(request is not None, "a smooth bottle needs the Studio geometry worker")
    args = [number(v) for pair in profile for v in pair]
    values = request(tokens(["lathe-curve", len(profile), *args]))
    require(len(values) >= 4 and not len(values) % 2, "incomplete lathe curve")
    knots = {struct.pack("<ff", *p): p for p in profile}
    points = zip(map(float, values[::2]), map(float, values[1::2]))
    return [knots.get(struct.pack("<ff", *point), point) for point in points]


def _liquid(shell, y, cap_base=None, facet=1):
    """Clip the inner polyline, keeping every breakpoint and a radial clearance."""
    peak = max(p[1] for p in shell)
    last = max(i for i, p in enumerate(shell) if p[1] == peak)
    wall = shell[last:][::-1]
    require(len(wall) >= 2 and all(a[1] < b[1] for a, b in zip(wall, wall[1:])),
            "expected a hollow lathe with a descending inside wall")
    gap = min(.2, min(p[0] for p in wall) * .025)
    bottom = wall[0][1] + gap
    require(bottom + gap < y < peak - gap, "liquid would leave the glass")
    if cap_base is not None:
        require(y < cap_base - gap, "liquid would reach the cap")
    levels = [bottom, *(h for _, h in wall if bottom + 1e-4 < h < y - 1e-4), y]
    def inside(h):
        r = _radius(wall, h)
        # Different polygon counts can put a fill vertex opposite a flat
        # face of the shell. In that case also respect the inscribed circle.
        return min(r - gap, r * facet - gap/2)
    return [[inside(h), h] for h in levels]


def _profile(rows, scale, seat):
    # A highlight may hide one rim for a few scanlines, while a speck of
    # dust can double the apparent width. Do not spin either into a ring.
    steps = min(len(rows), 96)
    radius = []
    for i in range(steps):
        band = rows[i * len(rows) // steps:(i + 1) * len(rows) // steps]
        radius.append(median(band) * scale / 2)
    clean = [median(radius[max(0, i-2):i+3]) for i in range(steps)]
    clean[0] = min(clean[0], radius[0])
    clean[-1] = min(clean[-1], radius[-1])

    # Merge contiguous, nearly vertical regions into a single generator.
    # Preserve corners and short shoulders; a smooth cubic can overshoot.
    tolerance = max(scale, .023 * median(clean))
    first = 0
    while first < steps:
        end = first + 1
        low = high = clean[first]
        while end < steps and max(high, clean[end]) - min(low, clean[end]) <= 2*tolerance:
            high, low = max(high, clean[end]), min(low, clean[end])
            end += 1
        if end - first >= 5:
            clean[first:end] = [median(clean[first:end])] * (end - first)
        first = end
    # Simplify the remaining polyline within one pixel of radial error.
    keep = {0, steps - 1}
    def split(a, b):
        if b - a <= 1:
            return
        def deviation(i):
            expected = clean[a] + (clean[b] - clean[a]) * (i - a) / (b - a)
            return abs(clean[i] - expected)
        i = max(range(a+1, b), key=deviation)
        if deviation(i) > scale:
            keep.add(i)
            split(a, i)
            split(i, b)
    split(0, steps - 1)
    return [[clean[i], i / (steps - 1) * seat] for i in sorted(keep)]


def build_bottle(ref, height, guides=None):
    """Construct a candidate without replacing an open worker scene."""
    number(height, 1, 2000)
    widths, cap, line, cap_rgb, fill_rgb = _observations(ref, guides)
    n = len(widths)
    scale = height / n
    seat = (n - cap) * scale
    level = (n - line) * scale
    radius = median(widths[:cap]) * scale / 2
    # Piecewise linear walls: no spline overshoot into the liquid insert.
    outside = _profile(widths[cap:][::-1], scale, seat)
    radii = [r for r, _ in outside]
    gauge = min(.018 * height, min(radii) * .20, max(radii) * .08)
    base = 1.6 * gauge
    inside = [[_radius(outside, base) - gauge, base]]
    inside.extend([r - gauge, h] for r, h in outside if h > base + 1e-4)
    shell = outside + inside[::-1]
    require(radius > inside[-1][0], "cap does not meet the neck; check the silhouette")
    fill = _liquid(shell, level)
    scene = Scene(eye=[0, height / 2, 10 * height], target=[0, height / 2, 0],
                  fov=math.degrees(2 * math.atan(.06)))
    scene.material("glass", "opticalGlass")
    scene.material("lid", color=[max(.003, (c / 255) ** 2.2) for c in cap_rgb],
                   rough=.24, metal=.45, coat=.2)
    # Treat measured chroma as a tint, not as the physical transmission.
    tint = [.12 + .88 * (c + 1) / (max(fill_rgb) + 1) for c in fill_rgb]
    scene.material("liquid", color=tint, ior=1.34, rough=0, metal=0)
    scene.group("bottle")
    scene.part("bottle_shell", "lathe", "glass", parent="bottle", profile=shell, sides=96)
    scene.part("bottle_fill", "lathe", "liquid", parent="bottle", profile=fill, sides=96)
    scene.part("bottle_cap", "cylinder", "lid", parent="bottle", sides=96,
               pos=[0, (height + seat) / 2, 0], height=height - seat, radius=radius,
               bevel=min(.4 * gauge, .08 * (height - seat), (radius - inside[-1][0]) / 2))
    top = ref.box[1]
    report = dict(
        selected=dict(mode="bottle"),
        observed=dict(image_height=ref.h, top=top, cap_end=top + cap, liquid_line=top + line,
                      bottom=top + n - 1, cap_rgb=cap_rgb, liquid_rgb=fill_rgb),
        assumed=dict(symmetry="revolution", height_mm=height, radial_wall_mm=gauge,
                     base_mm=base, glass_ior=1.515, liquid_ior=1.34,
                     finish="tinted glass insert and coated cylindrical cap"),
        seat_mm=seat, level_mm=level,
    )
    if guides is not None:
        report["sampled"] = {k: report["observed"].pop(k) for k in ("cap_end", "liquid_line")}
        report["supplied"] = dict(cap_end=guides[0], liquid_line=guides[1])
        report["source_height"] = ref.source_height
        if ref.method != "alpha":
            report["edge_threshold"] = ref.threshold
        report["selected"]["assisted"] = True
    return scene.data, report


def fit_bottle(session, ref, height, guides=None):
    data, report = build_bottle(ref, height, guides)
    session.update(data)
    return data, {**review(session, ref), **report}


def adjust(data, change, *, request=None):
    """One copy-on-write operation. Never change sibling parts or the input document."""
    from cli import edit

    fields(change, "", "bottle cap_scale cap_mm level_mm level_delta_mm turn")
    keys = set(change) - {"bottle"}
    require(len(keys) == 1, "choose one adjustment")
    if "turn" in keys:
        require("bottle" not in change, "turn changes only the camera")
        require(isinstance(data.get("camera"), dict), "expected an explicit camera")
        camera = orbit(data["camera"], degrees=number(change["turn"], -360, 360), keys=2)[-1]
        return edit(data, {"camera.eye": camera["eye"]})
    group = name(change.get("bottle", "bottle"))
    parts = data.get("parts", {})
    def part(suffix, shape):
        node = parts.get(group + "_" + suffix, {})
        require(node.get("shape") == shape and node.get("parent") == group
                and not {"motion", "rot", "repeat", "mirror"} & node.keys(),
                "expected a static upright " + suffix)
        return node
    if keys & {"cap_scale", "cap_mm"}:
        cap = part("cap", "cylinder")
        if "cap_mm" in keys:
            h = number(change["cap_mm"], .01 * cap["height"], 10 * cap["height"])
        else:
            h = cap["height"] * number(change["cap_scale"], .01, 10)
        require(h > 2 * cap.get("bevel", 0), "cap too short for bevel")
        x, y, z = cap.get("pos", [0, 0, 0])
        node = dict(cap, height=h, pos=[x, y + (h - cap["height"]) / 2, z])
        return edit(data, {"parts." + group + "_cap": node})
    shell, fill = part("shell", "lathe"), part("fill", "lathe")
    require(all(k.get("pos", [0, 0, 0]) == [0, 0, 0] for k in (shell, fill)),
            "expected concentric shell and fill")
    if "level_delta_mm" in change:
        y = max(point[1] for point in fill["profile"]) + number(change["level_delta_mm"])
    else:
        y = number(change["level_mm"])
    # The native perfume's stopper descends into the neck. Checking the
    # inner wall alone allows liquid inside that solid, below the rim.
    cap_base = None
    if group + "_cap" in parts:
        cap = part("cap", "cylinder")
        cap_base = cap.get("pos", [0, 0, 0])[1] - cap["height"] / 2
    require(not shell.get("closed") and not fill.get("closed"), "expected a bottle with a solid base")
    sides = shell.get("sides", 128 if shell.get("smooth") else 48)
    fill_sides = fill.get("sides", 48)  # the new fill always uses straight segments
    facet = math.cos(math.pi / sides) if sides % fill_sides else 1
    wall = _curved(shell["profile"], request) if shell.get("smooth") else shell["profile"]
    profile = _liquid(wall, y, cap_base, facet)
    return edit(data, {"parts." + group + "_fill": dict(fill, profile=profile, smooth=False)})
