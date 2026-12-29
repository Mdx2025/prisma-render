"""From one to three silhouettes to a portable product shot and camera take."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from animation import CameraPath, frame_count
from create import lighting, orbit
from components import FAMILIES, fit_parts
from model import count, number, require
from vision import Reference, coverage, fit, frame, review


def arguments(parser):
    parser.add_argument("--side", help="right silhouette")
    parser.add_argument("--revolve", action="store_true",
                        help="assume a rotationally symmetric product from one front view")
    parser.add_argument("--bottle", action="store_true",
                        help="fit separate cap, hollow glass and liquid from one studio image")
    parser.add_argument("--family", choices=FAMILIES, help="fit a single opaque product with editable parts")
    parser.add_argument("--elevation", type=float, help="known camera pitch for --family")
    parser.add_argument("--guides", type=int, nargs=2, metavar=("CAP", "FILL"),
                        help="bottle only: two supplied row indices, counting from zero at the top")
    parser.add_argument("--depth-ratio", type=float, help="assumed depth / width of a carton")
    parser.add_argument("--image-height", type=int, help="image rows; --height is the product height in mm")
    parser.add_argument("--top", help="overhead silhouette, requires --side")
    parser.add_argument("--threshold", type=int, help="edge contrast (bottle: 10, otherwise 32)")
    parser.add_argument("--height", type=float, default=150, help="height in mm")
    parser.add_argument(
        "--min-iou", type=float, default=0, help="require this IoU in every fit view"
    )
    parser.add_argument("--finish", choices=("matte", "lacquer", "metal"))
    parser.add_argument("--device", choices=("cpu", "auto", "gpu"), default="cpu")
    parser.add_argument("--width", type=int, default=384)
    parser.add_argument("--spp", type=int, default=16)
    parser.add_argument(
        "--frames", type=int, default=0, help="render camera frames too (default: recipe only)"
    )
    parser.add_argument("--fps", type=int, default=24)


def compose(session, scene, duration):
    # Keep the fit report tied to the orthogonal input views. Inspect the
    # perspective shot separately, including intermediate camera positions.
    lens = dict(scene["camera"], fov=29)
    focus = lens["target"]
    lens["eye"] = [focus[0], focus[1] + 14, focus[2] + 100]
    session.update(dict(scene, camera=lens), 0)
    scene = frame(session, ground=True, both_views=True, occupancy=0.78)
    lens = scene["camera"]
    attempts = []
    for _ in range(6):
        track = orbit(lens, duration, 65, 9)
        path = CameraPath(track)
        views = []
        for j in range(17):
            pose = path.sample(duration * j / 16)
            camera = dict(eye=list(pose[:3]), target=list(pose[3:6]), fov=pose[6])
            session.update(dict(scene, camera=camera), 0)
            _, stats = coverage(session, width=96)
            views.append([stats["visible_pixels"], stats["border_pixels"]])
        attempts.append(
            dict(empty=sum(not a for a, _ in views), clipped=sum(b > 0 for _, b in views))
        )
        if not any(attempts[-1].values()):
            session.update(dict(scene, camera=lens), 0)
            return track, attempts
        eye = [t + 1.17 * (e - t) for e, t in zip(lens["eye"], lens["target"])]
        lens = dict(lens, eye=eye)
    raise ValueError("product leaves the frame; change the input silhouettes")


def assemble(session, args):
    dest = Path(args.out)
    require(not os.path.lexists(dest), "choose a new kit directory")
    count(args.width, 1, 8192)
    count(args.spp, 1, 256)
    count(args.frames, 0, 3600)
    count(args.fps, 1, 120)
    number(args.min_iou, 0, 1)
    require(not args.revolve or not (args.side or args.top), "revolve takes a single front view")
    guides = getattr(args, "guides", None)
    require(args.bottle or guides is None, "guides require --bottle")
    require(not args.bottle or not (args.side or args.top or args.finish or args.revolve),
            "bottle takes one photograph and selects its own finishes")
    if args.family:
        require(not (args.revolve or args.bottle or args.finish),
                "family selects its own geometry and finishes")
        require(not (args.family == "mug" and args.studio_contour), "preserve the handle opening")
    else:
        require(args.elevation is None and args.depth_ratio is None, "use --family to set template options")
    if args.image_height is not None:
        count(args.image_height, 1, args.width)
    threshold = args.threshold if args.threshold is not None else (10 if args.bottle else 32)
    refs = [
        Reference(p, threshold, studio_contour=args.studio_contour or args.bottle,
                  keep_rgb=args.bottle or bool(args.family), isolate=bool(args.family)) if p else None
        for p in (args.source, args.side, args.top)
    ]
    require(refs[0] is not None, "missing front reference")
    finish = args.finish or "lacquer"
    if args.family:
        scene, fit_report = fit_parts(session, refs[0], args.height, args.family,
                                     elevation=args.elevation or 0, depth=args.depth_ratio,
                                     side=refs[1], top=refs[2])
        finish = args.family
    elif args.bottle:
        from bottle import fit_bottle

        scene, fit_report = fit_bottle(session, refs[0], args.height, guides)
        finish = "bottle"
    else:
        scene, _, fit_report = fit(
            session, refs[0], args.height, "lathe" if args.revolve else "auto",
            side=refs[1], top=refs[2], smooth_product_minimum=args.min_iou,
        )
        if args.revolve:
            fit_report.update(selected=dict(mode="lathe"), selection="requested rotational symmetry")
        material = dict(scene["materials"]["finish"])
        material.update(
            dict(
                matte=dict(rough=0.66),
                lacquer=dict(rough=0.29, coat=0.32),
                metal=dict(rough=0.22, metal=0.92),
            )[finish]
        )
        scene = dict(scene, materials={"finish": material})
    minimum = min(v for k, v in fit_report.items() if k.endswith("silhouette_iou"))
    require(minimum >= args.min_iou, f"worst silhouette IoU {minimum:.4f} below requested minimum")
    seconds = args.frames / args.fps if args.frames else 3
    # The CLI counts half-open times as exact decimal inputs. Rounding a
    # quotient up by one ULP must not invent an extra frame.
    if args.frames and frame_count(0, seconds, args.fps) > args.frames:
        seconds = math.nextafter(seconds, 0.0)
    track, attempts = compose(session, scene, seconds)
    shot = review(session, deep=True)
    lo, hi = shot["bounds_mm"][:3], shot["bounds_mm"][3:]
    span = max(b - a for a, b in zip(lo, hi))
    rig = lighting(session.model.data["camera"], min(1200, max(2, span)), [0.18, 0.18, 0.18])
    # Keep the kit self-contained, even outside the original repository.
    rig.pop("hdri", None)
    rig.update(gain=0.32, detail=True, floor_radius=min(99000, 12 * span))
    settings = dict(device=args.device, width=args.width, spp=args.spp, photo=rig)
    if args.image_height is not None:
        settings["height"] = args.image_height
        if args.image_height < args.width:
            rig["hide_panels"] = True
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as staging:
        kit = Path(staging) / "kit"
        kit.mkdir()

        def dump(name, data):
            (kit / name).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")

        session.action(dict(save=str(kit / "scene.json")))
        session.action(dict(export=str(kit / "model.glb")))
        dump("photo.json", rig)
        dump("camera.json", track)
        still = session.frame(dict(settings, out=str(kit / "hero.png")))
        still["path"] = "hero.png"
        if args.bottle:
            from bottle import adjust

            original = session.model.data
            for key, doc in [("before", original), ("after", adjust(original, {"cap_scale": .8}))]:
                turned = adjust(doc, {"turn": 45})
                dump(key + "-45.json", turned)
                session.update(turned)
                session.frame(dict(settings, out=str(kit / (key + "-45.png"))))
            session.update(original)
        take = dict(start=0, end=seconds, fps=args.fps, shutter=0.5, slices=math.gcd(4, args.spp))
        if args.frames:
            events = io.StringIO()
            with redirect_stdout(events):
                result = session.animate(
                    dict(settings, **take, out=str(kit / "frames"), camera=track)
                )
            require(result["frames"] == args.frames, "unexpected frame count")
            result["out"] = "frames"
            take["result"] = result
        hashes = {
            f.relative_to(kit).as_posix(): sha256(f.read_bytes()).hexdigest()
            for f in sorted(kit.rglob("*"))
            if f.is_file()
        }
        dump(
            "report.json",
            dict(
                fit=fit_report,
                finish=finish,
                framing=attempts,
                shot=shot,
                still=still,
                animation=take,
                sha256=hashes,
            ),
        )
        require(not os.path.lexists(dest), "kit destination appeared while rendering")
        kit.rename(dest)
    return dict(
        path=str(dest),
        fit=fit_report["selected"],
        worst_iou=minimum,
        frames=args.frames,
        triangles=shot["triangles"],
        warnings=shot["warnings"],
        still=still,
        animation=take,
        files=len(hashes) + 1,
    )
