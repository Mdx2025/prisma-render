"""Collect full-size WebGPU originals, or inspect the captures off the GPU machine."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
import subprocess
import sys

from quality import ROOT, compare

CASES = ("Field", "Lens", "Wish", "Tide", "Bloom")


def build_identity():
    return {
        "shader_sha256": sha256((ROOT / "examples/compute/photo.wgsl").read_bytes()).hexdigest(),
        "worker_sha256": sha256((ROOT / "build/studio").read_bytes()).hexdigest(),
    }


def verify(info, name, picture):
    meta = info["result"]
    if (
        not meta["ok"]
        or info["status"] != 0
        or meta.get("notes")
        or meta["device"] != "gpu"
        or meta["requested_device"] != "gpu"
        or meta["fallback"] is not False
        or meta["integrator"] != "photoreal"
        or meta.get("noise")
        or meta["spp"] != 192
        or meta["width"] != 1080
        or Path(meta["path"]).name != name + ".png"
        or meta["bytes"] != picture.stat().st_size
        or info["sha256"] != sha256(picture.read_bytes()).hexdigest()
        or not 0 < meta["render_ms"] <= meta["total_ms"] <= info["process_ms"]
    ):
        raise ValueError(f"{name}: not a full-size hardware capture")


def shoot(folder, inputs):
    folder.mkdir(exist_ok=False, parents=True)
    identity = build_identity()
    for name in CASES:
        if build_identity() != identity:
            raise ValueError("worker or shader changed before capture")
        picture = folder / (name + ".png")
        start = perf_counter()
        job = subprocess.run(
            [sys.executable, ROOT / "studio/cli.py", "render", inputs / (name + ".json"),
             "--photo", inputs / (name + "-lit.json"), "--width", "1080", "--spp", "192",
             "--device", "gpu", "--out", picture],
            stdout=subprocess.PIPE, text=True,
        )
        elapsed = 1000 * (perf_counter() - start)
        if job.returncode:
            raise RuntimeError(job.stdout or "render did not complete")
        if build_identity() != identity:
            raise ValueError("worker or shader changed during capture")
        doc = dict(build=identity, process_ms=round(elapsed, 3), status=job.returncode,
                   result=json.loads(job.stdout), sha256=sha256(picture.read_bytes()).hexdigest())
        verify(doc, name, picture)
        (folder / (name + ".json")).write_text(json.dumps(doc, allow_nan=False, indent=2) + "\n")
        print(name, doc["result"]["render_ms"], flush=True)


def report(folder, reference):
    rows = []
    adapter = None
    identity = None
    for name in CASES:
        cpu, gpu = reference / (name + "-fixed.png"), folder / (name + ".png")
        doc = json.loads((folder / (name + ".json")).read_bytes())
        verify(doc, name, gpu)
        build = doc.get("build")
        # Legacy batches store session-level provenance in the study,
        # not inside their original receipts. Never mix batch formats.
        if rows and build != identity:
            raise ValueError("mixed worker or shader receipts")
        if build is not None:
            if (set(build) != {"worker_sha256", "shader_sha256"}
                    or any(not isinstance(s, str) or len(s) != 64
                           or any(c not in "0123456789abcdef" for c in s) for s in build.values())):
                raise ValueError("invalid capture identity")
            identity = build
        observed = doc["result"]["adapter"]
        if adapter is not None and adapter != observed:
            raise ValueError("adapter changed")
        adapter = observed
        rows.append(dict(case=name, cpu_sha256=sha256(cpu.read_bytes()).hexdigest(),
                         difference=compare(cpu, gpu, 1080), **doc))
    return dict(shots=rows)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--shoot", type=Path, help="directory from originals.py")
    mode.add_argument("--reference", type=Path, help="compare with fixed PNGs from quality.py")
    args = p.parse_args()
    if args.shoot:
        shoot(args.folder, args.shoot)
    else:
        print(json.dumps(report(args.folder, args.reference), indent=2, allow_nan=False))
