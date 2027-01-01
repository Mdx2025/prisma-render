"""Command glue for authoring, review and reproducible CPU challenges."""

import json
import subprocess
from pathlib import Path
import sys

from components import FAMILIES
from model import read, require

COMMANDS = {
    "create": "start from one of eight editable studies",
    "fit": "build an initial shape from clean one to three silhouettes",
    "product": "fit clean references and make an editable product kit with a camera move",
    "review": "inspect framing, topology and reference overlap",
    "challenge": "save CPU results, timing, hashes, comparisons and a GLB",
    "mcp": "serve local modeling and render tools over standard input/output",
}


def commands(jobs):
    for name in COMMANDS:
        p = jobs.add_parser(
            name, allow_abbrev=False, help=COMMANDS[name], description=COMMANDS[name]
        )
        if name == "mcp":
            p.add_argument("--reuse-gpu", action="store_true",
                           help="keep one WebGPU process for explicit Photoreal GPU requests")
            p.add_argument("--campaign", action="store_true", help="enable CPU product film previews")
            p.add_argument("--sessions", action="store_true", help="enable versioned local documents")
            continue
        p.add_argument(
            "source",
            help=("study: " + ", ".join(studies()))
            if name == "create" and sys.argv[1:2] == ["create"]
            else ("reference image" if name in ("fit", "product") else "Studio JSON"),
        )
        p.add_argument("--out", required=name != "review")
        if name != "create":
            p.add_argument("--studio-contour", action="store_true",
                           help="fill the outer edges of one solid subject on a smooth backdrop")
        if name == "product":
            from product import arguments

            arguments(p)
            continue
        p.add_argument("--time", type=float, default=0)
        if name == "create":
            p.add_argument("--lighting", help="save a separate, fitted Photoreal rig")
        if name == "fit":
            p.add_argument("--height", type=float, default=150)
            p.add_argument("--mode", choices=("lathe", "loft", "hull", "inflate", "auto", "bottle", *FAMILIES), default="lathe")
            p.add_argument("--depth-ratio", type=float)
            p.add_argument("--guides", type=int, nargs=2, metavar=("CAP", "FILL"),
                           help="bottle only: two supplied row indices, counting from zero at the top")
            p.add_argument("--elevation", type=float, help="known camera pitch above horizontal in degrees")
        if name != "create":
            p.add_argument("--threshold", type=int, default=None if name == "fit" else 32)
            p.add_argument("--side", help="second silhouette from 90 degrees to camera right")
        if name in ("fit", "review"):
            p.add_argument("--top", help="overhead mask, +X right and -Z up")
        if name in ("review", "challenge"):
            p.add_argument("--reference")
        if name == "review":
            p.add_argument("--frame", action="store_true")
            p.add_argument("--ground", action="store_true")
        if name == "challenge":
            p.add_argument("--width", type=int, default=384)
            p.add_argument("--spp", type=int, default=8)
            p.add_argument("--workers", type=int, default=3)
            p.add_argument("--runs", type=int, default=3)
            p.add_argument("--min-iou", type=float, help="required front mask IoU, 0..1")
            p.add_argument("--min-side-iou", type=float, help="required right-view mask IoU, 0..1")
            p.add_argument("--photo")


def studies():
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from examples.create.studies import STUDIES

    return STUDIES


def study(name):
    require(isinstance(name, str) and name in studies(), "choose a study: " + ", ".join(studies()))
    from examples.create.studies import build

    # Normalize tuples just as if the scene had arrived on stdin.
    return json.loads(json.dumps(build(name), allow_nan=False))


def run(args, binary, session_type):
    from cli import output
    from vision import Reference, fit, frame, review

    if args.job == "mcp":
        from agent_stdio import serve

        return serve(binary, session_type, args.sessions, args.campaign)
    if args.job == "product":
        from product import assemble

        with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
            product = assemble(session_type(worker), args)
        return output(ok=True, **product)

    bottle = getattr(args, "mode", None) == "bottle"
    family = getattr(args, "mode", None) in FAMILIES
    require(bottle or getattr(args, "guides", None) is None, "guides require bottle mode")
    if family:
        require(not args.time, "fit a static component template before animating")
        require(not (args.mode == "mug" and args.studio_contour), "preserve the handle opening")
    elif args.job == "fit":
        require(args.elevation is None, "elevation needs a component template")
    if bottle:
        require(not (args.side or args.top or args.depth_ratio is not None or args.time),
                "bottle needs one front image, no depth override or motion")
    def reference(path):
        threshold = (10 if bottle else 32) if args.threshold is None else args.threshold
        return Reference(path, threshold, studio_contour=bottle or args.studio_contour, keep_rgb=bottle or family, isolate=family)

    ref = None
    side = reference(args.side) if getattr(args, "side", None) else None
    top = reference(args.top) if getattr(args, "top", None) else None
    if args.job == "create":
        data = study(args.source)
    elif args.job == "fit":
        ref = reference(args.source)
    else:
        data = read(args.source)
        if args.reference:
            ref = reference(args.reference)
    with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        session = session_type(worker)
        if family:
            from components import fit_parts

            data, diagnostics = fit_parts(session, ref, args.height, args.mode,
                                          elevation=args.elevation or 0, depth=args.depth_ratio,
                                          side=side, top=top)
            result = dict(session.stats, **diagnostics)
        elif bottle:
            from bottle import fit_bottle

            data, diagnostics = fit_bottle(session, ref, args.height, args.guides)
            result = dict(session.stats, **diagnostics)
        elif args.job == "fit":
            data, result, diagnostics = fit(
                session, ref, args.height, args.mode, args.depth_ratio, side, top, args.time
            )
            result.update(diagnostics)
        else:
            result = session.update(data, args.time)
        if args.job == "challenge":
            from challenge import measure

            result = measure(session, args, binary, ref, result, side)
        elif args.job == "review":
            require(
                bool(args.out) == (args.frame or args.ground),
                "use --out with --frame or --ground to write a corrected copy",
            )
            result = review(session, ref, deep=True, side=side, top=top)
            if args.out:
                frame(session, ground=args.ground)
                result = dict(
                    before=result,
                    after=review(session, ref, deep=True, side=side, top=top),
                    **session.action({"save": args.out}),
                )
        else:
            if args.job == "create" and args.lighting:
                from cli import save

                sizes = result["bounds_mm"]
                span = max(b - a for a, b in zip(sizes, sizes[3:]))
                require(
                    Path(args.out).resolve() != Path(args.lighting).resolve()
                    and not Path(args.out).exists(),
                    "use separate new scene and lighting paths",
                )
                from examples.create.studies import studio_lights

                rig = studio_lights(args.source, data, span)
                result["lighting"] = save(
                    args.lighting, (json.dumps(rig, indent=2) + "\n").encode()
                )
            result.update(session.action({"save": args.out}))
        output(ok=True, **result)
