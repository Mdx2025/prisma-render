"""Matched one-reflection control, including motion. No fallback speed claims."""

import argparse
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from check_gpu import compare

parser = argparse.ArgumentParser()
parser.add_argument("--allow-software", action="store_true")
parser.add_argument("--width", type=int, default=128)
parser.add_argument("--spp", type=int, default=4)
args = parser.parse_args()
with TemporaryDirectory() as tmp:
    cpu, gpu = Path(tmp) / "cpu.ppm", Path(tmp) / "gpu.ppm"
    original = Path("benchmarks/espresso/espresso.json")
    variant = Path(tmp) / "lacquer.json"
    patch = original.with_name("finish.jsonl").read_text().splitlines()[0]
    p = run(
        ["./prisma", "live", original],
        input=patch + "\n" + json.dumps({"save": str(variant)}) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    changes = list(map(json.loads, p.stdout.splitlines()))
    assert (
        len(changes) == 3
        and all(x["ok"] for x in changes)
        and changes[1]["bvh"] == "reuse"
    )
    for scene, t in ((original, 0), (original, 2.5), (variant, 0)):
        cmd = [
            "./prisma",
            "preview",
            scene,
            "--width",
            str(args.width),
            "--spp",
            str(args.spp),
            "--time",
            str(t),
        ]

        def draw(path, *flags):
            result = run([*cmd, *flags, "--out", path], capture_output=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            return json.loads(result.stdout)

        reference = draw(cpu, "--workers", "4")
        actual = draw(
            gpu, "--webgpu", *(["--allow-software"] if args.allow_software else [])
        )
        if actual["fallback"]:
            assert (
                args.allow_software
                and actual["compute_readback_ms"] is None
                and actual["total_ms"] is None
            )
        for key in (
            "parts",
            "shapes",
            "triangles",
            "bounds_mm",
            "spp",
            "width",
            "depth",
        ):
            assert reference[key] == actual[key]
        quality = compare(cpu, gpu, args.width, True)
        print(
            json.dumps(
                dict(
                    scene=scene.stem,
                    width=args.width,
                    spp=args.spp,
                    depth=1,
                    time=t,
                    adapter=actual["adapter"],
                    fallback=actual["fallback"],
                    quality=quality,
                )
            )
        )
        if t == 2.5 and args.width == 128 and args.spp == 4:
            clear = cpu.read_bytes()
            cpu.unlink()
            gpu.unlink()
            plume = json.dumps(
                dict(base=[-6, 70, 70], height=90, density=3.3, seconds=1.5)
            )
            draw(cpu, "--vapor", plume)
            draw(
                gpu,
                "--webgpu",
                "--vapor",
                plume,
                *(["--allow-software"] if args.allow_software else []),
            )
            assert (
                clear != cpu.read_bytes()
                and compare(cpu, gpu, args.width, True)["mae"] < 0.5
            )
        cpu.unlink()
        gpu.unlink()

    # A progressive draw must preserve the sums across every checkpoint.
    # Compare to independent fresh-process renders, including a partial batch.
    root = Path(tmp)
    command = [
        "./prisma",
        "preview",
        "benchmarks/espresso/espresso.json",
        "--webgpu",
        "--width",
        "47",
        *(["--allow-software"] if args.allow_software else []),
    ]

    def render(name, spp, *flags, ok=True):
        path = root / name
        result = run(
            [*command, "--spp", str(spp), "--out", path, *flags], capture_output=True
        )
        meta = json.loads(result.stdout)
        assert (result.returncode == 0) == meta[
            "ok"
        ] == ok and path.is_file() == ok, meta
        return meta

    if actual["fallback"]:
        command.remove("--allow-software")
        error = render("refused.ppm", 1, ok=False)
        assert "Software adapter" in error["error"]
        command.append("--allow-software")
    collision = render("steps/004.ppm", 5, "--progressive", root / "steps", ok=False)
    assert "checkpoint" in collision["error"] and not (root / "steps").exists()
    results = render("last.ppm", 5, "--progressive", root / "steps")
    assert [row["spp"] for row in results["stages"]] == [1, 4]
    for stage in [*results["stages"], {"spp": 5, "path": root / "last.ppm"}]:
        n = stage["spp"]
        render(f"ref-{n}.ppm", n)
        assert Path(stage["path"]).read_bytes() == (root / f"ref-{n}.ppm").read_bytes()
    render("fail.ppm", 5, "--progressive", root / "steps", ok=False)
    assert sorted(p.name for p in (root / "steps").iterdir()) == ["001.ppm", "004.ppm"]
