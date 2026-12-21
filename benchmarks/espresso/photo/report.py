"""Recheck the archived display pixels and timings without either renderer."""

import hashlib
import json
import math
from pathlib import Path
from statistics import median
import struct
import zlib

from compare import bounds, metrics

HERE = Path(__file__).resolve().parent


def verified(row):
    data = (HERE / row["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError("digest mismatch: " + row["file"])
    return data


def pixels(row, width):
    # export.png emits one unfiltered RGB8 block. This only decodes that
    # exact format, not arbitrary PNG input.
    data = verified(row)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack_from(">IIBBBBB", data, 16) == (width, width, 8, 2, 0, 0, 0)
    size, tag = struct.unpack_from(">I4s", data, 33)
    assert tag == b"IDAT" and len(data) == 57 + size
    raw = zlib.decompress(data[41 : 41 + size])
    stride = 1 + width * 3
    assert len(raw) == stride * width and not any(raw[::stride])
    return b"".join(raw[i + 1 : i + stride] for i in range(0, len(raw), stride))


def report(filename, width):
    archive = json.loads((HERE / filename).read_text())
    config = json.loads(verified(archive["settings"]))
    assert config["bounces"] == archive["bounces"] == 8
    assert archive["crop_xyxy_exclusive"] == bounds(width)
    assert archive["width"] == archive["height"] == width
    models = ["original", "morning"] if width == 384 else ["morning"]
    assert [c["model"] for c in archive["controls"]] == models
    for control in archive["controls"]:
        ref = control["reference"]
        assert (ref["engine"], ref["spp"], ref["seed"]) == ("Cycles", 512, 761)
        reference = pixels(ref, width)
        print(
            control["model"],
            width,
            "· samples / median s / RGB MAE / crop MAE / RMSE"
            + (" / peak RSS MiB (Prisma upper bound)" if width == 1024 else ""),
        )
        samples = (64, 96, 128) if width == 384 else (64, 96, 112, 128)
        expected = [("Cycles", 64)] + [("Prisma", spp) for spp in samples]
        if control["model"] == "original":
            expected.extend(("Prisma", spp) for spp in (144, 192, 256))
        assert [(r["engine"], r["spp"]) for r in control["observations"]] == expected
        for row in control["observations"]:
            assert len(row["seconds"]) == row["threads"] == 3
            assert all(math.isfinite(t) and t > 0 for t in row["seconds"])
            assert median(row["seconds"]) == row["median"]
            assert row.get("width", width) == width
            actual = metrics(reference, pixels(row, width))
            for key, value in actual.items():
                assert math.isclose(value, row[key], rel_tol=1e-12), (row["file"], key)
            values = (row["median"], *actual.values())
            fields = [f"{n:.3f}" for n in values]
            if width == 1024:
                peaks = (
                    [row["blender_peak_kib"]]
                    if row["engine"] == "Cycles"
                    else [row["cli_peak_kib"], row["worker_peak_kib"]]
                )
                assert all(type(peak) is int and peak > 0 for peak in peaks)
                fields.append(f"{sum(peaks) / 1024:.1f}")
            print(f'{row["engine"]} {row["spp"]}', *fields)
        if "memory_probe" in control:
            m = control["memory_probe"]
            assert m["threads"] == 3 and m["spp"] == 64 and m["display_rgb_match"]
            assert all(
                m[k] > 0 for k in ("cli_peak_kib", "worker_peak_kib", "blender_peak_kib")
            )
            total = m["cli_peak_kib"] + m["worker_peak_kib"]
            print(
                f'Peak RSS (MiB): Prisma <= {total / 1024:.1f}, '
                f'Blender {m["blender_peak_kib"] / 1024:.1f}'
            )
    return archive


if __name__ == "__main__":
    small = report("results.json", 384)
    large = report("results-1024.json", 1024)
    for key in ("cpu", "settings", "warmup_runs", "bounces"):
        assert small[key] == large[key]
    for key in ("model", "mesh_instances", "triangles", "glb_sha256"):
        assert small["controls"][1][key] == large["controls"][0][key]
