"""Blender background script. Run beside controls.zip from control.py, CPU only."""

from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
from time import perf_counter
from zipfile import ZIP_DEFLATED, ZipFile

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent


def xyz(values):
    x, y, z = values
    return Vector((x, -z, y)) * 0.001


def shot(name, scene_path, case, opts):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    assert "FINISHED" in bpy.ops.import_scene.gltf(filepath=str(scene_path), merge_vertices=False)
    scene.frame_set(1)
    count = sum(len(o.data.polygons) for o in scene.objects if o.type == "MESH")
    assert count == case["triangles"], (name, count, case["triangles"])
    scene.world = bpy.data.worlds.new("Gray 0.15625")
    scene.world.use_nodes = True
    bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (0.15625, 0.15625, 0.15625, 1)
    bg.inputs[1].default_value = 1
    camera = case["camera"]
    bpy.ops.object.camera_add(location=xyz(camera["eye"]))
    cam = bpy.context.object
    scene.camera = cam
    cam.rotation_euler = (xyz(camera["target"]) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.angle = math.radians(camera["fov"])
    cam.data.clip_start = 0.00001
    cam.data.clip_end = 500
    r = scene.render
    r.engine = "CYCLES"
    r.threads_mode = "FIXED"
    r.threads = opts["threads"]
    r.resolution_x = r.resolution_y = opts["width"]
    r.resolution_percentage = 100
    r.image_settings.file_format = "OPEN_EXR"
    r.image_settings.color_depth = "32"
    r.image_settings.color_mode = "RGB"
    r.image_settings.exr_codec = "NONE"
    r.use_persistent_data = True
    c = scene.cycles
    c.device = "CPU"
    c.use_adaptive_sampling = False
    c.use_denoising = False
    c.max_bounces = c.diffuse_bounces = c.glossy_bounces = c.transmission_bounces = opts["bounces"]
    c.sample_clamp_direct = c.sample_clamp_indirect = 10
    c.pixel_filter_type = "BOX"
    c.blur_glossy = 0
    timings = []
    runs = [opts["spp"]] * (opts["repeat"] + 1) + [opts["reference"]]
    for i, spp in enumerate(runs):
        c.samples = spp
        if i == len(runs) - 1:
            c.seed = 229
        path = ROOT / f"{name}-cycles-{i}.exr"
        if path.exists():
            raise FileExistsError(path)
        r.filepath = str(path)
        start = perf_counter()
        result = bpy.ops.render.render(write_still=True)
        elapsed = 1000 * (perf_counter() - start)
        assert "FINISHED" in result and path.is_file()
        if 1 <= i <= opts["repeat"]:
            timings.append(elapsed)
    return dict(ms=timings, median_ms=median(timings), triangles=count)


def main():
    summary = {}
    with ZipFile(ROOT / "controls.zip") as inputs:
        cfg = json.loads(inputs.read("control.json"))
        opts = cfg["options"]
        for name, case in cfg["cases"].items():
            if not name.isalnum():
                raise ValueError("invalid case")
            raw = inputs.read(name + ".glb")
            assert sha256(raw).hexdigest() == case["sha256"]
            path = ROOT / (name + ".glb")
            with path.open("xb") as out:
                out.write(raw)
            del raw
            summary[name] = shot(name, path, case, opts)
            print("MATCHED", name, summary[name], flush=True)
    cfg.update(stats=summary, blender=bpy.app.version_string)
    with ZipFile(ROOT / "cycles.zip", "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr("cycles.json", json.dumps(cfg))
        for name in summary:
            for i in (opts["repeat"], opts["repeat"] + 1):
                path = ROOT / f"{name}-cycles-{i}.exr"
                archive.write(path, path.name)


if __name__ == "__main__":
    main()
