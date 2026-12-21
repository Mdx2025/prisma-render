"""Recompute the recorded statistics without running the renderer."""

from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
import sys


def check(condition, message):
    if not condition:
        raise ValueError(message)


def report(path):
    run = json.loads(path.read_text())
    root = Path(__file__).resolve().parents[2]
    print(run["cpu"], run["compiler"], run["python"], "cold ms:", run["cold_ms"])
    initial = run["initial"]
    check(
        initial["ok"] and initial["bvh"] == "build" and initial["plate_bores"] == 91,
        "scene",
    )
    check(initial["parts"] >= 127 and initial["materials"] >= 14, "assembly")
    for key, mode in (
        ("material", "reuse"),
        ("radius", "refit"),
        ("mechanism", "refit"),
        ("topology", "build"),
        ("preview_512_1", None),
        ("preview_512_4", None),
        ("glb", None),
    ):
        series = run["series"][key]
        check(series.get("bvh") == mode, key)
        for tag in ("round_trip", "native") if mode else ("round_trip",):
            block = series[tag]
            samples = block["ms"]
            check(len(samples) == (20 if mode else 10), key + " count")
            check(all(math.isfinite(x) and x >= 0 for x in samples), key + " values")
            check(round(median(samples), 3) == block["median"], key + " median")
            check(
                sorted(samples)[math.ceil(len(samples) * 0.95) - 1] == block["p95"],
                key + " p95",
            )
        if not mode:
            check(len(bytes.fromhex(series["sha256"])) == 32, key + " hash")
        print(key, series["round_trip"]["median"], series["round_trip"]["p95"])
    # A newer checkout can read old observations. Report drift, don't
    # present results for a different revision as a run of the local worker.
    files = dict(run["files"])
    files["benchmarks/espresso/espresso.json"] = run["source_sha256"]
    changed = []
    for name, digest in files.items():
        p = (root / name).resolve()
        check(root in p.parents, "expected repository path")
        if not p.is_file() or sha256(p.read_bytes()).hexdigest() != digest:
            changed.append(name)
    print("Changed since measurement:", ", ".join(changed) if changed else "none")


if __name__ == "__main__":
    report(
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).with_name("results.json")
    )
