"""Check three exported Espresso V2 takes against their Studio inspections."""

import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from espresso_blender import verify

if not bpy.app.background or bpy.data.filepath or bpy.data.is_dirty:
    raise RuntimeError("Use an empty --factory-startup Blender background process")

folder = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
for name, count in (("studio", 410), ("morning", 418), ("macro", 410)):
    report = folder / (name + "-inspection.jsonl")
    refs = [json.loads(line) for line in report.read_text().splitlines()]
    assert [row["time"] for row in refs] == [0, 3, 4]
    assert all(
        row["ok"]
        and row["parts"] == count
        and row["materials"] == 19
        and row["plate_bores"] == 91
        for row in refs
    )
    verify(folder / (name + ".glb"), refs)
