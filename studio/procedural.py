"""Validated shape parameters. Native dynamics use the node's local frame."""

from model import count, fields, number, require, tokens, vector

COMMON = "parent pos rot repeat motion"
FORCES = " acceleration obstacles start duration"


def tick(obj, time):
    start = number(obj.get("start", 0), -4, 3600)
    duration = number(obj.get("duration", 4), 0, 600)
    return round(min(duration, max(0, time - start)) * 120)


def workload(obj, time):
    kind = obj.get("shape")
    if kind == "sculpt":
        return len(obj["brushes"]) * obj.get("resolution", 36) ** 3
    if kind in ("hull", "inflate"):
        return 4 * obj.get("resolution", 80) ** 3
    if kind == "cloth":
        return (1 + tick(obj, time)) * obj.get("columns", 24) * obj.get("rows", 16) * 30
    if kind == "membrane":
        return (1 + tick(obj, time)) * 8 * 4**obj.get("resolution", 3) * 32
    if kind == "ferrofluid":
        return 2 * (1 + tick(obj, time)) * obj.get("resolution", 96) ** 2
    if kind == "liquid":
        n = obj.get("lattice", 5)
        layers = obj.get("inlet", {}).get("layers", n)
        surfaces = 11 if obj.get("inlet", {}).get("match_volume") else 1
        substeps = 2 if "inlet" in obj else 1
        return ((1 + tick(obj, time)) * n * n * layers * 180 * substeps
                + surfaces * obj.get("resolution", 48) ** 3)
    return 0


def record(obj, time):
    kind = obj["shape"]
    if kind in ("hull", "inflate"):
        fields(
            obj,
            "shape material size front",
            COMMON + (" side top resolution" if kind == "hull" else " resolution"),
        )
        args = [kind, count(obj.get("resolution", 80), 8, 512), *vector(obj["size"], 3, 0.1)]
        views = ["front", "side"]
        if "top" in obj:
            require("side" in obj, "top mask needs a side mask")
            args[0] = "hull3"
            views.append("top")
        for view in views:
            if view not in obj:
                args.append(0)
                continue
            rows = obj[view]
            require(isinstance(rows, list) and 2 <= len(rows) <= 4096, "invalid hull height")
            require(
                all(
                    isinstance(row, str)
                    and 2 <= len(row) <= 4096
                    and len(row) == len(rows[0])
                    and set(row) <= {"0", "1"}
                    for row in rows
                ),
                "invalid hull mask",
            )
            args.extend([len(rows), *rows])
        return tokens(args)
    if kind == "sculpt":
        fields(obj, "shape material brushes", COMMON + " blend resolution")
        brushes = obj["brushes"]
        require(isinstance(brushes, list) and brushes, "expected one or more brushes")
        args = [
            kind,
            count(obj.get("resolution", 36), 8, 512),
            number(obj.get("blend", 0), 0),
            len(brushes),
        ]
        for b in brushes:
            fields(b, "center radii", "carve")
            carve = b.get("carve", False)
            require(type(carve) is bool, "expected boolean carve")
            args.extend([*vector(b["center"]), *vector(b["radii"], 3, 0.01), int(carve)])
        return tokens(args)
    if kind == "ferrofluid":
        fields(obj, "shape material width", COMMON + " start duration resolution wavelength field damping center radius refine")
        width = number(obj["width"], 1, 10000)
        n = count(obj.get("resolution", 96), 16, 512)
        return tokens([kind, n, tick(obj, time), width,
                       number(obj.get("wavelength", width / 8), 4 * width / (n - 1), width),
                       number(obj.get("field", 1.4), 0, 2), number(obj.get("damping", .15), .01, 1),
                       *vector(obj.get("center", [0, 0, 0]), 3, -50000, 50000),
                       number(obj.get("radius", width / 3), .1, 2 * width),
                       count(obj.get("refine", 1), 1, 4)])
    if kind == "membrane":
        fields(obj, "shape material radius floor", COMMON + FORCES +
               " resolution pressure stiffness inflate_seconds velocity")
        size = count(obj.get("resolution", 3), 0, 5)
    elif kind == "cloth":
        fields(
            obj, "shape material floor width drop", COMMON + FORCES + " columns rows pattern flare wind drag thickness"
        )
        size = count(obj.get("columns", 24), 6, 512)
    else:
        fields(
            obj,
            "shape material floor width pitch",
            COMMON + FORCES + " lattice velocity resolution viscosity surface_radius thermal inlet",
        )
        size = count(obj.get("resolution", 48), 8, 512)
    ticks = tick(obj, time)
    balls = obj.get("obstacles", [])
    require(isinstance(balls, list), "expected a list of spheres")
    args = [
        kind,
        size,
        ticks,
        number(obj["floor"]),
        *vector(obj.get("acceleration", [0, -9810, 0]), 3, -20000, 20000),
        len(balls),
    ]
    for ball in balls:
        require(isinstance(ball, list) and len(ball) == 4, "expected obstacle [x,y,z,radius]")
        args.extend([*vector(ball[:3]), number(ball[3], 0.01)])
    if kind == "membrane":
        return tokens(args + [number(obj["radius"], 1, 10000),
                              number(obj.get("pressure", 1), .5, 1.5),
                              number(obj.get("stiffness", .4), .01, 1),
                              number(obj.get("inflate_seconds", 0), 0, 600),
                              *vector(obj.get("velocity", [0, 0, 0]), 3, -100000, 100000)])
    width = number(obj["width"], 1)
    if kind == "cloth":
        patterns = ("sheet", "flag", "skirt")
        require(obj.get("pattern", "sheet") in patterns, "choose sheet, flag or skirt")
        pattern = patterns.index(obj.get("pattern", "sheet"))
        args.extend(
            [
                count(obj.get("rows", 16), 3, 512),
                pattern,
                width,
                number(obj["drop"], 1),
                number(obj.get("flare", 1), 0.2, 4),
            ]
        )
    else:
        args.extend(
            [
                count(obj.get("lattice", 5), 2, 48),
                number(obj["pitch"], 1, 1000),
                width,
                *vector(obj.get("velocity", [0, 0, 0])),
            ]
        )
    if kind == "cloth" and ("wind" in obj or "drag" in obj or "thickness" in obj):
        args.extend([*vector(obj.get("wind", [0, 0, 0]), 3, -100000, 100000),
                     number(obj.get("drag", .05), 0, 1)])
        if "thickness" in obj:
            args.append(number(obj["thickness"], .001, 1000))
    if kind == "liquid" and "inlet" in obj:
        require("thermal" not in obj, "inlet and thermal require different particle histories")
        inlet = obj["inlet"]
        fields(inlet, "center layers every_ticks", "match_volume")
        match = inlet.get("match_volume", False)
        require(type(match) is bool, "expected boolean match_volume")
        n = obj.get("lattice", 5)
        pitch = obj["pitch"]
        xyz = vector(inlet["center"])
        require(max(abs(xyz[0]), abs(xyz[2])) <= (width-n*pitch)/2
                and xyz[1] >= obj["floor"] + pitch/2, "inlet outside tank")
        require(obj.get("velocity", [0, 0, 0])[1] < 0, "inlet needs downward velocity")
        args[0] = "pour"
        args.extend([number(obj.get("viscosity", 0), 0, 1),
                     number(obj.get("surface_radius", 1.26), 1, 2.5),
                     *xyz, count(inlet["layers"], 1, 48**3 // (n*n)),
                     count(inlet["every_ticks"], 1, 72000), int(match)])
        return tokens(args)
    if kind == "liquid" and obj.keys() & {"viscosity", "surface_radius", "thermal"}:
        args.append(number(obj.get("viscosity", 0), 0, 1))
        if "surface_radius" in obj or "thermal" in obj:
            args.append(number(obj.get("surface_radius", 1.26), 1, 2.5))
        if "thermal" in obj:
            h = obj["thermal"]
            fields(h, "initial_c melt_c latent_k air_c plate_c", "transfer diffusion")
            args.extend((number(h["initial_c"], -500, 500), number(h["melt_c"], -500, 500),
                         number(h["latent_k"], .001, 1000), number(h["air_c"], -500, 500),
                         number(h["plate_c"], -500, 500), number(h.get("transfer", 1), 0, 100),
                         number(h.get("diffusion", 10), 0, 100)))
    return tokens(args)
