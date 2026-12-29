"""Photographic options from explicit render or texture export requests."""

import math
import os
from ctypes.util import find_library
from pathlib import Path

from model import FAR, count, fields, number, require, vector


def texture_parameters(m):
    fields(
        m,
        "",
        "pattern color roughness normal height scale_mm displacement_mm plane",
    )
    pattern = m.get("pattern", "plain")
    patterns = ("plain", "wood", "brushed", "glaze", "foam", "liquid", "weave", "peel")
    require(pattern in patterns, "unknown texture pattern")
    yield patterns.index(pattern)
    plane = m.get("plane", "xz")
    require(plane in ("xy", "xz", "yz"), "invalid texture plane")
    yield ("xy", "xz", "yz").index(plane)
    yield number(m.get("scale_mm", 50), 0.01, 5000)
    yield number(m.get("displacement_mm", 0), -100, 100)
    require(
        ("height" in m) == ("displacement_mm" in m),
        "height and displacement_mm must be paired",
    )


def asset(path):
    require(isinstance(path, str) and path and "\0" not in path, "invalid asset path")
    file = Path(path)
    require(file.is_file(), "missing asset: " + path)
    return os.fsencode(file).hex()


# Optional engine extensions: JSON key -> (worker option, low, high). They are
# sent as trailing "name value" pairs only when present, so a recipe without
# them renders exactly as before.
EXTENSIONS = {
    # Image-wide blue-noise Sobol sequence instead of per-pixel shifts.
    "blue_noise": ("sampler", 0, 1),
    # Remove studio panels from direct camera rays only, not reflections.
    "hide_panels": ("hide_panels", 0, 1),
    "seed": ("seed", 0, 65535),
    # Denoise with Intel Open Image Denoise, loaded at run time if installed.
    "oidn": ("oidn", 0, 1),
    # Filter light apart from surface colour (with "denoise").
    "detail": ("detail", 0, 1),
    # Stop sampling a pixel once its visible error falls below this value.
    "noise": ("noise", 0, 1),
    "edge_samples": ("edge_samples", 1, 256),
    # Display curve and light scattered inside the lens.
    "tonemap": ("tonemap", ("aces", "agx", "agx-punchy", "neutral")),
    "glare": ("glare", 0, 0.5),
    "energy": ("energy", 0, 1),
    "metal_edge": ("metal_edge", 0, 1),
    "glass_rough": ("glass_rough", 0, 1),
    "caustics": ("caustics", 0, 2097152),
    "micro_levels": ("micro", 0, 4),
    "abbe": ("abbe", 5, 200),
    "dispersion": ("dispersion", 0, 1),
    "nested_media": ("nested", 0, 1),
    "sample_clamp": ("clamp", 0.01, 100000),
}

FLAGS = {"hide_panels", "nested_media", "blue_noise", "oidn", "detail", "energy"}


# A clear sky and its sun: angles in degrees, azimuth from +Z towards +X.
SKY = {
    "azimuth": (-360, 360),
    "elevation": (-90, 90),
    "sun": (0, 100),
    "size": (0.05, 60),
    "haze": (0, 20),
    "gain": (0, 100),
}


def sky(value):
    if value is False:
        return
    value = {} if value is True else value
    fields(value, "", " ".join(SKY))
    yield from ("sky", 1)
    for key, x in value.items():
        yield from ("sky_" + key, number(x, *SKY[key]))


def haze(value):
    """Dust in the air. Density is the share of light lost per metre, roughly."""
    fields(value, "density", "forward color puffs")
    yield from ("haze", number(value["density"], 0, 1000))
    yield from ("haze_forward", number(value.get("forward", 0.4), -0.95, 0.95))
    for key, x in zip(("red", "green", "blue"), vector(value.get("color", [1, 1, 1]), 3, 0, 1)):
        yield from ("haze_" + key, x)
    puffs = value.get("puffs", [])
    require(isinstance(puffs, list) and len(puffs) <= 12, "expected at most twelve haze puffs")
    if puffs:
        yield from ("puffs", len(puffs))
    for i, puff in enumerate(puffs):
        fields(puff, "center radius density")
        for axis, x in zip("xyz", vector(puff["center"], 3, -100000, 100000)):
            yield from (f"puff{i}_{axis}", x)
        yield from (f"puff{i}_r", number(puff["radius"], .1, 100000))
        yield from (f"puff{i}_d", number(puff["density"], .0001, 1000))


def neural():
    """Whether Open Image Denoise is installed for the worker to load."""
    chosen = os.environ.get("PRISMA_OIDN")
    return Path(chosen).is_file() if chosen else bool(find_library("OpenImageDenoise"))


def daylight(imported):
    """The recipe for a model file that comes without one."""
    day = {}
    for kind, _, _, _, x, y, z, *_ in imported.lamps:
        if kind == 0:
            # The file has its own sun: put the sky around it, without a second disc.
            day = dict(
                azimuth=math.degrees(math.atan2(-x, -z)),
                elevation=math.degrees(math.asin(max(-1, min(1, -y)))),
                sun=0,
            )
            break
    clean = {"oidn": True} if neural() else {"denoise": True, "detail": True}
    return {"sky": day or True, "blue_noise": True, "tonemap": "agx", "bounces": 8, **clean}


def settings(options, materials, imported=None):
    if imported and isinstance(options, dict):
        # Rough metal, the default surface of glTF, is too dark without it.
        options = {"energy": True, **options}
    fields(
        options,
        "",
        " ".join(EXTENSIONS)
        + " films scattering sky haze hdri rotation gain lights floor floor_radius floor_rough sweep marble focal_mm f_stop focus_mm ev bounces textures denoise",
    )
    env = asset(options["hdri"]) if "hdri" in options else "-"
    lights = options.get("lights", [])
    require(isinstance(lights, list), "expected a list of lights")
    require(not (options.get("sky") and "hdri" in options), "use either sky or hdri")
    yield env
    yield number(options.get("rotation", 0), -360, 360)
    yield number(options.get("gain", 1), 0, 100)
    yield from vector(options.get("floor", [0.4, 0.4, 0.4]), 3, 0, 1)
    yield number(options.get("floor_radius", 0 if imported else 10000), 0, FAR)
    yield number(options.get("floor_rough", 0.55), 0, 1)
    if "sweep" in options:
        sweep = options["sweep"]
        fields(sweep, "angle start radius")
        yield number(sweep["angle"], -360, 360)
        yield number(sweep["start"], 1, FAR)
        yield number(sweep["radius"], 1, FAR)
    else:
        yield from (0, 0, 0)
    for key in ("marble", "denoise"):
        flag = options.get(key, False)
        require(type(flag) is bool, "expected boolean " + key)
        yield int(flag)
    yield number(options["focal_mm"], 8, 500) if "focal_mm" in options else 0
    yield number(options["f_stop"], 0.7, 128) if "f_stop" in options else 0
    yield number(options["focus_mm"], 1, FAR) if "focus_mm" in options else 0
    yield number(options.get("ev", 0), -12, 12)
    yield count(options.get("bounces", 7), 1, 32)
    yield len(lights)
    for light in lights:
        fields(light, "pos target size radiance")
        yield from vector(light["pos"])
        yield from vector(light["target"])
        yield from vector(light["size"], 2, 0.1, FAR)
        yield from vector(light["radiance"], 3, 0, 1e6)
    maps = options.get("textures", {})
    require(
        isinstance(maps, dict) and maps.keys() <= materials.keys(),
        "invalid texture slot",
    )
    for name in materials:
        m = maps.get(name, {})
        yield from texture_parameters(m)
        for key in ("color", "roughness", "normal", "height"):
            yield asset(m[key]) if key in m else "-"
    films = options.get("films", {})
    volumes = options.get("scattering", {})
    for mapping in (films, volumes):
        require(isinstance(mapping, dict) and mapping.keys() <= materials.keys(),
                "unknown optical material")
    require(not films.keys() & volumes.keys(), "a thin sheet cannot contain a volume")
    for i, name in enumerate(materials):
        if name in films:
            params = films[name]
            fields(params, "nm", "gradient")
            yield from (f"film{i}", number(params["nm"], 0.1, 10000))
            yield from (f"gradient{i}", number(params.get("gradient", 0), -1000, 1000))
        if name in volumes:
            params = volumes[name]
            fields(params, "distance_mm", "forward attenuation_mm")
            if "attenuation_mm" in params:
                yield from (f"attenuation{i}", number(params["attenuation_mm"], .001, 100000))
            yield from (f"scatter{i}", number(params["distance_mm"], 0.001, 100000))
            yield from (f"forward{i}", number(params.get("forward", 0), -0.95, 0.95))
    require(not ("abbe" in options and options.get("dispersion")), "choose abbe or dispersion")
    for key, (name, *limits) in EXTENSIONS.items():
        if key not in options:
            continue
        value = options[key]
        yield name
        if len(limits) == 1:
            require(value in limits[0], f"{key} must be one of " + ", ".join(limits[0]))
            yield limits[0].index(value)
        elif key in ("micro_levels", "caustics"):
            yield count(value, *limits)
        elif key == "edge_samples":
            require(number(options.get("noise", 0), 0, 1) > 0, "edge_samples requires noise")
            yield count(value, *limits)
        elif key in FLAGS:
            require(value in (0, 1), f"{key} must be true or false")
            yield int(value)
        else:
            yield number(value, *limits)
    if "sky" in options:
        yield from sky(options["sky"])
    if "haze" in options:
        yield from haze(options["haze"])
