"""Paired, hardware-only wall time for five PNG edits per fresh JSONL client."""
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
import device

ANGLES = (0, 30, 60, 90, 0)


def session(scene, photo, reuse, adapter):
    with TemporaryDirectory() as out:
        paths = [Path(out) / f"{i}.png" for i in range(len(ANGLES))]
        commands = [dict(render=dict(device="gpu", photo=dict(photo, rotation=angle),
                                     width=320, height=180, spp=8, out=str(path)))
                    for path, angle in zip(paths, ANGLES)]
        data = "".join(json.dumps(c) + "\n" for c in commands)
        cmd = [sys.executable, "studio/cli.py", "live", scene]
        if reuse:
            cmd.append("--reuse-gpu")
        env = dict(os.environ, PRISMA_WEBGPU_STILLS="0")
        start = perf_counter_ns()
        result = subprocess.run(cmd, cwd=ROOT, text=True, input=data, stdout=subprocess.PIPE,
                                env=env, check=True, timeout=300)
        wall = (perf_counter_ns() - start) / 1e6
        rows = list(map(json.loads, result.stdout.splitlines()))
        if len(rows) != len(paths) + 1 or not all(r["ok"] for r in rows):
            raise RuntimeError("incomplete session: " + str([r.get("error") for r in rows]))
        for i, row in enumerate(rows[1:]):
            if (row["device"] != "gpu" or row["fallback"] or row["adapter"] != adapter.name
                    or row["backend"] != adapter.backend or row.get("stream_restarted")
                    or row.get("stream_reused", False) != (reuse and i > 0)):
                raise RuntimeError("unexpected device or stream lifecycle")
        hashes = [sha256(p.read_bytes()).hexdigest() for p in paths]
        if hashes[0] != hashes[-1] or len(set(hashes)) != 4:
            raise RuntimeError("rotation or recovery of original lighting failed")
        return dict(reuse=reuse, wall_ms=wall, frames_ms=[r["total_ms"] for r in rows[1:]], hashes=hashes)


def measure(scene, photo, adapter):
    rows = []
    for i in range(6):
        for reuse in ((False, True) if i % 2 == 0 else (True, False)):
            row = session(scene, photo, reuse, adapter)
            if rows and row["hashes"] != rows[0]["hashes"]:
                raise RuntimeError(f"changed GPU image in {scene}, pair {i}")
            rows.append(dict(pair=i, **row))
    fresh, reused = ([r["wall_ms"] for r in rows if r["reuse"] == flag] for flag in (False, True))
    return dict(scene=scene, fresh_ms=median(fresh), reused_ms=median(reused),
                wins=sum(a < b for a, b in zip(reused, fresh)), rows=rows)


if __name__ == "__main__":
    adapter = device.probe_adapter()
    if adapter.reason or adapter.software or not adapter.name:
        raise SystemExit(adapter.reason or "an identified physical GPU is required")
    photo = json.loads((ROOT / "benchmarks/espresso/photo/studio.json").read_bytes())
    photo.pop("textures", None)
    cases = [measure(scene, photo, adapter)
             for scene in ("examples/studio/mill.json", "benchmarks/espresso/espresso.json")]
    print(json.dumps(dict(adapter=adapter.name, backend=adapter.backend, cases=cases)))
