"""Studio campaign: render, simulate and inspect suspended product films."""

from hashlib import sha256
import json
import sys
import math
from pathlib import Path
import subprocess
import tempfile

from atomic_output import write_once
from export import png
from model import count, read, require
from .quality import analyse, image_metrics
from .recipe import compile_recipe


def commands(jobs):
    p = jobs.add_parser(
        "campaign", help="render a product film or inspect a coupled suspension", allow_abbrev=False
    )
    p.add_argument("scene", help="campaign recipe JSON")
    p.add_argument(
        "--from-bottle",
        action="store_true",
        help="adapt a Studio fit --mode bottle or product --bottle recipe and save campaign.json",
    )
    p.add_argument("--out", required=True, help="new or empty directory")
    p.add_argument("--width", type=int, default=600)
    p.add_argument("--height", type=int, help="defaults to the 1200:1697 portrait gate")
    p.add_argument("--samples", type=int, default=2, help="spatial/shutter samples per pixel")
    p.add_argument("--refine", type=int, default=2, help="render subdivisions per cloth link")
    p.add_argument("--workers", type=int, default=0)
    p.add_argument("--inspect", action="store_true", help="offline 3D inspector at 0.5x, 1x, 1.5x mass")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--frames", help="comma-separated zero-based indices, e.g. 0,291,346")
    group.add_argument("--simulate", action="store_true", help="skip all beauty frames")
    p.add_argument("--progress", action="store_true", help="write progress to stderr")
    p.add_argument("--compare", help="compare with a previous report.json")


def exact(pipe, size):
    data = pipe.read(size)
    if len(data) != size:
        raise EOFError
    return data


def receive(pipe, recipe, width, height, selected, dest, inspect, progress=False):
    wanted = set(selected)
    states, images, binary, shape = [], {}, bytearray(), []
    while True:
        line = pipe.readline().decode("ascii").split()
        if not line:
            raise EOFError
        if line == ["end"]:
            break
        if line[0] == "mesh" and inspect:
            shape = list(map(int, line[1:]))
            cols, rows, points, triangles = shape
            binary.extend(exact(pipe, 12 * (points + triangles)))
        elif line[0] == "state":
            i = int(line[1])
            v = list(map(float, line[2:]))
            require(
                i == len(states) and len(v) == 45 and all(map(math.isfinite, v)), "invalid campaign state"
            )
            state = dict(
                frame=i,
                drop=v[0],
                velocity=v[1],
                support=int(v[2]),
                contacts=int(v[3]),
                penetration=v[4],
                strain=v[5],
                peak_strain=v[6],
                spring=v[7],
                reaction=v[8],
                bounds=v[9:13],
                particles=int(v[13]),
                pose=v[14:26],
                camera=v[26:38] + v[41:44],
                near_depth=v[38],
                base_px=v[39:41],
                quantum=v[44],
            )
            states.append(state)
            if progress and (not (i % max(1, recipe.frames // 20)) or i + 1 == recipe.frames):
                print(
                    f"campaign: state {i + 1}/{recipe.frames}, images written {len(images)}/{len(wanted)}",
                    file=sys.stderr,
                    flush=True,
                )
            if inspect and v[-1]:
                state["grid"] = len(binary)
                binary.extend(exact(pipe, cols * rows * 8 + 6 * state["particles"]))
        elif line[0] == "image":
            i = int(line[1])
            require(i in wanted and i not in images, "unexpected campaign frame")
            rgb = exact(pipe, width * height * 3)
            images[i] = image_metrics(rgb, width, height)
            write_once(dest / f"frame-{i:04d}.png", png(width, rgb, height))
        else:
            raise ValueError("unknown campaign packet")
    require(len(states) == recipe.frames and images.keys() == wanted, "incomplete film")
    metrics = analyse(states, images, recipe.shots, recipe.release, recipe.fps)
    return dict(metrics=metrics, states=states, images=images, shape=shape), binary


def solve(binary, recipe, options, selected, factor, dest, inspect, progress=False):
    w, h = options[:2]
    with tempfile.TemporaryFile() as request, tempfile.TemporaryFile() as errors:
        request.write(recipe.request(*options, selected, factor, inspect))
        request.seek(0)
        with subprocess.Popen([binary], stdin=request, stdout=subprocess.PIPE, stderr=errors) as worker:
            try:
                result = receive(worker.stdout, recipe, w, h, selected, dest, inspect, progress)
            except EOFError:
                result = None
            except BaseException:
                worker.kill()
                raise
            if worker.wait() or result is None:
                errors.seek(0)
                raise ValueError(
                    errors.read(2048).decode(errors="replace").strip() or "campaign interrupted"
                )
    return result


def simulate(binary, recipe, options, selected, dest, inspect, progress=False):
    takes = []
    for factor in [1, 0.5, 1.5] if inspect else [1]:
        if progress:
            print(f"campaign: {factor}x mass", file=sys.stderr, flush=True)
        take, mesh = solve(
            binary, recipe, options, selected if factor == 1 else [], factor, dest, inspect, progress
        )
        take["mass"] = recipe.mass * factor
        takes.append((take, mesh))
    return takes


def validate_compare(old, fps, frames):
    require(
        isinstance(old, dict)
        and old.get("schema") == "prisma.campaign/1"
        and (old.get("fps"), old.get("frames")) == (fps, frames)
        and isinstance(old.get("states"), list)
        and len(old["states"]) == frames
        and all(
            isinstance(s, dict) and type(s.get("drop")) in (int, float) and math.isfinite(s["drop"])
            for s in old["states"]
        )
        and isinstance(old.get("images"), dict)
        and all(
            isinstance(m, dict)
            and type(m.get("mean")) in (int, float)
            and math.isfinite(m["mean"])
            and isinstance(m.get("sha256"), str)
            for m in old["images"].values()
        ),
        "expected a matching campaign report and clock",
    )


def compare(report, old):
    return dict(
        same_inputs=report["input_sha256"] == old.get("input_sha256"),
        same_motion=all(
            all(a[k] == b.get(k) for k in ("pose", "velocity", "strain", "reaction"))
            for a, b in zip(report["states"], old["states"])
        ),
        max_drop_delta=max(abs(a["drop"] - b["drop"]) for a, b in zip(report["states"], old["states"])),
        images=[
            dict(
                frame=i,
                same_pixels=im["sha256"] == old["images"][str(i)]["sha256"],
                luma_delta=im["mean"] - old["images"][str(i)]["mean"],
            )
            for i, im in report["images"].items()
            if str(i) in old["images"]
        ],
    )


def execute(args, binary):
    require(binary.is_file(), "run make build/campaign first")
    data = read(args.scene)
    if args.from_bottle:
        from .bottle import from_studio

        data = from_studio(data)
    recipe = compile_recipe(data, Path(args.scene).parent)
    width = count(args.width, 16, 8192)
    height = count(round(width * 1697 / 1200) if args.height is None else args.height, 16, 8192)
    options = (
        width,
        height,
        count(args.samples, 1, 16),
        count(args.refine, 1, 4),
        count(args.workers, 0, 128),
    )
    selected = [] if args.simulate else list(range(recipe.frames))
    if args.frames is not None:
        selected = sorted({count(int(i), 0, recipe.frames - 1) for i in args.frames.split(",")})
    old = read(args.compare) if args.compare else None
    if args.compare:
        validate_compare(old, recipe.fps, recipe.frames)
    dest = Path(args.out)
    dest.mkdir(parents=True, exist_ok=True)
    require(not any(dest.iterdir()), "use a new or empty campaign directory")
    if args.from_bottle:
        write_once(dest / "campaign.json", (json.dumps(data, allow_nan=False, indent=2) + "\n").encode())
    takes = simulate(binary, recipe, options, selected, dest, args.inspect, args.progress)
    report = dict(
        schema="prisma.campaign/1",
        # Include the compiled geometry and RGBA, not filesystem paths,
        # requested frame subset, worker count or review-only mass variants.
        input_sha256=sha256(
            recipe.request(width, height, args.samples, args.refine, 0, [], 1, False)
        ).hexdigest(),
        samples=args.samples,
        refine=args.refine,
        quality=recipe.quality,
        fps=recipe.fps,
        frames=recipe.frames,
        width=width,
        height=height,
        height_mm=recipe.height_mm,
        cap=recipe.cap,
        interaction=recipe.interaction,
        release=recipe.release,
        shots=recipe.shots,
        **takes[0][0],
    )
    if old is not None:
        report["comparison"] = compare(report, old)
    if args.inspect:
        from .inspector import page

        report["variants"] = [dict(mass=t["mass"], **t["metrics"]) for t, _ in takes]
        write_once(dest / "inspector.html", page(report, takes))
    write_once(dest / "report.json", json.dumps(report, allow_nan=False, separators=(",", ":")).encode())
    result = dict(report=str(dest / "report.json"), rendered=len(selected), **report["metrics"])
    if args.from_bottle:
        result["recipe"] = str(dest / "campaign.json")
    return result
