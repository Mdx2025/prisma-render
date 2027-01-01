"""Bounded local editor/MCP adapter. Caller values are never used as paths."""

from base64 import b64decode, b64encode
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from model import count, fields, number, read, require
from . import simulate
from .recipe import FABRICS, LOOKS, SHOTS, SURFACES, choice, compile_recipe

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "build/campaign"
EXAMPLES = ROOT / "examples/campaign"
SUBJECTS = {"amber": "Ámbar · Perfume", "orbit": "Orbit · Ceramic", "wave": "Wave · Tonic"}
CHOICES = {
    "product": tuple(SUBJECTS),
    "surface": SURFACES,
    "interaction": ("two_way", "free", "kinematic"),
    "fabric": FABRICS,
    "wind": ("original", "still", "gentle", "gust"),
    "lighting": tuple(LOOKS),
    "movement": ("orbital", "sweep", "fixed", "camera", "backlight"),
    "liquid": ("off", "cinematic", "physical"),
    "camera": ("original", *SHOTS),
    "quality": ("draft", "full"),
    "suspension": ("elastic", "fixed"),
    "occlusion": ("natural", "protect_label"),
    "foil": ("none", "gold", "silver"),
    "print": ("paper", "direct"),
}
# Shared schema for the local web form and opt-in MCP. A field only
# overrides the template if the caller supplies it.
RANGES = {
    "mass": (0.02, 2),
    "fill": (0, 1),
    "viscosity": (0, 1),
    "roughness": (0, 1),
    "grooves": (0, 4096),
    "emboss": (-1, 1),
    "varnish": (0, 1),
    "friction": (0, 2),
    "angle": (-360, 360),
    "stiffness": (0, 100),
    "damping": (0, 50),
    "intensity": (0, 10),
    "shutter": (0, 1),
}
PROPERTIES = {name: dict(type="string", enum=list(values)) for name, values in CHOICES.items()}
for name, (low, high) in RANGES.items():
    PROPERTIES[name] = dict(type="integer" if name == "grooves" else "number", minimum=low, maximum=high)
PROPERTIES["mass"]["description"] = "kg"
PROPERTIES.update(
    frame=dict(type="integer", minimum=0, description="Zero-based film frame"),
    png=dict(type="string", description="Optional base64 PNG artwork, up to 8 MiB"),
)


def example(key):
    return read(EXAMPLES / (choice(key, SUBJECTS) + ".json"))


def catalog():
    presets = {}
    for key, title in SUBJECTS.items():
        data = example(key)
        product, fabric, light, animation = (
            data[k] for k in ("product", "fabric", "lighting", "animation")
        )
        liquid = data.get("liquid", {})
        label, finish = product.get("label", {}), product.get("finish", {})
        frames = round(animation["fps"] * animation["duration"])
        defaults = dict(
            product=key,
            surface=product["material"],
            mass=product["mass"],
            interaction=fabric["interaction"],
            fabric=fabric["material"],
            wind="original",
            lighting=light["preset"],
            movement=light["movement"],
            liquid=liquid.get("motion", "off"),
            fill=liquid.get("fill", 0.72),
            camera="original",
            quality="full" if fabric["quality"] == 2 else "draft",
            suspension=fabric.get("suspension", "elastic"),
            angle=fabric.get("angle", 0),
            occlusion="protect_label" if data["cinematic"].get("protect_label") else "natural",
            friction=fabric.get("friction", 0.28 if fabric["interaction"] == "free" else 0),
            stiffness=fabric.get("stiffness", 4.65),
            damping=fabric.get("damping", 2.71),
            viscosity=liquid.get("viscosity", 0.15),
            roughness=finish.get("roughness", 0.18),
            grooves=finish.get("grooves", 144),
            foil=label.get("foil", "none"),
            print="direct" if label.get("direct") else "paper",
            emboss=label.get("emboss", 0),
            varnish=label.get("varnish", 0),
            intensity=light.get("intensity", 1),
            shutter=animation.get("shutter", 0.4),
        )
        presets[key] = dict(
            title=title,
            frames=frames,
            fps=animation["fps"],
            frame={"amber": 346, "orbit": 45, "wave": 29}[key],
            defaults=defaults,
            label=bool(label),
        )
    return dict(subjects=presets, choices=CHOICES, ranges=RANGES, ready=WORKER.is_file())


def prepare(args, folder):
    fields(args, "product", " ".join(PROPERTIES.keys()))
    for field, values in CHOICES.items():
        if field in args:
            choice(args[field], values)
    key = args["product"]
    data = example(key)
    p, f, light = data["product"], data["fabric"], data["lighting"]
    for field, bounds in RANGES.items():
        if field in args:
            (count if field == "grooves" else number)(args[field], *bounds)
    p["mass"] = args.get("mass", p["mass"])
    p["material"] = args.get("surface", p["material"])
    if "roughness" in args:
        p.setdefault("finish", {})["roughness"] = args["roughness"]
    if "grooves" in args:
        require("glass" in p["material"], "grooves need glass")
        p.setdefault("finish", {})["grooves"] = args["grooves"]
    f["interaction"] = args.get("interaction", f["interaction"])
    if f["interaction"] != "free":
        p.pop("velocity", None)
        p.pop("omega", None)
    f["material"] = args.get("fabric", f["material"])
    if args.get("wind", "original") != "original":
        f["wind"] = args["wind"]
    if "quality" in args:
        f["quality"] = 1 if args["quality"] == "draft" else 2
    for key_name in ("friction", "angle", "stiffness", "damping", "suspension"):
        if key_name in args:
            f[key_name] = args[key_name]
    light["preset"] = args.get("lighting", light["preset"])
    light["movement"] = args.get("movement", light["movement"])
    if "intensity" in args:
        light["intensity"] = args["intensity"]
    if "shutter" in args:
        data["animation"]["shutter"] = args["shutter"]
    liquid = data.setdefault("liquid", {})
    liquid["motion"] = args.get("liquid", liquid.get("motion", "off"))
    if "glass" not in p["material"]:
        require(args.get("liquid", "off") == "off", "select a glass finish before enabling liquid")
        liquid["motion"] = "off"
    liquid["fill"] = args.get("fill", liquid.get("fill", 0.72))
    if "viscosity" in args:
        liquid["viscosity"] = args["viscosity"]
    if "occlusion" in args:
        data["cinematic"]["protect_label"] = args["occlusion"] == "protect_label"
    if args.get("camera", "original") != "original":
        shot = {"type": args["camera"]}
        # Preserve the gate of a wide subject when swapping the movement.
        if not args["camera"].startswith("macro_"):
            for item in data["cinematic"]["shots"]:
                if isinstance(item, dict) and not item["type"].startswith("macro_"):
                    shot.update({k: item[k] for k in ("span", "target_x", "target_y") if k in item})
                    break
        data["cinematic"]["shots"] = [shot]
    if "png" in args:
        from vision import pixels

        raw = args["png"]
        require(isinstance(raw, str) and len(raw) <= 12 << 20, "expected base64 PNG")
        artwork = b64decode(raw, validate=True)
        require(artwork.startswith(b"\x89PNG\r\n\x1a\n"), "expected PNG artwork")
        w, h, *_ = pixels(artwork, limit=8 << 20)
        require(max(w, h) <= 4096, "maximum label dimension is 4096")
        label = p.setdefault("label", {})
        label["file"] = "artwork.png"
        label.pop("foil", None)
        label.pop("direct", None)
        (folder / "artwork.png").write_bytes(artwork)
    elif "label" in p:
        # Only bundled files can reach this branch.
        name = p["label"]["file"]
        (folder / name).write_bytes((EXAMPLES / name).read_bytes())
        if key == "amber":
            (folder / "OFL.txt").write_bytes((EXAMPLES / "OFL.txt").read_bytes())
    if {"foil", "print", "emboss", "varnish"} & args.keys():
        require("label" in p, "supply PNG artwork or use a labelled example")
        label = p["label"]
        if "print" in args:
            label["direct"] = args["print"] == "direct"
        for prop in ("foil", "emboss", "varnish"):
            if prop in args:
                label[prop] = args[prop]
    return data


def bundle(data, folder):
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as out:
        out.writestr("scene.json", json.dumps(data, indent=2, allow_nan=False) + "\n")
        out.writestr(
            "README.txt",
            "From the Prisma source root:\nmake build/campaign\n"
            "./prisma campaign PATH/TO/scene.json --out out/take --inspect\n"
            "Choose a new output directory. See docs/campaign.md for the recipe fields.\n",
        )
        for file in sorted(folder.iterdir()):
            out.write(file, file.name)
    return archive.getvalue()


def render(args, action="preview", width=420):
    choice(action, ("preview", "inspect", "download"))
    with TemporaryDirectory() as root:
        folder = Path(root)
        data = prepare(args, folder)
        if action == "download":
            return bundle(data, folder)
        require(WORKER.is_file(), "Run make build/campaign first")
        preview = action == "preview"
        running = deepcopy(data)
        if "label" in running["product"]:
            running["product"]["label"]["resolution"] = max(width, 768) if preview else 64
        recipe = compile_recipe(running, folder)
        i = count(args.get("frame", recipe.frames - 1), 0, recipe.frames - 1)
        height = round(width * 1697 / 1200)
        options = (width, height, 1 if width > 600 else 2, 1, 3)
        takes = simulate(WORKER, recipe, options, [i] if preview else [], folder, not preview)
        take = takes[0][0]
        if preview:
            png = (folder / f"frame-{i:04d}.png").read_bytes()
            return dict(
                frame=i,
                width=width,
                height=height,
                png=b64encode(png).decode("ascii"),
                scene=data,
                state=take["states"][i],
                metrics=take["metrics"],
            )
        from .inspector import page

        return page(
            dict(
                fps=recipe.fps,
                height_mm=recipe.height_mm,
                cap=recipe.cap,
                interaction=recipe.interaction,
                frames=recipe.frames,
            ),
            takes,
        )
