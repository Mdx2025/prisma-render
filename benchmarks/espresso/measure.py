"""Measure a real JSONL session. All outputs go into a new temporary directory."""

from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import os
from statistics import median
from subprocess import Popen, PIPE, check_output
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "benchmarks/espresso/espresso.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def summary(samples):
    return {
        "median": round(median(samples), 3),
        "p95": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
        "ms": samples,
    }


def environment():
    cpu = platform.processor() or platform.machine()
    if Path("/proc/cpuinfo").is_file():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    files = [
        ROOT / "Makefile",
        ROOT / "prisma",
        ROOT / "examples/compute/stream.hpp",
        ROOT / "studio/presets.json",
        ROOT / "studio/main.cpp",
        *sorted(ROOT.glob("include/prisma/*.hpp")),
        *sorted(ROOT.glob("studio/*.hpp")),
        *sorted(ROOT.glob("studio/*.py")),
        Path(__file__).resolve(),
    ]
    return dict(
        cpu=cpu,
        compiler=check_output(
            [os.environ.get("CXX", "g++"), "--version"], text=True
        ).splitlines()[0],
        workers=4,
        files={str(p.relative_to(ROOT)): digest(p) for p in files},
    )


def benchmark(folder):
    start = perf_counter_ns()
    with Popen(
        [ROOT / "prisma", "live", SOURCE], stdin=PIPE, stdout=PIPE, text=True
    ) as session:
        initial = json.loads(session.stdout.readline())
        initial_ms = round((perf_counter_ns() - start) / 1e6, 3)
        assert initial["ok"]
        report = dict(
            **environment(),
            platform=platform.platform(),
            python=platform.python_version(),
            source_sha256=digest(SOURCE),
            worker_sha256=digest(ROOT / "build/studio"),
            cold_ms=initial_ms,
            initial=initial,
            series={},
        )

        def measure(name, requests, mode=None):
            wall = []
            native = []
            hashes = []
            for i, action in enumerate(requests):
                cmd = json.dumps(action, separators=(",", ":")) + "\n"
                start = perf_counter_ns()
                session.stdin.write(cmd)
                session.stdin.flush()
                reply = json.loads(session.stdout.readline())
                ms = round((perf_counter_ns() - start) / 1e6, 3)
                assert reply["ok"], reply
                if mode:
                    assert reply["bvh"] == mode, reply
                if i < 2:
                    continue  # two warm-ups per series
                wall.append(ms)
                if mode:
                    native.append(reply["native_ms"])
                if "path" in reply:
                    hashes.append(digest(Path(reply["path"])))
            series = {"round_trip": summary(wall)}
            if mode:
                series.update(bvh=mode, native=summary(native))
            if hashes:
                assert len(set(hashes)) == 1
                series["sha256"] = hashes[0]
            report["series"][name] = series
            print(
                name,
                series["round_trip"]["median"],
                series["round_trip"]["p95"],
                flush=True,
            )

        for name, key, first, last, mode in (
            ("material", "materials.chrome.rough", 0.095, 0.22, "reuse"),
            ("radius", "parts.boiler.radius", 53, 52, "refit"),
            ("topology", "parts.tray.rows", 7, 6, "build"),
        ):
            measure(
                name,
                [{"set": {key: last if i % 2 else first}} for i in range(1, 23)],
                mode,
            )
        measure(
            "mechanism", [{"time": 2.5 if i % 2 else 0} for i in range(1, 23)], "refit"
        )
        for spp in (1, 4):
            measure(
                f"preview_512_{spp}",
                [
                    {
                        "preview": {
                            "out": str(folder / f"{i}-{spp}.png"),
                            "width": 512,
                            "spp": spp,
                            "workers": 4,
                        }
                    }
                    for i in range(12)
                ],
            )
        measure("glb", [{"export": str(folder / f"{i}.glb")} for i in range(12)])
        assert (
            report["series"]["preview_512_1"]["sha256"]
            != report["series"]["preview_512_4"]["sha256"]
        )
        session.stdin.close()
        assert session.wait(timeout=5) == 0
        return report


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        results = benchmark(Path(tmp))
    with Path(sys.argv[1]).open("x") as dest:
        json.dump(results, dest, indent=2)
        dest.write("\n")
