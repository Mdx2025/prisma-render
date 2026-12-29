"""Exercise native inlet validation, checkpoint seeking and mesh export."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_animation import ROOT, Session
sys.path.insert(0, str(ROOT))
from examples.create.pour import build
from procedural import record


def main():
    s = build()
    jet = s.parts["jet"]
    for bad in (dict(thermal={}), dict(inlet=dict(jet['inlet'], match_volume=1)), dict(inlet=dict(jet["inlet"], center=[30, 3, 0])),
                dict(velocity=[0, 0, 0]), dict(inlet=dict(jet["inlet"], every_ticks=0)),
                dict(inlet=dict(jet["inlet"], layers=50000))):
        try:
            record(dict(jet, **bad), 0)
        except ValueError:
            continue
        raise AssertionError("invalid pour accepted")
    with TemporaryDirectory() as tmp, subprocess.Popen(
        [ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as process:
        session = Session(process)
        frames = []
        for i, frame in enumerate([0, 4, 20, 119, 4, 119]):
            info = session.update(s.data, frame/24)
            assert not info.get("notes") and info["parts"] == len(s.parts), info
            path = Path(tmp)/f"{i}.png"
            session.frame(dict(width=96, spp=4, out=str(path)))
            frames.append(path.read_bytes())
        assert len(set(frames[:4])) == 4 and frames[4:] == [frames[1], frames[3]]
    rows = [json.loads(x) for x in (ROOT/"build/pour.jsonl").read_text().splitlines()]
    assert [r["frame"] for r in rows] == list(range(120))
    assert all(r["outside"] == 0 and abs(r["mesh_mm3"]/r["particle_mm3"]-1) < .02 for r in rows)
    print("PASS: inlet constraints, 120 closed surfaces, wall contacts and backwards seeks")


if __name__ == "__main__":
    main()
