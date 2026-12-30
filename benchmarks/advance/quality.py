"""Compare explicit adaptive budgets with fixed-sample Photoreal PNGs."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import struct
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
from cli import Session
from model import read


def decode(path, width):
    return decode_png(path.read_bytes(), width)


def decode_png(data, width, height=None):
    """Read the RGB8, filter 0 PNGs produced by Studio, checking every CRC."""
    height = width if height is None else height
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG")
    at, parts = 8, []
    while at < len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        block = data[at + 8 : at + size + 8]
        check = struct.unpack_from(">I", data, at + size + 8)[0]
        if zlib.crc32(kind + block) != check:
            raise ValueError("invalid checksum")
        if kind == b"IHDR" and block != struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0):
            raise ValueError("unexpected Studio RGB8 dimensions or format")
        if kind == b"IDAT":
            parts.append(block)
        at += size + 12
    raw = zlib.decompress(b"".join(parts))
    step = 1 + width * 3
    if len(raw) != step * height or any(raw[::step]):
        raise ValueError("unexpected PNG scanlines")
    return b"".join(raw[i + 1 : i + step] for i in range(0, len(raw), step))


def compare(ref, actual, width):
    original, sample = decode(ref, width), decode(actual, width)
    sse = outside = 0
    peak = 0
    for a, b in zip(original, sample):
        err = abs(a - b)
        sse += err * err
        outside += err > 2
        peak = max(peak, err)

    # Local contrast energy on each channel. This detects a blurred edge
    # even where the background dominates the global RMSE.
    def energy(data):
        return sum(
            abs(a - b)
            for k in (3, width * 3)
            for i, (a, b) in enumerate(zip(data, data[k:]))
            if k != 3 or i % (width * 3) < (width - 1) * 3
        )

    return dict(
        identical=original == sample,
        rmse=math.sqrt(sse / len(original)),
        max_error=peak,
        within_two=1 - outside / len(original),
        contrast_ratio=energy(sample) / max(1, energy(original)),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--job", nargs=2, type=Path, action="append", required=True)
    p.add_argument("--reference", type=Path, help="optional prior Studio PNG directory")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--spp", type=int, default=192)
    p.add_argument("--noise", type=float, default=0.06)
    p.add_argument("--edge-samples", type=int, default=64)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    print(json.dumps(dict(host=platform.platform(), args=vars(args)), default=str), flush=True)
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        for scene, photo in args.job:
            s = Session(worker, scene.parent)
            info = s.update(read(scene))
            settings = read(photo)
            if settings.get("noise") or info.get("notes"):
                raise ValueError("expected a complete fixed-sample reference")
            results = {}
            for tag in ("fixed", "adaptive"):
                output = args.out / f"{scene.stem}-{tag}.png"
                opts = (
                    {} if tag == "fixed" else dict(noise=args.noise, edge_samples=args.edge_samples)
                )
                result = s.frame(
                    dict(
                        photo=dict(settings, **opts),
                        device="cpu",
                        out=str(output),
                        width=args.width,
                        spp=args.spp,
                        workers=args.workers,
                    )
                )
                result.update(
                    sha256=sha256(output.read_bytes()).hexdigest(),
                    case=scene.stem,
                    tag=tag,
                    triangles=info["triangles"],
                )
                if tag == "fixed":
                    reference = output
                    if args.reference:
                        old = args.reference / (scene.stem + ".png")
                        result["previous"] = compare(old, output, args.width)
                        result["previous"]["file_identical"] = (
                            sha256(old.read_bytes()).hexdigest() == result["sha256"]
                        )
                else:
                    result["quality"] = compare(reference, output, args.width)
                    result["speedup"] = results["fixed"]["render_ms"] / result["render_ms"]
                print(json.dumps(result), flush=True)
                results[tag] = result


if __name__ == "__main__":
    main()
