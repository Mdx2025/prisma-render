"""Matched neutral CPU control. Prepare shared static GLBs and measure Studio."""

import argparse
from hashlib import sha256
import gzip
import json
from pathlib import Path
from statistics import median
import struct
import subprocess
from time import perf_counter
from zipfile import ZIP_DEFLATED, ZipFile

from studies import ROOT, STUDIES, Session, Scene
import export

REFERENCE_SEED = 229  # Same independent reference seed as cycles.py, not the measured prefix.
CASES = ("clock", "field", "bubble", "chocolate", "dew", "forest", "wish", "portrait")
CLAY = dict(color=[0.35, 0.35, 0.35], rough=0.55, metal=0)


def static_glb(raw):
    # Nodes store the sampled transforms already. Remove tracks and Studio source
    # so no reader replays them or substitutes a private version of the geometry.
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + size])
    for k in ("extras", "animations"):
        doc.pop(k, None)
    header = json.dumps(doc, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    rest = raw[20 + size :]
    return (
        struct.pack("<4sIII4s", b"glTF", 2, 20 + len(header) + len(rest), len(header), b"JSON")
        + header
        + rest
    )


def model(name, session, folder):
    if name == "portrait":
        chart = folder / "chart.ppm"
        chart.write_bytes(gzip.decompress((ROOT / "examples/portrait/mira.ppm.gz").read_bytes()))
        packed = folder / "mira.mesh"
        subprocess.run([ROOT / "build/bust", chart, packed], check=True)
        blob = packed.read_bytes()
        pose = 0
        s = Scene(eye=[627, -587, 2910], target=[627, -587, 205], fov=29)
        s.material("clay", **CLAY)
        s.part("head", "sphere", "clay", radius=10)
        session.update(s.data)
        raw = export.glb(session.model, lambda _: blob)
        cam = s.data["camera"]
        triangles = struct.unpack_from("<I", blob, 4)[0]
    else:
        scene, _, pose = STUDIES[name]()
        scene = json.loads(json.dumps(scene))
        scene["materials"] = dict.fromkeys(scene["materials"], CLAY)
        cam = scene["camera"]
        triangles = session.update(scene, pose)["triangles"]
        raw = export.glb(session.model, lambda i: session.request(f"mesh {i}"))
    blob = static_glb(raw)
    (folder / f"{name}.glb").write_bytes(blob)
    return dict(camera=cam, pose=pose, triangles=triangles, sha256=sha256(blob).hexdigest())


def measure(name, session, folder, cfg, case):
    # Run both readers on identical, unextended glTF 2.0 geometry.
    info = session.update(dict(version=1, camera=case["camera"], **{"import": f"{name}.glb"}))
    assert info["triangles"] == case["triangles"], (name, info)
    assert not info.get("notes"), (name, info)
    timings = []
    for i, spp in enumerate([cfg["spp"]] * (1 + cfg["repeat"]) + [cfg["reference"]]):
        path = folder / f"{name}-prisma-{i}.exr"
        shot = dict(
            width=cfg["width"],
            spp=spp,
            workers=cfg["threads"],
            out=str(path),
            device="cpu",
            photo=dict(
                bounces=cfg["bounces"],
                # The 32-sample estimate must not be a prefix of its own reference.
                seed=REFERENCE_SEED if i == cfg["repeat"] + 1 else 0,
                gain=1,
                lights=[],
                hdri=str(folder / "gray.hdr"),
                energy=True,
                floor_radius=0,
                denoise=False,
            ),
        )
        start = perf_counter()
        result = session.frame(shot)
        elapsed = 1000 * (perf_counter() - start)
        assert result["device"] == "cpu" and path.is_file()
        if 1 <= i <= cfg["repeat"]:
            timings.append(elapsed)
    return dict(ms=timings, median_ms=median(timings))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--width", default=192, type=int)
    parser.add_argument("--spp", default=16, type=int)
    parser.add_argument("--reference", default=128, type=int)
    parser.add_argument("--repeat", default=3, type=int)
    parser.add_argument("--threads", default=4, type=int)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    args = parser.parse_args()
    if args.repeat < 3 or not 1 <= args.spp < args.reference <= 256:
        parser.error("use at least three repeats and 1 <= spp < reference <= 256")
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    # An explicit constant environment avoids the workbench fallback softbox.
    (root / "gray.hdr").write_bytes(
        b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 4 +X 8\n"
        + bytes((2, 2, 0, 8, 136, 160, 136, 160, 136, 160, 136, 126)) * 4
    )
    options = dict(
        width=args.width,
        spp=args.spp,
        bounces=4,
        repeat=args.repeat,
        reference=args.reference,
        threads=args.threads,
    )
    cases = {}
    results = {}
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        session = Session(worker, root)
        for name in args.cases:
            case = cases[name] = model(name, session, root)
            print(name, case["triangles"], case["sha256"], flush=True)
            results[name] = measure(name, session, root, options, case)
            print(name, results[name], flush=True)
    with ZipFile(root / "controls.zip", "x", compression=ZIP_DEFLATED, compresslevel=2) as archive:
        archive.writestr("control.json", json.dumps(dict(options=options, cases=cases)))
        for name in args.cases:
            archive.write(root / (name + ".glb"), name + ".glb")
    with ZipFile(root / "prisma.zip", "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "prisma.json", json.dumps(dict(options=options, cases=cases, stats=results,
                                            reference_seed=REFERENCE_SEED))
        )
        for name in args.cases:
            for i in (args.repeat, args.repeat + 1):
                path = root / f"{name}-prisma-{i}.exr"
                archive.write(path, path.name)


if __name__ == "__main__":
    main()
