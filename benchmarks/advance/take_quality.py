"""Compare two motion.py budgets for the same camera, shutter and frame indices."""

import argparse
from array import array
from hashlib import sha256
import json
from math import isclose, sqrt
from pathlib import Path
from statistics import median

from quality import decode_png


def open_take(folder, name):
    doc = json.loads((folder / f"{name}.json").read_bytes())
    options = json.loads((folder / f"{name}-options.json").read_bytes())
    info, frames = doc["info"], doc["frames"]
    options.pop("out")
    n = info["frames"]
    if (info["name"] != name or info["event"] != "animation" or not n
            or n != len(frames) or n != info["rendered"] or info["device"] != "cpu"
            or info["software"] or info["backend"] != "photoreal"
            or n != (options["end"] - options["start"]) * options["fps"]):
        raise ValueError(f"{name}: incomplete CPU take")
    for field in ("width", "spp", "fps", "start", "end", "shutter", "slices", "temporal"):
        if info.get(field, False) != options[field]:
            raise ValueError(f"{name}: inconsistent {field}")
    for i, f in enumerate(frames):
        if (not f["ok"] or f["event"] != "frame" or f["frame"] != i or f["device"] != "cpu"
                or f["reused"] or not isclose(f["time"], info["start"] + i / info["fps"])
                or not 0 < f["render_ms"] <= f["total_ms"] or f["update_ms"] < 0):
            raise ValueError(f"{name}: wrong frame {i}")
    if (len({f["sha256"] for f in frames}) != n
            or median(f["render_ms"] for f in frames) != info["render_median_ms"]
            or not isclose(sum(f["render_ms"] for f in frames), info["render_ms"], abs_tol=.001*n)):
        raise ValueError(f"{name}: inconsistent frames or timings")
    return options, info, frames


def read_frame(stream, row, width):
    # Bound the working set by a single compressed frame per run. Avoid
    # guessing frame boundaries from byte strings inside compressed data.
    n = row["bytes"]
    if not 0 < n <= 4 * width * width + 65536:
        raise ValueError("invalid frame length")
    data = stream.read(n)
    if len(data) != n or sha256(data).hexdigest() != row["sha256"]:
        raise ValueError(f"broken frame {row['frame']}")
    return decode_png(data, width)


def measure(reference, candidate, case):
    a, ia, fa = open_take(reference, case)
    b, ib, fb = open_take(candidate, case)
    high, low = a.pop("spp"), b.pop("spp")
    if a != b or not 0 < low < high:
        raise ValueError("use the same motion.py options except for a smaller candidate spp")
    width = a["width"]
    records = []
    previous = None
    with (reference / f"{case}.pngstream").open("rb") as src, \
            (candidate / f"{case}.pngstream").open("rb") as dst:
        for first, second in zip(fa, fb):
            fixed = read_frame(src, first, width)
            preview = read_frame(dst, second, width)
            error = array("h", (x - y for x, y in zip(fixed, preview)))
            rms = sqrt(sum(x*x for x in error) / len(error))
            delta = None
            if previous is not None:
                delta = sqrt(sum((x-y)**2 for x, y in zip(error, previous)) / len(error))
            records.append(dict(frame=first["frame"], rmse=rms,
                                max_error=max(max(error), -min(error)),
                                within_two=sum(abs(x) <= 2 for x in error) / len(error),
                                delta_rmse=delta, reference_ms=first["render_ms"],
                                candidate_ms=second["render_ms"],
                                reference_sha256=first["sha256"], candidate_sha256=second["sha256"]))
            previous = error
        if src.read(1) or dst.read(1):
            raise ValueError("unaccounted bytes after last frame")

    def times(info):
        return {k: info[k] for k in ("spp", "render_median_ms", "render_max_ms",
                                      "render_ms", "update_ms", "total_ms")}

    return dict(case=case, width=width, workers=a["workers"], fps=a["fps"],
                temporal=a["temporal"], slices=a["slices"], shutter=a["shutter"],
                reference=times(ia), candidate=times(ib),
                median_rmse=median(r["rmse"] for r in records),
                worst_rmse=max(r["rmse"] for r in records),
                median_within_two=median(r["within_two"] for r in records),
                worst_frame=max(records, key=lambda x: x["rmse"])["frame"],
                median_delta_rmse=(median(r["delta_rmse"] for r in records[1:])
                                   if len(records) > 1 else None), frames=records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("--case", default="field")
    args = p.parse_args()
    print(json.dumps(measure(args.reference, args.candidate, args.case), indent=2, allow_nan=False))
