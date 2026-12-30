"""First-hit review and silhouette-based modelling. No generated pixels in the mesh."""

from collections import Counter
from hashlib import sha256
import math
from pathlib import Path
import re
import struct
from statistics import median
import zlib

from model import require, tokens, number


def coverage(session, width=192, side=False, fov=None, top=False, *, height=None):
    rows = width if height is None else height
    require(type(rows) is int and 1 <= rows <= 1024, "invalid mask height")
    c = session.model.camera
    if top:
        x, y, z, a, b, d = c[:6]
        distance = math.dist(c[:3], c[3:6])
        # Tiny tilt fixes the azimuth of the otherwise singular +Y camera.
        c = [a, b + distance, d + distance * 1e-4, *c[3:]]
    elif side:
        x, y, z, a, b, d = c[:6]
        c = [a + z - d, y, d - x + a, *c[3:]]
    gate = [] if rows == width else ["rect", rows]
    raw = session.request(tokens([*gate, "coverage", width, *c[:6], c[9] if fov is None else fov]))
    names = session.model.names()
    size = 2 if len(names) < 65536 else 4
    require(isinstance(raw, bytes) and len(raw) == width * rows * size, "invalid coverage buffer")
    ids = memoryview(raw).cast("H" if size == 2 else "I")
    counts = Counter(ids)
    by_name = {key: counts[i + 1] for i, key in enumerate(names)}
    mask = bytearray(int(x != 0) for x in ids)
    edges = (
        sum(mask[:width])
        + sum(mask[-width:])
        + sum(mask[width:-width:width])
        + sum(mask[2 * width - 1 : -width : width])
    )
    if rows == 1 or width == 1:
        edges = sum(mask)
    return mask, dict(
        width=width,
        **({} if height is None else dict(height=height)),
        visible_pixels=sum(mask),
        border_pixels=edges,
        first_hits=by_name,
        hidden=[k for k, v in by_name.items() if not v],
        mask_sha256=sha256(mask).hexdigest(),
    )


def bounds(mask, w, h):
    rows = [i for i in range(h) if any(mask[i * w : i * w + w])]
    if not rows:
        return None
    left = min(mask.index(1, y * w, y * w + w) % w for y in rows)
    right = max(mask.rindex(1, y * w, y * w + w) % w for y in rows)
    return left, rows[0], right, rows[-1]


def normalize(mask, w, h, side=160):
    box = bounds(mask, w, h)
    out = bytearray(side * side)
    if box is None:
        return out
    x0, y0, x1, y1 = box
    scale = max(x1 - x0 + 1, y1 - y0 + 1) / side
    xs = [math.floor((x + 0.5 - side / 2) * scale + (x0 + x1 + 1) / 2) for x in range(side)]
    for y in range(side):
        yy = math.floor((y + 0.5 - side / 2) * scale + (y0 + y1 + 1) / 2)
        if y0 <= yy <= y1:
            for x, xx in enumerate(xs):
                if x0 <= xx <= x1:
                    out[y * side + x] = mask[yy * w + xx]
    return out


def iou(a, b):
    require(len(a) == len(b), "mask sizes differ")
    common = sum(x & y for x, y in zip(a, b))
    return common / max(1, sum(a) + sum(b) - common)


def pixels(path, limit=32 << 20):
    if isinstance(path, bytes):
        data = path
    else:
        with Path(path).open("rb") as f:
            data = f.read(limit + 1)
    require(len(data) <= limit, "image exceeds byte budget")
    match = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255(?:\r\n|\s)", data)
    if match:
        w, h = map(int, match.groups())
        ch, raw = 3, data[match.end() :]
    elif data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 33:
        from gltf_import import decode_image_bytes

        pos = 8
        header = False
        while pos < len(data):
            require(pos + 12 <= len(data), "short PNG chunk")
            length, tag = struct.unpack_from(">I4s", data, pos)
            end = pos + 8 + length
            require(end + 4 <= len(data), "truncated PNG chunk")
            require(
                zlib.crc32(data[pos + 4 : end]) == struct.unpack_from(">I", data, end)[0],
                "PNG checksum mismatch",
            )
            if tag == b"IHDR":
                require(not header and pos == 8 and length == 13, "invalid PNG header")
                header = True
            pos = end + 4
            if tag == b"IEND":
                break
        require(header and tag == b"IEND" and pos == len(data), "incomplete PNG")
        w, h = struct.unpack_from(">II", data, 16)
        require(1 <= w * h <= 4096**2, "PNG exceeds pixel budget")
        try:
            w, h, ch, _, raw, encoded = decode_image_bytes(data)
        except (zlib.error, struct.error, IndexError) as e:
            raise ValueError("invalid PNG") from e
        require(not encoded, "use non-interlaced PNG")
    elif data.startswith(b"\xff\xd8"):
        try:
            from PIL import Image, ImageOps
        except ImportError as e:
            raise ValueError("JPEG needs optional Pillow; use RGB PNG or P6 instead") from e
        from io import BytesIO

        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            require(image.width * image.height <= 4096**2, "JPEG exceeds pixel budget")
            x = ImageOps.exif_transpose(image).convert("RGB")
            w, h = x.size
            ch, raw = 3, x.tobytes()
    else:
        raise ValueError("use PNG, P6, or JPEG with optional Pillow")
    require(
        1 <= w * h <= 4096**2 and ch in (3, 4) and len(raw) == w * h * ch, "invalid reference size"
    )
    return w, h, ch, raw, sha256(data).hexdigest()


def studio_mask(raw, w, h, ch, step, threshold):
    """Outer profile of a single solid product against a smooth studio sweep."""
    width = len(range(0, w, step))
    rows = []
    radius = max(1, width // 240)
    for y in range(0, h, step):
        first = y * w * ch
        # Compare across a narrow strip. A lighting gradient can change by
        # many levels across the frame and still be smooth here.
        def edge(x):
            i = first + (x - radius) * step * ch
            j = i + 2 * radius * step * ch
            return max(abs(raw[i] - raw[j]), abs(raw[i+1] - raw[j+1]),
                       abs(raw[i+2] - raw[j+2])) >= threshold
        span = range(radius, width - radius)
        left = next((x for x in span if edge(x)), None)
        right = next((x for x in reversed(span) if edge(x)), None)
        if left is None or right - left < max(4 * radius, width // 32):
            rows.append(None)
        else:
            rows.append((left + radius - 1, right - radius))
    gap = max(1, len(rows) // 110)
    runs = []
    for y, span in enumerate(rows):
        if span is None:
            continue
        if not runs or y - runs[-1][-1] > gap + 1:
            runs.append([])
        runs[-1].append(y)
    require(runs, "no clear product contour: provide a contrasting mask")
    chosen = max(runs, key=lambda part: sum(rows[i][1] - rows[i][0] for i in part))
    require(len(chosen) >= 4, "product contour too short")
    for a, b in zip(chosen, chosen[1:]):
        for y in range(a + 1, b):
            rows[y] = tuple(round((u*(b-y)+v*(y-a))/(b-a)) for u,v in zip(rows[a],rows[b]))
    mask = bytearray(width*len(rows))
    lo, hi = chosen[0], chosen[-1]
    for y in range(lo, hi+1):
        near = rows[max(lo,y-2):min(hi,y+2)+1]
        l, r = [round(median(t)) for t in zip(*near)]
        mask[y*width+l:y*width+r+1] = b"\1" * (r-l+1)
    return mask


def largest_island(mask, width):
    """Discard isolated backdrop specks without filling a real handle hole."""
    from array import array

    pending = mask.copy()
    largest = array("I")
    for i in range(len(mask)):
        if not pending[i]:
            continue
        group = array("I", [i])
        pending[i] = 0
        for p in group:
            x = p % width
            for j in (p-width, p+width, p-1 if x else p, p+1 if x+1 < width else p):
                if 0 <= j < len(mask) and pending[j]:
                    pending[j] = 0
                    group.append(j)
        if len(group) > len(largest):
            largest = group
    for i in largest:
        pending[i] = 1
    return pending


class Reference:
    def __init__(self, path, threshold=32, *, studio_contour=False, keep_rgb=False, isolate=False):
        require(type(studio_contour) is bool, "expected boolean studio_contour")
        number(threshold, 1, 255)
        w, h, ch, raw, self.digest = pixels(path)
        self.source_height = h
        self.threshold = threshold
        require(w >= 8 and h >= 8, "reference too small")
        # Subsample very large inputs before Python per-pixel operations.
        self.sample_step = step = math.ceil(max(w, h) / 1024)
        coords = range(0, w, step)
        self.w, self.h = len(coords), len(range(0, h, step))
        if keep_rgb:
            # Use the exact sampling grid of the mask; never recenter individual parts.
            self.rgb = bytearray(self.w * self.h * 3)
        corners = [0, ch * (w - 1), ch * w * (h - 1), ch * (h * w - 1)]
        bg = [median(raw[i + c] for i in corners) for c in range(3)]
        self.alpha = ch == 4 and any(raw[i + 3] < 128 for i in corners)
        contour = studio_contour and not self.alpha
        self.method = "alpha" if self.alpha else "studio_contour" if contour else "corner_median"
        self.mask = (studio_mask(raw, w, h, ch, step, threshold) if contour
                     else bytearray(self.w * self.h))
        rgb = [0, 0, 0]
        index = 0
        for y in range(0, h, step):
            for x in coords:
                i = (y * w + x) * ch
                if not contour:
                    self.mask[index] = (
                        raw[i + 3] >= 128
                        if self.alpha
                        else max(abs(raw[i + c] - bg[c]) for c in range(3)) > threshold
                    )
                if keep_rgb:
                    self.rgb[3 * index:3 * index + 3] = raw[i:i + 3]
                fg = self.mask[index]
                index += 1
                if fg:
                    for c in range(3):
                        rgb[c] += raw[i + c]
        if isolate:
            self.mask = largest_island(self.mask, self.w)
            self.method += "_largest"
            rgb = [sum(raw[((i // self.w)*step*w+(i % self.w)*step)*ch+c]
                       for i, flag in enumerate(self.mask) if flag) for c in range(3)]
        area = sum(self.mask)
        require(8 <= area < 0.99 * len(self.mask), "provide a contrasting background or alpha mask")
        self.srgb = [x / area for x in rgb]

        def linear(x):
            return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

        self.color = [round(linear(x / 255), 6) for x in self.srgb]
        self.box = bounds(self.mask, self.w, self.h)
        self.mask_sha256 = sha256(self.mask).hexdigest()
        self.normalized = normalize(self.mask, self.w, self.h)

    def rows(self):
        w = self.w
        for y in range(self.box[3], self.box[1] - 1, -1):
            row = self.mask[y * w : y * w + w]
            require(1 in row, "disconnected silhouette: crop to one subject")
            yield row.index(1), row.rindex(1)

    def bitmap(self):
        x0, y0, x1, y1 = self.box
        w, h = x1 - x0 + 1, y1 - y0 + 1
        factor = min(1, 192 / max(w, h))
        nx, ny = round(w * factor), round(h * factor)
        require(min(nx, ny) >= 2, "silhouette too narrow")
        xs = [x0 + int((i + 0.5) * w / nx) for i in range(nx)]
        return [
            "".join(str(self.mask[(y0 + int((j + 0.5) * h / ny)) * self.w + x]) for x in xs)
            for j in range(ny)
        ]

    def aspect(self):
        x0, y0, x1, y1 = self.box
        return (x1 - x0 + 1) / (y1 - y0 + 1)

    def model(self, height=150, mode="lathe", depth=None, side=None, top=None):
        number(height, 1, 2000)
        require(mode in ("lathe", "loft", "hull", "inflate"), "choose lathe, loft, hull or inflate")
        require(not top or (mode == "hull" and side), "top needs hull with front and side")
        require(not side or mode == "hull", "use --mode hull with a side image")
        require(
            depth is None or (not side and mode != "lathe"),
            "depth ratio requires a single-view loft, inflate or hull",
        )
        depth = number(0.65 if depth is None else depth, 0.05, 4)
        width = self.aspect() * height
        span = max(height, width)
        if mode in ("hull", "inflate"):
            z = side.aspect() * height if side else width * depth
            part = dict(
                shape=mode,
                material="finish",
                size=[width, height, z],
                front=self.bitmap(),
                resolution=96,
            )
            if side:
                part["side"] = side.bitmap()
            if top:
                part["top"] = top.bitmap()
            span = max(span, z)
        else:
            part = self.profile(height, mode, depth)
        distance = min(4800, span * 9)
        fov = math.degrees(2 * math.atan(0.6 * span / distance))
        return dict(
            version=1,
            parts={"subject": part},
            materials={"finish": dict(color=self.color, metal=0, rough=0.42)},
            camera=dict(eye=[0, height / 2, distance], target=[0, height / 2, 0], fov=fov),
        )

    def loft_pair(self, side, height, smooth):
        """Match the row centres and radii of two registered profile views.

        The right view looks along -X, so its horizontal axis is -Z. A loft
        cannot encode holes: rank against *all* masks, including the top,
        rather than committing to it because two views were supplied.
        """
        views = []
        for ref in (self, side):
            rows = list(ref.rows())
            require(len(rows) >= 5, "subject is too short")
            views.append((rows, (ref.box[0] + ref.box[2]) / 2))
        levels = min(96, *(len(rows) for rows, _ in views))
        profile = []
        for i in range(levels):
            offsets, radii = [], []
            for rows, center in views:
                n = len(rows)
                span = rows[i * n // levels : (i + 1) * n // levels]
                left, right = (median(v[j] for v in span) for j in (0, 1))
                offsets.append(((left + right) / 2 - center) * height / n)
                radii.append((right - left + 1) * height / (2 * n))
            profile.append([i * height / (levels - 1), offsets[0], -offsets[1], *radii])
        for _ in range(smooth):
            profile = [
                [b[0], *[(a[j] + 2 * b[j] + c[j]) / 4 for j in range(1, 5)]]
                for a, b, c in zip([profile[0]] + profile, profile, profile[1:] + [profile[-1]])
            ]
        return dict(shape="loft", material="finish", profile=profile, sides=80)

    def profile(self, height, mode, depth):
        rows = list(self.rows())
        require(len(rows) >= 5, "subject is too short")
        mm = height / len(rows)
        center = (self.box[0] + self.box[2]) / 2
        levels = min(96, len(rows))
        profile = []
        for i in range(levels):
            span = rows[i * len(rows) // levels : (i + 1) * len(rows) // levels]
            left = median(v[0] for v in span)
            right = median(v[1] for v in span)
            radius = (right - left + 1) * mm / 2
            y = i * height / (levels - 1)
            if mode == "lathe":
                profile.append([radius, y])
            else:
                profile.append([y, ((left + right) / 2 - center) * mm, 0, radius, radius * depth])
        part = dict(shape=mode, material="finish", profile=profile, sides=64)
        if mode == "lathe":
            part["smooth"] = True
        return part


def topology(session):
    """Weld equal positions across seams and count oriented edge incidence once per shape."""
    import export

    cache = {}
    defects = {}
    for i, obj in enumerate(session.model.objects):
        if obj.shape not in cache:
            n, f, _, body = export.unpack(session.request(f"mesh {i}"))
            ids = {}
            welded = [
                ids.setdefault(v, len(ids)) for v in struct.iter_unpack("<3f", body[: 12 * n])
            ]
            edges = Counter()
            for a, b, c in struct.iter_unpack("<3I", body[24 * n :]):
                a, b, c = welded[a], welded[b], welded[c]
                edges[a, b] += 1
                edges[b, c] += 1
                edges[c, a] += 1
            boundary = sum(v for (a, b), v in edges.items() if (b, a) not in edges)
            repeated = sum(v > 1 for v in edges.values())
            cache[obj.shape] = dict(boundary_edges=boundary, repeated_directed_edges=repeated)
        d = cache[obj.shape]
        if any(d.values()):
            defects[obj.name] = d
    return defects


def review(session, reference=None, width=192, deep=False, side=None, fov=None, top=None, *, height=None):
    rows = width if height is None else height
    mask, result = coverage(session, width, fov=fov, height=height)
    info = session.inspection()
    floor = info["bounds_mm"][1]
    result.update(
        bounds_mm=info["bounds_mm"],
        isolated=info["isolated_aabbs"],
        floor_offset_mm=floor,
        triangles=info["triangles"],
    )
    issues = []
    if not result["visible_pixels"]:
        issues.append("empty_view")
    if result["border_pixels"]:
        issues.append("touches_frame")
    if abs(floor) > 0.05:
        issues.append("below_ground" if floor < 0 else "above_ground")
    if deep:
        result["edge_warnings"] = topology(session)
    if reference:
        result.update(
            reference_sha256=reference.digest,
            reference_mask_sha256=reference.mask_sha256,
            reference_mask=reference.method,
            silhouette_iou=iou(reference.normalized, normalize(mask, width, rows)),
        )
    if side:
        side_mask, stats = coverage(session, width, side=True, fov=fov, height=height)
        if not stats["visible_pixels"] or stats["border_pixels"]:
            issues.append("check_side_framing")
        result.update(
            side_reference_sha256=side.digest,
            side_reference_mask_sha256=side.mask_sha256,
            side_mask_sha256=stats["mask_sha256"],
            side_silhouette_iou=iou(side.normalized, normalize(side_mask, width, rows)),
        )
    if top:
        mask, stats = coverage(session, width, top=True, fov=fov, height=height)
        if not stats["visible_pixels"] or stats["border_pixels"]:
            issues.append("check_top_framing")
        result.update(top_reference_sha256=top.digest, top_reference_mask_sha256=top.mask_sha256,
                      top_mask_sha256=stats["mask_sha256"],
                      top_silhouette_iou=iou(top.normalized, normalize(mask, width, rows)))
    result["warnings"] = issues
    return result


def fit(session, reference, height=150, mode="lathe", depth=None, side=None, top=None, time=0,
        *, smooth_product_minimum=None):
    """Search editable silhouettes; never compare a source image with itself."""
    if mode != "auto":
        scene = reference.model(height, mode, depth, side, top)
        stats = session.update(scene, time)
        return scene, stats, review(session, reference, side=side, top=top)
    require(not top or side, "top needs both front and side images")
    require(not side or depth is None, "depth is determined by the right view")
    trials, best, lofts = [], None, []
    plans = [("hull", n) for n in (64, 96, 128)]
    if side:
        plans.extend([("paired-loft", None), ("smooth-loft", None)])
    else:
        plans.extend([("inflate", 96), ("loft", None)])
        if depth is None:
            plans.append(("lathe", None))
    for kind, resolution in plans:
        trial = dict(mode=kind, resolution=resolution)
        trials.append(trial)
        try:
            if kind in ("paired-loft", "smooth-loft"):
                scene = reference.model(height, "hull", depth, side, top)
                scene["parts"]["subject"] = reference.loft_pair(
                    side, height, 3 if kind == "smooth-loft" else 0
                )
            else:
                scene = reference.model(height, kind, depth, side, top)
            if resolution:
                scene["parts"]["subject"]["resolution"] = resolution
            session.update(scene, time)
            report = review(session, reference, side=side, top=top)
        except ValueError as ex:
            trial["error"] = str(ex)
            continue
        scores = {k: v for k, v in report.items() if k.endswith("silhouette_iou")}
        rank = (min(scores.values()), sum(scores.values()), -report["triangles"])
        trial.update(scores, triangles=report["triangles"])
        if kind in ("paired-loft", "smooth-loft", "loft"):
            lofts.append((rank, scene, report, trial))
        if best is None or rank > best[0]:
            best = rank, scene, report, trial
    require(best, "no valid shape matched: " + str(trials[0].get("error", "empty shape")))
    # The product workflow can favour a smooth cross-section for well
    # explained, hole-free forms. A hull is an outer bound: it tends to
    # square off unseen angles, even when it wins by one or two pixels on
    # the 160-square scoring grid. Never do this on a generic fit, a hole,
    # a doubtful match or when it would violate the requested minimum.
    # A single studio contour has no information about the back of
    # the product. Prefer row-wise ellipses over an extrusion of its
    # bounding box when they explain essentially the same silhouette.
    single = side is None and reference.method == "studio_contour"
    if lofts and smooth_product_minimum is not None and (single or top is not None):
        def solid(view):
            for y in range(view.box[1], view.box[3] + 1):
                row = view.mask[y * view.w : (y + 1) * view.w]
                if 1 not in row or 0 in row[row.index(1) : row.rindex(1) + 1]:
                    return False
            return True

        minimum = max(.95, best[0][0] - 2 / 160, smooth_product_minimum)
        if all(solid(ref) for ref in (reference, side, top) if ref is not None):
            # Prefer the regularized profile, but also test the raw paired
            # contour: smoothing can round off a real lip or a tight shoulder.
            for candidate in reversed(lofts):
                if candidate[0][0] >= minimum:
                    candidate[2]["selection"] = "elliptical sections within two grid steps"
                    if single:
                        candidate[2]["assumed_depth_ratio"] = .65 if depth is None else depth
                    candidate[2]["best_overlap"] = best[3]
                    best = candidate
                    break
    _, scene, report, selected = best
    stats = session.update(scene, time)
    report.update(selected=selected, trials=trials)
    return scene, stats, report


def frame(session, ground=False, *, both_views=False, occupancy=0.82, gate=None):
    """Fit the bounds and then refine occupancy by actual first-hit rays."""
    from cli import edit

    current = session.model.data
    lo = session.stats["bounds_mm"][:3]
    hi = session.stats["bounds_mm"][3:]
    if ground:
        changes = {}
        for k, node in current["parts"].items():
            if "parent" not in node:
                require(
                    not ({"motion", "mirror"} & node.keys() or "spin" in node.get("repeat", {})),
                    "ground the animated/mirrored root manually",
                )
                x, y, z = node.get("pos", [0, 0, 0])
                changes["parts." + k] = dict(node, pos=[x, y - lo[1], z])
        current = edit(current, changes)
        session.update(current, session.time)
        lo, hi = session.stats["bounds_mm"][:3], session.stats["bounds_mm"][3:]
    target = [(a + b) / 2 for a, b in zip(lo, hi)]
    cam = current["camera"]
    direction = [a - b for a, b in zip(cam["eye"], cam["target"])]
    radius = math.dist(lo, hi) / 2
    # FOV is vertical. Use the smaller half-angle for a portrait gate,
    # then refine with the actual front AND side rays. Preserve the
    # original square search when callers omit the output dimensions.
    w, h = gate if gate is not None else (128, 128)
    angle = math.radians(cam["fov"]) * 0.5
    if w < h:
        angle = math.atan(math.tan(angle) * w / h)
    d = 1.08 * radius / math.sin(angle)
    best = None
    for _ in range(5 if w == h else 10):
        eye = [a + v * d / math.hypot(*direction) for a, v in zip(target, direction)]
        data = edit(current, {"camera": dict(cam, eye=eye, target=target)})
        session.update(data, session.time)
        mask, r = coverage(session, w, height=h)
        box = bounds(mask, w, h)
        boxes = [box]
        if both_views:
            side, other = coverage(session, w, side=True, height=h)
            boxes.append(bounds(side, w, h))
        clipped = r["border_pixels"] or (both_views and other["border_pixels"])
        if not all(boxes) or clipped:
            d *= 1.2 if clipped or w == h else .7
            continue
        size = max(max((b[2] - b[0] + 1) / w, (b[3] - b[1] + 1) / h) for b in boxes)
        error = abs(size - occupancy)
        if best is None or error < best[0]:
            best = error, data
        if error < 0.02:
            break
        d *= max(0.6, size / occupancy)
    require(best is not None, "could not frame subject")
    session.update(best[1], session.time)
    return best[1]
