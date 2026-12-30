"""Emit an editable Studio scene for the finite, 24 fps pour control."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from studio.create import Scene, lighting


def build():
    s = Scene(eye=[93, 97, 182], target=[0, 33, 0], fov=30)
    s.material("water", color=[.25, .81, .88], rough=0, metal=0, ior=1.333)
    s.material("glass", "opticalGlass")
    s.material("base", "porcelain", color=[.12, .2, .22])
    s.material("rim", color=[.9, .58, .26], rough=.21, metal=.86)
    s.part("jet", "liquid", "water", width=60, pitch=4, lattice=3, floor=0,
           duration=5, velocity=[55, -390, 0], viscosity=.28, resolution=60, surface_radius=1.65,
           inlet=dict(center=[-9, 72, 0], layers=96, every_ticks=1, match_volume=True))
    s.part("plate", "box", "base", size=[68, 4, 68], pos=[0, -2, 0], corner=3, bevel=1)
    for sign, suffix in [(-1, "a"), (1, "b")]:
        s.part("end_"+suffix, "box", "glass", size=[64, 38, 2], pos=[0, 19, 31*sign])
        s.part("edge_"+suffix, "box", "glass", size=[2, 38, 60], pos=[31*sign, 19, 0])
    s.part("spout", "lathe", "rim", pos=[-9, 71, 0], sides=72, closed=True,
           profile=[[8, 0], [9, 1], [9, 9], [11, 13], [11, 58], [8, 58], [7, 0]])
    s.part("lip", "torus", "rim", radius=8.8, tube=1.4, pos=[-9, 72.6, 0])
    return s


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    out = p.parse_args().folder
    s = build()
    s.save(out/"pour.json")
    lights = lighting(s.data["camera"], 105)
    lights.update(hide_panels=True, floor=[.12, .17, .21], detail=True, bounces=11, nested_media=True)
    with (out/"light.json").open("x") as file:
        json.dump(lights, file, indent=2)
