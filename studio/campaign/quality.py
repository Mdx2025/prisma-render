"""Mechanical checks use full-precision states. Image checks never cross cuts."""

from hashlib import sha256
from math import dist, sqrt
from statistics import median


def image_metrics(rgb, w, h):
    # Sample a fixed, resolution-independent grid; hashes still cover every pixel.
    luma = []
    for j in range(24):
        for i in range(24):
            x, y = int((i + 0.5) * w / 24), int((j + 0.5) * h / 24)
            k = 3 * (y * w + x)
            luma.append(sum(rgb[k + c] * weight for c, weight in enumerate((0.2126, 0.7152, 0.0722))))
    return dict(sha256=sha256(rgb).hexdigest(), mean=sum(luma) / len(luma), grid=luma)


def intervals(which):
    ranges = []
    for i in which:
        if ranges and ranges[-1][1] + 1 == i:
            ranges[-1][1] = i
        else:
            ranges.append([i, i])
    return ranges


def analyse(states, images, shots, release, fps):
    active = [i for i in range(len(states)) if i / fps >= release]
    # Distinguish a single grazing sample from load-bearing contact. Preserve
    # both events, and flag every interruption after sustained contact begins.
    touch = next((i for i in active if states[i]["support"]), None)
    first = next(
        (
            i
            for i in active
            if states[i]["support"] and (i + 1 == len(states) or states[i + 1]["support"])
        ),
        None,
    )
    bottom = max(active, key=lambda i: states[i]["drop"], default=None)
    issues = []

    def warn(name, indices):
        runs = intervals(indices)
        if runs:
            issues.append(dict(code=name, frames=runs))

    if first is None:
        issues.append(dict(code="no_support", frames=[]))
    else:
        warn("contact_lost", (i for i in active if i > first and not states[i]["support"]))
    warn("penetration", (i for i, s in enumerate(states) if s["penetration"] > 0.05))
    warn("overstretch", (i for i, s in enumerate(states) if s["peak_strain"] > 0.3))
    warn("camera_crossing", (i for i, s in enumerate(states) if s["near_depth"] <= 0))
    warn(
        "clipped",
        (
            i
            for name, a, b, *_ in shots
            if not name.startswith("macro_")
            for i in range(a, b)
            if min(states[i]["bounds"][:2]) < 0 or max(states[i]["bounds"][2:]) > 1
        ),
    )
    steps = {i: dist(states[i]["pose"][:3], states[i - 1]["pose"][:3]) for i in active if i > 0}
    peak_step = max(steps.values(), default=0)
    warn("motion_spike", (i for i, v in steps.items() if v > max(4, 8 * median_near(steps, i))))
    pairs = 0
    stability = []
    for name, a, b, *_ in shots:
        deltas = {}
        for i in range(a + 1, b):
            if i in images and i - 1 in images:
                grid = images[i]["grid"]
                value = sum(abs(x - y) for x, y in zip(grid, images[i - 1]["grid"])) / len(grid)
                images[i]["delta"] = value
                deltas[i] = value
        pairs += len(deltas)
        if deltas:
            stability.append(
                dict(
                    shot=name,
                    begin=a,
                    end=b,
                    pairs=len(deltas),
                    peak_delta=max(deltas.values()),
                    rms_delta=sqrt(sum(d * d for d in deltas.values()) / len(deltas)),
                )
            )
        warn("image_jump", (i for i, v in deltas.items() if v > max(6, 5 * median_near(deltas, i))))
        warn(
            "flicker",
            (
                i
                for i in range(a + 1, b - 1)
                if {i - 1, i, i + 1} <= images.keys()
                and abs(2 * images[i]["mean"] - images[i - 1]["mean"] - images[i + 1]["mean"]) > 12
            ),
        )
    for m in images.values():
        m.pop("grid")
    return dict(
        first_touch=touch,
        contact=first,
        bottom=bottom,
        descent=states[bottom]["drop"] if bottom is not None else None,
        recovery=states[bottom]["drop"] - states[-1]["drop"] if bottom is not None else None,
        max_step=peak_step,
        inspected_pairs=pairs,
        temporal=stability,
        warnings=issues,
        peak_strain=max(s["peak_strain"] for s in states),
        max_penetration=max(s["penetration"] for s in states),
    )


def median_near(steps, i):
    values = [steps[k] for k in range(i - 5, i + 6) if k != i and k in steps]
    return median(values) if values else float("inf")
