"""Local MCP tools. No network listener, command execution or caller-supplied paths."""

from base64 import b64encode, b64decode
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from author import studies, study
from components import FAMILIES, fit_parts
from model import count, fields, LIMIT, number, parse, require
from sessions import Documents, native
from vision import Reference, coverage, fit, frame, review

VERSION = "2025-06-18"


def definitions(sessions=False, campaigns=False):
    subject = dict(type="string", enum=list(studies()))

    def tool(name, description, properties, required=()):
        return dict(
            name=name,
            description=description,
            inputSchema=dict(
                type="object",
                properties=properties,
                required=list(required),
                additionalProperties=False,
            ),
        )

    options = dict(
        device=dict(type="string", enum=["cpu", "auto", "gpu"], default="cpu",
                    description="CPU by default; gpu requires hardware, auto may fall back."),
        scene=dict(type="object", description="Studio JSON in mm. Supply either scene or subject."),
        subject=subject,
        set=dict(type="object", description="Optional patch keyed by existing dotted paths."),
        time=dict(type="number", minimum=0, maximum=3600),
        width=dict(type="integer", minimum=32, maximum=512),
        height=dict(type="integer", minimum=32, maximum=512, description="Image rows; defaults to width."),
    )
    tools = [
        tool(
            "prisma_study",
            "Get an editable Studio JSON scene in millimetres.",
            dict(subject=subject),
            ["subject"],
        ),
        tool(
            "prisma_fit",
            "Fit an upright silhouette from a base64 PNG. Returns editable geometry, not a 3D scan.",
            dict(
                png=dict(type="string"),
                side_png=dict(type="string", description="Optional right view for a hull or carton."),
                top_png=dict(type="string", description="Overhead view (+X right, -Z up), with side_png."),
                mode=dict(type="string", enum=["lathe", "loft", "hull", "inflate", "auto", "bottle", *FAMILIES]),
                height=dict(type="number", minimum=1, maximum=2000),
                guides=dict(type="array", items=dict(type="integer", minimum=0), minItems=2, maxItems=2,
                            description="Assisted bottle only: [cap edge, liquid line], zero-based rows from top."),
                elevation=dict(type="number", minimum=0, maximum=40),
                depth_ratio=dict(type="number", minimum=.02, maximum=5),
                threshold=dict(type="integer", minimum=1, maximum=255),
                studio_contour=dict(type="boolean", description="Single solid subject on a smooth background."),
            ),
            ["png"],
        ),
        tool(
            "prisma_reframe",
            "Edit a native scene and fit the camera to both front and side. Returns editable JSON and verified first-hit diagnostics.",
            {**{k: options[k] for k in ("scene", "subject", "set", "time", "width", "height")},
             "ground": dict(type="boolean", default=False),
             "occupancy": dict(type="number", minimum=0.1, maximum=0.95, default=0.82)},
        ),
        tool(
            "prisma_preview",
            "Check a scene or study, optionally edit, and return visibility and a Fast PNG. Time in seconds.",
            options,
        ),
        tool(
            "prisma_render",
            "Render a scene or study with fitted Photoreal tabletop lights. Time in seconds.",
            dict(**options, spp=dict(type="integer", minimum=1, maximum=64)),
        ),
    ]

    if campaigns:
        from campaign.workshop import PROPERTIES
        tools.append(tool(
            "prisma_campaign",
            "Preview a bundled product film on CPU. Returns recipe, frame, physical measurements "
            "and PNG. No caller paths. Default camera keeps the original edit.",
            PROPERTIES, ["product"],
        ))
    if sessions:
        tools.append(tool(
            "prisma_session",
            "Open a native scene or study. Pass id and current revision on every later call. "
            "parts finds names by substring; brief adds dimensions and finishes. Use next as offset until null. get reads paths. "
            "edit accepts set, adjust, copy or finish. snapshot returns JSON. "
            "Only preview and render return images. Close when finished.",
            dict(op=dict(type="string", enum=["open", "parts", "brief", "get", "edit", "undo", "redo", "reframe",
                                              "snapshot", "preview", "render", "close"]),
                 id=dict(type="string"), revision=dict(type="integer", minimum=0),
                 query=dict(type="string", maxLength=64),
                 offset=dict(type="integer", minimum=0), limit=dict(type="integer", minimum=1, maximum=6),
                 paths=dict(type="array", items=dict(type="string"), minItems=1, maxItems=64),
                 reference=dict(type="object", description="prisma_fit arguments, instead of scene or subject."),
                 copy=dict(type="object", description="Static root source, fresh target and offset [x,y,z]."),
                 finish=dict(type="object", description="Part key part, fresh material name and change object."),
                 adjust=dict(type="object", description="cap_scale, cap_mm, level_mm or level_delta_mm with optional bottle name; "
                                                        "or turn in degrees around the target."),
                 occupancy=dict(type="number", minimum=.1, maximum=.95),
                 spp=dict(type="integer", minimum=1, maximum=64),
                 **{k: v for k, v in options.items() if k != "time"}),
            ["op"],
        ))
    return tools


def text(value):
    return dict(type="text", text=json.dumps(value, separators=(",", ":"), allow_nan=False))


def call(session, params, documents=None):
    name = params.get("name")
    args = params.get("arguments", {})
    if name == "prisma_campaign":
        from campaign.workshop import render
        preview = render(args)
        image = preview.pop("png")
        return [text(preview), dict(type="image", mimeType="image/png", data=image)]
    if name == "prisma_session" and documents is not None:
        result = documents.request(session, args)
        return result if isinstance(result, list) else [text(result)]
    if name == "prisma_study":
        fields(args, "subject")
        require(isinstance(args["subject"], str), "invalid subject")
        return [text(study(args["subject"]))]
    if name == "prisma_fit":
        fields(args, "png", "mode side_png top_png height threshold studio_contour elevation depth_ratio guides")
        require(type(args.get("studio_contour", False)) is bool, "expected boolean studio_contour")
        bottle = args.get("mode") == "bottle"
        family = args.get("mode") in FAMILIES
        require("guides" not in args or (bottle and isinstance(args["guides"], list)),
                "guides require a bottle and two supplied rows")
        require(family or not {"elevation", "depth_ratio"} & args.keys(), "expected a component family")
        require(not (args.get("mode") == "mug" and args.get("studio_contour")), "keep the handle opening")
        threshold = count(args.get("threshold", 10 if bottle else 32), 1, 255)

        def reference(key):
            encoded = args[key]
            require(isinstance(encoded, str), "expected a base64 PNG")
            raw = b64decode(encoded, validate=True)
            require(raw.startswith(b"\x89PNG\r\n\x1a\n"), "expected PNG bytes")
            return Reference(raw, threshold, studio_contour=bottle or args.get("studio_contour", False),
                             keep_rgb=bottle or family, isolate=family)

        front = reference("png")
        if family:
            scene, diagnostics = fit_parts(session, front, args.get("height", 150), args["mode"],
                                           elevation=args.get("elevation", 0), depth=args.get("depth_ratio"),
                                           side=reference("side_png") if "side_png" in args else None,
                                           top=reference("top_png") if "top_png" in args else None)
            return [text(scene), text(diagnostics)]
        if bottle:
            from bottle import fit_bottle

            require("side_png" not in args and "top_png" not in args, "bottle takes only a front view")
            scene, diagnostics = fit_bottle(session, front, args.get("height", 150), args.get("guides"))
            return [text(scene), text(diagnostics)]
        side = reference("side_png") if "side_png" in args else None
        top = reference("top_png") if "top_png" in args else None
        scene, _, diagnostics = fit(session, front, args.get("height", 150),
                                    args.get("mode", "lathe"), side=side, top=top)
        return [text(scene), text(diagnostics)]

    photo = name == "prisma_render"
    repair = name == "prisma_reframe"
    require(repair or name in ("prisma_preview", "prisma_render"), "unknown tool")
    optional = "ground occupancy height" if repair else ("device spp height" if photo else "device height")
    fields(args, "", "scene subject set width time " + optional)
    width = count(args.get("width", 256), 32, 512)
    height = count(args.get("height", width), 32, 512)
    spp = count(args.get("spp", 12 if photo else 2), 1, 64)
    t = number(args.get("time", 0), 0, 3600)
    require(("scene" in args) != ("subject" in args), "supply either scene or subject")
    scene = study(args["subject"]) if "subject" in args else args["scene"]
    require(isinstance(scene, dict) and isinstance(scene.get("parts"), dict), "expected scene")
    if "set" in args:
        from cli import edit

        scene = edit(scene, args["set"])
    native(scene)
    status = session.update(scene, t)
    if repair:
        ground = args.get("ground", False)
        require(type(ground) is bool, "ground must be boolean")
        occupancy = number(args.get("occupancy", 0.82), 0.1, 0.95)
        gate = (width, height) if width != height else None
        corrected = frame(session, ground, both_views=True, occupancy=occupancy, gate=gate)
        front = review(session, width=width, height=args.get("height"))
        _, side = coverage(session, width, side=True, height=args.get("height"))
        for view in (front, side):
            require(view["visible_pixels"] and not view["border_pixels"],
                    "subject not framed at verification resolution")
        return [text(corrected), text(dict(front=front, side=side))]
    with TemporaryDirectory() as d:
        path = Path(d) / "preview.png"
        mode = args.get("device", "cpu")
        options = dict(width=width, height=height, spp=spp, device=mode, out=str(path))
        if mode == "cpu":
            options["workers"] = 3
        if photo:
            from create import lighting, ROOT

            box = status["bounds_mm"]
            span = min(1200, max(2, max(b - a for a, b in zip(box, box[3:]))))
            if "subject" in args:
                from examples.create.studies import studio_lights

                config = studio_lights(args["subject"], scene, span)
            else:
                config = lighting(scene["camera"], span)
            # The HDR and config are bundled assets, not client paths.
            config["hdri"] = str(ROOT / config["hdri"])
            options.update(photo=config)
        result = session.action({"render" if photo else "preview": options})
        image = b64encode(path.read_bytes()).decode("ascii")
    # Keep the legacy square diagnostic grid for existing callers. An
    # explicit gate returns the centre-sampled mask of that exact rectangle.
    info = review(session, width=width, height=height) if "height" in args else review(session)
    info["render"] = {k: result[k] for k in (
        "width", "spp", "backend", "requested_device", "device", "adapter", "device_fallback", "render_ms",
        "stream_reused", "stream_restarted", "stream_restart_reason"
    ) if k in result}
    if "height" in args:
        info["render"]["height"] = result["height"]
    return [text(info), dict(type="image", mimeType="image/png", data=image)]


def serve(binary, session_type, sessions=False, campaigns=False):
    def reply(ident, **value):
        print(json.dumps(dict(jsonrpc="2.0", id=ident, **value), allow_nan=False), flush=True)

    documents = Documents() if sessions else None
    tools = {d["name"]: d for d in definitions(sessions, campaigns)}
    with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        session = session_type(worker)
        source = sys.stdin.buffer
        state = "new"
        while True:
            line = source.readline(LIMIT + 1)
            if not line:
                break
            if len(line) > LIMIT:
                while line and not line.endswith(b"\n"):
                    line = source.readline(LIMIT + 1)
                reply(None, error=dict(code=-32700, message=f"request exceeds {LIMIT >> 30} GiB"))
                continue
            try:
                request = parse(line)
            except (ValueError, RecursionError):
                reply(None, error=dict(code=-32700, message="invalid JSON"))
                continue
            if (
                not isinstance(request, dict)
                or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)
                or ("id" in request and type(request["id"]) not in (int, str))
            ):
                reply(None, error=dict(code=-32600, message="invalid request"))
                continue
            method = request["method"]
            if "id" not in request:
                if method == "notifications/initialized" and state == "initializing":
                    state = "ready"
                continue
            ident = request["id"]
            params = request.get("params", {})
            if not isinstance(params, dict):
                reply(ident, error=dict(code=-32602, message="invalid parameters"))
            elif method == "initialize" and state == "new":
                if not (
                    isinstance(params.get("protocolVersion"), str)
                    and isinstance(params.get("capabilities"), dict)
                    and isinstance(params.get("clientInfo"), dict)
                ):
                    reply(ident, error=dict(code=-32602, message="invalid initialization"))
                    continue
                reply(
                    ident,
                    result=dict(
                        protocolVersion=VERSION,
                        capabilities=dict(tools={}),
                        serverInfo=dict(name="prisma-studio", version="1.0"),
                    ),
                )
                state = "initializing"
            elif method == "ping":
                reply(ident, result={})
            elif state != "ready":
                reply(ident, error=dict(code=-32002, message="initialize first"))
            elif method == "tools/list":
                reply(ident, result=dict(tools=list(tools.values())))
            elif method == "tools/call":
                if not isinstance(params.get("name"), str) or params["name"] not in tools:
                    reply(ident, error=dict(code=-32602, message="unknown tool"))
                    continue
                try:
                    reply(ident, result=dict(content=call(session, params, documents)))
                except (ValueError, OSError, OverflowError, RecursionError) as e:
                    reply(ident, result=dict(isError=True, content=[text({"error": str(e)})]))
            else:
                reply(ident, error=dict(code=-32601, message="method not found"))
