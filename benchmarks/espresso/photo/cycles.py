"""Run in an empty background Blender process beside control.json and Espresso.glb."""

import argparse
import json
import math
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--width", type=int, choices=(384, 1024), default=384)
parser.add_argument("--memory", action="store_true")
parser.add_argument("--reference", action="store_true")
parser.add_argument("--morning", action="store_true")
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
folder = Path(__file__).resolve().parent
cfg = json.loads((folder / "control.json").read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
import_status = bpy.ops.import_scene.gltf(filepath=str(folder / "Espresso.glb"))
assert "FINISHED" in import_status
objects = [o for o in scene.objects if o.type == "MESH"]
eye, target, fov = [465, 364, 760], [0, 138, 9], 27.6
counts = (150, 55626)
if args.morning:
    eye, target, fov = [-365, 321, 750], [0, 134, 14], 32
    counts = (418, 138046)
assert (len(objects), sum(len(o.data.polygons) for o in objects)) == counts
scene.frame_set(int(min(a.frame_range[0] for a in bpy.data.actions)))


def xyz(v):
    x, y, z = v
    return Vector((x, -z, y)) * 0.001


def panel(spec):
    p = xyz(spec["pos"])
    n = (xyz(spec["target"]) - p).normalized()
    x = n.cross(Vector((0, 0, 1))).normalized() * (0.0005 * spec["size"][0])
    y = x.normalized().cross(n) * (0.0005 * spec["size"][1])
    mesh = bpy.data.meshes.new("Rectangle")
    mesh.from_pydata([p - x - y, p - x + y, p + x + y, p + x - y], [], [(0, 1, 2, 3)])
    mesh.update()
    assert mesh.polygons[0].normal.dot(n) > 0.999
    obj = bpy.data.objects.new("Softbox", mesh)
    scene.collection.objects.link(obj)
    mat = bpy.data.materials.new("Emitter")
    obj.data.materials.append(mat)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    light = nodes.new("ShaderNodeEmission")
    light.inputs[0].default_value = (*spec["radiance"], 1)
    mix = nodes.new("ShaderNodeMixShader")
    links.new(nodes.new("ShaderNodeNewGeometry").outputs["Backfacing"], mix.inputs[0])
    links.new(light.outputs[0], mix.inputs[1])
    links.new(nodes.new("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])


for spec in cfg["lights"]:
    panel(spec)
bpy.ops.mesh.primitive_circle_add(
    vertices=256, radius=0.001 * cfg["floor_radius"], fill_type="NGON"
)
mat = bpy.data.materials.new("Paper")
mat.use_nodes = True
bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
bsdf.inputs["Base Color"].default_value = (*cfg["floor"], 1)
bsdf.inputs["Roughness"].default_value = cfg["floor_rough"]
bpy.context.object.data.materials.append(mat)
scene.world = bpy.data.worlds.new("Neutral")
scene.world.use_nodes = True
bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.16, 0.16, 0.16, 1)
bpy.ops.object.camera_add(location=xyz(eye))
cam = bpy.context.object
scene.camera = cam
cam.rotation_euler = (xyz(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
cam.data.angle = math.radians(fov)
cam.data.clip_start = 0.001
r = scene.render
r.engine = "CYCLES"
r.threads_mode = "FIXED"
r.threads = 3
print("CYCLES_CPU_THREADS", r.threads, flush=True)
r.resolution_x = r.resolution_y = args.width
r.resolution_percentage = 100
r.image_settings.file_format = "OPEN_EXR"
r.image_settings.color_depth = "32"
r.image_settings.color_mode = "RGB"
r.image_settings.exr_codec = "NONE"
r.use_persistent_data = True
cycle = scene.cycles
cycle.device = "CPU"
cycle.samples = 64
cycle.use_adaptive_sampling = False
cycle.use_denoising = False
cycle.max_bounces = cycle.diffuse_bounces = cycle.glossy_bounces = (
    cycle.transmission_bounces
) = 8
cycle.sample_clamp_direct = cycle.sample_clamp_indirect = 10
cycle.pixel_filter_type = "BOX"
cycle.blur_glossy = 0
if args.reference:
    cycle.samples = 512
    cycle.seed = 761
    r.filepath = str(folder / "reference.exr")
    if Path(r.filepath).exists():
        raise FileExistsError(r.filepath)
    result = bpy.ops.render.render(write_still=True)
    assert "FINISHED" in result
    print("CYCLES_REFERENCE", cycle.samples, cycle.seed, r.threads)
    sys.exit(0)
times = []
for i in range(4):
    r.filepath = str(folder / f"cycles{i}.exr")
    if Path(r.filepath).exists():
        raise FileExistsError(r.filepath)
    start = perf_counter()
    result = bpy.ops.render.render(write_still=True)
    elapsed = perf_counter() - start
    assert "FINISHED" in result and Path(r.filepath).is_file()
    if i:
        times.append(elapsed)
if args.memory:
    lines = Path("/proc/self/status").read_text().splitlines()
    value, unit = next(s.split()[1:] for s in lines if s.startswith("VmHWM:"))
    assert unit == "kB" and int(value) > 0
    print(json.dumps(dict(blender_peak_kib=int(value))))
print(
    "CYCLES_CONTROL",
    json.dumps(
        dict(
            blender=bpy.app.version_string,
            width=r.resolution_x,
            threads=r.threads,
            spp=cycle.samples,
            seconds=times,
            median=median(times),
        )
    ),
)
