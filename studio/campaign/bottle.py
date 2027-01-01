"""Transfer the standard editable Studio bottle, not a photograph or a guessed silhouette."""

from model import Model, fields, require


def from_studio(scene):
    fields(scene, "version materials parts camera", "background light instancing")
    parts = scene["parts"]
    fields(parts, "bottle bottle_shell bottle_fill bottle_cap")
    fields(parts["bottle"], "", "pos")

    def part(key, shape):
        item = parts[key]
        require(
            isinstance(item, dict)
            and item.get("shape") == shape
            and item.get("parent") == "bottle"
            and not {"motion", "rot", "repeat", "mirror"} & item.keys()
            and not item.get("smooth")
            and not item.get("closed"),
            "expected a static fitted " + key,
        )
        return item

    shell = part("bottle_shell", "lathe")
    fill = part("bottle_fill", "lathe")
    cap = part("bottle_cap", "cylinder")
    # Reuse native transform, profile, material and number validation. Only
    # primitives are accepted above; no imported files or worker are needed.
    model = Model(scene, 0, None, None)
    for piece in (shell, fill):
        require(piece.get("pos", [0, 0, 0]) == [0, 0, 0], "expected aligned lathe profiles")
    x, y, z = cap.get("pos", [0, 0, 0])
    seat, top = y - cap["height"] / 2, y + cap["height"] / 2
    wall = shell["profile"]
    peak = max(h for _, h in wall)
    last = next(i for i, (_, h) in enumerate(wall) if h == peak)
    outside, inside = wall[: last + 1], wall[last + 1 :]
    require(
        len(outside) >= 2
        and len(inside) >= 2
        and inside[0][1] == peak
        and all(a[1] > b[1] for a, b in zip(inside, inside[1:]))
        and outside[-1][0] > inside[0][0],
        "expected a fitted hollow wall",
    )
    require(
        x == z == 0 and abs(seat - peak) < 0.001 and cap["radius"] > inside[0][0],
        "cap does not seat on the neck",
    )
    level = max(h for _, h in fill["profile"])
    require(inside[-1][1] < level < peak, "liquid level outside fitted cavity")
    # Studio stores [radius, Y] on both walls. Campaign needs one closed
    # external silhouette in [Y, radius], including the cap. Bridge the
    # radial step over a small positive height, never an inverted segment.
    profile = [[h, r] for r, h in outside]
    bevel = min(cap.get("bevel", 0), 0.43 * cap["height"], cap["radius"] * 0.49)
    profile.append([peak + min(0.01, 0.1 * cap["height"]), cap["radius"]])
    if bevel:
        profile.append([top - bevel, cap["radius"]])
    profile.append([top, cap["radius"] - bevel])
    tint = model.materials[fill["material"]][:3]
    product = dict(
        type="bottle",
        height=top,
        profile=profile,
        cap=peak / top,
        mass=0.35,
        material="glass",
        color="#" + "".join(f"{round(v * 255):02x}" for v in tint),
        finish=dict(ior=model.materials[shell["material"]][5], wall=outside[-1][0] - inside[0][0]),
    )
    span = max(1.55, 0.9 + 2.8 * max(r for _, r in profile) / top)
    return dict(
        version=1,
        product=product,
        fabric=dict(material="silk", interaction="two_way"),
        liquid=dict(motion="cinematic", height=peak, fill=level / peak),
        lighting=dict(preset="soft_editorial", movement="orbital"),
        cinematic=dict(shots=[dict(type="low_angle", target_x=0, span=span)]),
        animation=dict(duration=3, fps=60),
    )
