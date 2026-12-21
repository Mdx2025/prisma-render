"""Optional Blender background import check. Pass a directory after '--'."""

import json
from pathlib import Path
import sys

import bpy


def verify(path, inspections):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.render.fps_base = 1
    if "FINISHED" not in bpy.ops.import_scene.gltf(filepath=str(path)):
        raise RuntimeError("Could not import " + path.name)
    objects = {o.name: o for o in scene.objects if o.type == "MESH"}
    reference = inspections[0]
    assert set(objects) == set(reference["parts_by_name"])
    used = {obj.active_material.name for obj in objects.values()}
    assert len(used) == reference["materials"]
    assert sum(len(o.data.polygons) for o in objects.values()) == reference["triangles"]
    assert bpy.data.actions, "missing imported animation"
    start = min(action.frame_range[0] for action in bpy.data.actions)
    end = max(action.frame_range[1] for action in bpy.data.actions)
    assert abs((end - start) - 4 * scene.render.fps) < 0.001
    worst = 0
    for pose in inspections:
        scene.frame_set(round(start + pose["time"] * scene.render.fps))
        for name, obj in objects.items():
            assert obj.active_material.name == pose["parts_by_name"][name]
            # Map Blender (Z up, metres) back to Studio (Y up, millimetres).
            transform = obj.matrix_world
            points = [transform @ v.co for v in obj.data.vertices]
            xyz = list(zip(*((p.x, p.z, -p.y) for p in points)))
            bounds = [1000 * f(axis) for f in (min, max) for axis in xyz]
            native = pose["part_bounds_mm"][name]
            error = max(abs(a - b) for a, b in zip(bounds, native))
            worst = max(worst, error)
            assert error < 0.001, (name, pose["time"], error)
    print(
        json.dumps(
            dict(
                file=path.name,
                blender=bpy.app.version_string,
                parts=len(objects),
                materials=len(used),
                poses=len(inspections),
                peak_bounds_error_mm=worst,
            )
        )
    )


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath or bpy.data.is_dirty:
        raise RuntimeError(
            "Run only in a fresh background process with --factory-startup"
        )
    root = (
        Path(sys.argv[sys.argv.index("--") + 1]).resolve()
        if "--" in sys.argv
        else Path(__file__).resolve().parent
    )
    references = [
        json.loads(line)
        for line in (root / "inspection.jsonl").read_text().splitlines()
    ]
    assert [row["time"] for row in references] == [0, 3, 4]
    assert all(row["ok"] and row["parts"] == 150 for row in references)
    for file in ("Espresso.glb", "Lacquer.glb"):
        verify(root / file, references)
