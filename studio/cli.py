"""Prisma Studio. One-shot actions and a transactional JSON Lines editing session."""

import argparse
from contextlib import closing, nullcontext
from functools import partial
from hashlib import sha256
from statistics import median
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from atomic_output import write_once
from animation import CameraPath, frame_count, frame_key, resume_records, slice_times
import device
import export
import photo
import routing
from imported import SUFFIXES
from model import (
    Model,
    count,
    fields,
    number,
    parse,
    read,
    require,
    tokens,
    vector,
    LIMIT,
)

ROOT = Path(__file__).resolve().parents[1]
ERRORS = (ValueError, OSError, OverflowError, RecursionError)


def now():
    return time.perf_counter_ns()


def elapsed(start):
    return round((now() - start) / 1e6, 3)


def require_path(path):
    require(isinstance(path, str) and path, "expected output path")
    return path


def save(path, body):
    dest = Path(require_path(path))
    dest.parent.mkdir(parents=True, exist_ok=True)
    write_once(dest, body)
    return dict(path=path, bytes=len(body))


def vapor_settings(plume, t):
    fields(plume, "base height density", "seconds")
    return [
        *vector(plume["base"]),
        number(plume["height"], 1, 5000),
        number(plume["density"], 0, 10),
        number(plume.get("seconds", t), 0, 3600),
    ]


def edit(data, edits):
    require(isinstance(edits, dict) and edits, "expected nonempty edit map")
    result = data.copy()
    for key, value in edits.items():
        parts = key.split(".")
        target = result
        for i, part in enumerate(parts):
            if (
                isinstance(target, list)
                and part.isascii()
                and part.isdecimal()
                and int(part) < len(target)
            ):
                part = int(part)
            elif not isinstance(target, dict) or part not in target:
                raise ValueError("unknown path: " + key)
            if i == len(parts) - 1:
                target[part] = value
            else:
                require(isinstance(target[part], (dict, list)), "unknown path: " + key)
                target[part] = target[part].copy()
                target = target[part]
    return result


def differences(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(a.keys() | b.keys()):
            child = path + "." + key if path else key
            if key not in a or key not in b:
                yield child
            else:
                yield from differences(a[key], b[key], child)
    elif a != b:
        yield path


def document(path):
    """A scene document, or one that imports the given model file."""
    path = Path(path)
    if path.name.lower().endswith(SUFFIXES):
        require(path.is_file(), f"missing file: {path}")
        return {"version": 1, "import": path.name}
    return read(path)


def isolated_boxes(boxes, tolerance):
    """Any-hit broad phase, retaining scene order even above 4096 parts."""
    if len(boxes) < 2:
        return []

    def overlap(a, b):
        return (a[0] <= b[3] + tolerance and b[0] <= a[3] + tolerance
                and a[1] <= b[4] + tolerance and b[1] <= a[4] + tolerance
                and a[2] <= b[5] + tolerance and b[2] <= a[5] + tolerance)

    def tree(keys):
        bounds = [min(boxes[k][i] for k in keys) for i in range(3)]
        bounds.extend(max(boxes[k][i] for k in keys) for i in range(3, 6))
        if len(keys) <= 8:
            return bounds, keys, ()
        axis = max(range(3), key=lambda i: bounds[i+3] - bounds[i])
        keys.sort(key=lambda k: boxes[k][axis] + boxes[k][axis+3])
        mid = len(keys) // 2
        return bounds, (), (tree(keys[:mid]), tree(keys[mid:]))

    root = tree(list(boxes))

    def alone(key, a):
        stack = [root]
        while stack:
            bounds, keys, children = stack.pop()
            if overlap(a, bounds):
                for k in keys:
                    if k != key and overlap(a, boxes[k]):
                        return False
                stack.extend(children)
        return True

    return [k for k, a in boxes.items() if alone(k, a)]


class Session:
    stills = None

    def __init__(self, worker, folder=None, *, stills=None):
        """`folder` is where "import" looks; None keeps documents off the disk."""
        self.worker = worker
        self.stills = stills
        self.folder = folder
        self.time = 0

    def request(self, command, payload=None):
        self.worker.stdin.write((command + "\n").encode("ascii"))
        if isinstance(payload, device.Readback):
            payload.send(self.worker.stdin)
        elif payload is not None:
            self.worker.stdin.write(payload)
        self.worker.stdin.flush()
        reply = self.worker.stdout.readline().decode("ascii").strip()
        if reply.startswith("error "):
            raise ValueError(reply[6:])
        if reply.startswith("data "):
            n = int(reply[5:])
            data = self.worker.stdout.read(n)
            if len(data) != n:
                raise OSError("short worker reply")
            return data
        if not reply.startswith("ok "):
            raise OSError(self.ending())
        return reply.split()[1:]

    def ending(self):
        """Why the worker stopped answering."""
        try:
            code = self.worker.wait(timeout=5)
        except (AttributeError, subprocess.TimeoutExpired):
            return "worker terminated"
        if code in (-9, 137):
            return "worker terminated: the system stopped it, most likely out of memory"
        return f"worker terminated with status {code}"

    def update(self, data, t=0, *, skip_unchanged=False):
        start = now()
        previous = getattr(self, "model", None)
        same_scene = skip_unchanged and previous is not None and previous.data is data
        if same_scene and t == self.time and not previous.imported:
            return dict(**self.stats, bvh="reuse", native_ms=0, update_ms=elapsed(start))
        model = Model(data, t, previous, self.request, self.folder)
        # Simulation can change geometry without moving the parent transform.
        # Compare solids, since some non-rendered parents may move independently.
        if same_scene and model.imported is previous.imported and all(
            model.world[node.name] == previous.world[node.name]
            and node.shape == previous.nodes[node.name].shape for node in model.objects
        ):
            self.model, self.time = model, t
            return dict(**self.stats, bvh="reuse", native_ms=0, update_ms=elapsed(start))
        return self.adopt(model, t, start)

    def adopt(self, model, t, start):
        """Send a model to the worker. The old one stays if that fails."""
        mode, ms, tri, unique, *rest = self.request(model.command())
        bounds, extra = rest[:6], rest[6:]
        self.model, self.time = model, t
        notes = list(model.notes)
        if extra and int(extra[0]):
            notes.append(f"{extra[0]} shapes or images could not be read and were left out")
        self.stats = dict(
            parts=len(model.names()),
            materials=len(model.materials),
            plate_bores=model.holes,
            triangles=int(tri),
            shapes=int(unique),
            layout=extra[1] if len(extra) > 1 else "flat",
            **(dict(scratch_bytes=int(extra[2]), scratch_peak_bytes=int(extra[3])) if len(extra) > 3 else {}),
            bounds_mm=[round(float(x), 5) for x in bounds],
            **({"notes": notes} if notes else {}),
        )
        return dict(
            **self.stats, bvh=mode, native_ms=float(ms), update_ms=elapsed(start)
        )

    def inspection(self):
        values = [round(float(v), 5) for v in self.request("bounds")]
        nodes = self.model.names()
        require(len(values) == 6 * len(nodes), "incomplete bounds")
        boxes = {key: values[i * 6 : i * 6 + 6] for i, key in enumerate(nodes)}
        # Broad phase only. An isolated box proves a gap, but overlapping
        # projections are not evidence of contact between actual surfaces.
        tolerance = 0.05
        isolated = isolated_boxes(boxes, tolerance)
        return dict(
            **self.stats,
            time=self.time,
            parts_by_name=nodes,
            part_bounds_mm=boxes,
            isolated_aabbs=isolated,
            gap_tolerance_mm=tolerance,
        )

    def photo(self, options):
        return list(photo.settings(options, self.model.materials, self.model.imported))

    def action(self, cmd):
        fields(cmd, "", "set time inspect export render preview save animate adjust")
        require(
            cmd and (len(cmd) == 1 or set(cmd) == {"set", "time"}),
            "one action per request",
        )
        if "adjust" in cmd:
            from bottle import adjust

            return self.update(adjust(self.model.data, cmd["adjust"], request=self.request), self.time)
        if "set" in cmd or "time" in cmd:
            data = self.model.data
            if "set" in cmd:
                data = edit(data, cmd["set"])
            return self.update(data, cmd.get("time", self.time))
        if "inspect" in cmd:
            require(cmd["inspect"] is True, "inspect must be true")
            return self.inspection()
        if "save" in cmd:
            data = self.model.data
            if "import" in data and not os.path.isabs(data["import"]):
                # The document may land in another folder than its model.
                source = Path(self.folder) / data["import"]
                target = Path(require_path(cmd["save"])).parent
                data = {**data, "import": Path(os.path.relpath(source, target)).as_posix()}
            pretty = (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()
            return save(cmd["save"], pretty)
        if "export" in cmd:
            path = cmd["export"]
            require(
                isinstance(path, str) and path.endswith((".glb", ".obj")),
                "choose .glb or .obj",
            )
            require(
                self.model.imported is None,
                "this scene draws an imported model: export writes only parts made in Studio, "
                "so keep using the original file",
            )
            writer = export.glb if path.endswith(".glb") else export.obj
            start = now()
            result = save(path, writer(self.model, lambda i: self.request(f"mesh {i}")))
            return dict(**result, export_ms=elapsed(start))
        if "animate" in cmd:
            return self.animate(cmd["animate"])
        draft = "preview" in cmd
        return self.frame(cmd["preview" if draft else "render"], draft=draft)

    def profile(self, meta, packet_ms=0):
        if meta.get("fallback"):
            return None
        sampling, ingest, resolve, history, display = map(float, self.request("photo-profile"))
        return dict(cpu_sample_ms=round(sampling, 3), ingest_ms=round(ingest, 3),
                    resolve_ms=round(resolve, 3), temporal_ms=round(history, 3),
                    display_ms=round(display, 3), packet_ms=round(packet_ms, 3))

    def frame(self, opts, *, draft=False, view=None):
        """Use the same render policy for files and in-memory editor views."""
        fields(
            opts,
            "out" if view is None else "",
            "width height spp workers depth profile webgpu allow_software progressive vapor photo device auto_profile",
        )
        legacy_gpu = opts.get("webgpu", False)
        mode = opts.get("device", "cpu")
        require(mode in ("auto", "cpu", "gpu"), "device must be auto, cpu or gpu")
        require(not (legacy_gpu and "device" in opts), "use --device or --webgpu, not both")
        allow = opts.get("allow_software", False)
        require(
            type(legacy_gpu) is bool and type(allow) is bool
            and (legacy_gpu or mode == "gpu" or not allow),
            "allow_software requires --webgpu or --device gpu",
        )
        if self.model.imported and not legacy_gpu and "photo" not in opts and "depth" not in opts:
            # Imported materials are made for a path tracer, so use it.
            opts = {"spp": 8 if draft else 64, **opts, "photo": photo.daylight(self.model.imported)}
        # Import can select daylight Photoreal even without an explicit photo.
        fast_gpu = legacy_gpu or (mode != "cpu" and "photo" not in opts)
        w = count(opts.get("width", 512 if draft else 2048), 1, 16384)
        h = count(opts.get("height", w), 1, 8192 if "photo" in opts else 4096)
        spp = count(opts.get("spp", 1 if draft else 16))
        workers = count(opts.get("workers", 0), 0, 128)
        depth = count(opts.get("depth", 1 if draft or legacy_gpu else 2), 0, 2)
        extra = []
        if "photo" in opts:
            require(
                not legacy_gpu and "depth" not in opts,
                "Photoreal uses --device instead of --webgpu and bounces instead of depth",
            )
            require(spp <= 256 and w <= 8192, "invalid Photoreal budget")
            extra = self.photo(opts["photo"])
        profile = opts.get("profile", False)
        require(type(profile) is bool and (not profile or extra), "profile requires Photoreal")
        path = opts["out"] if view is None else "editor.png"
        require(
            isinstance(path, str) and path.endswith((".png", ".ppm", ".exr")),
            "choose .png, .ppm or .exr",
        )
        if "progressive" in opts:
            folder = opts["progressive"]
            require(
                fast_gpu and mode != "auto"
                and spp > 1
                and isinstance(folder, str)
                and folder
                and Path(folder).resolve() != Path(path).resolve()
                and not os.path.lexists(path),
                "progressive needs explicit Fast WebGPU, spp > 1 and fresh output paths",
            )
            # Checkpoints are durable outputs. A failed final link must not
            # leave a lower-spp image masquerading as the requested result.
            final = Path(path).resolve()
            if final.parent == Path(folder).resolve():
                require(
                    final.name.lower()
                    not in {f"{step:03}.ppm" for step in (1, 4, 16, 64) if step < spp},
                    "final path conflicts with a progressive checkpoint",
                )
        linear = path.endswith(".exr")
        if linear and extra:
            # Linear radiance never goes through OIDN or the display filter.
            extra = self.photo(dict(opts["photo"], oidn=False, denoise=False))
        require(not (legacy_gpu and linear), "EXR needs CPU linear pixels for Fast")
        vapor = [0, 0, 0, 1, 0, 0]
        if "vapor" in opts:
            vapor = vapor_settings(opts["vapor"], self.time)
        camera = [*(self.model.camera if view is None else view), *vapor]
        start = now()

        stills = self.stills
        if stills is not None and not (extra and mode == "gpu" and not profile):
            # A profiled or automatic render must not inherit a hot process
            # or compete with one left behind by a previous explicit render.
            stills.close()
            stills = None

        def gpu_render():
            if extra:
                device.check_memory(w, opts["photo"], linear, True, height=h)
                args = ["node", device.PHOTO_RUNNER, str(w), str(spp)]
                if profile:
                    args.append("--profile")
                prepare = now()
                packet = self.request(tokens(["photo-gpu", *camera, *extra]))
                packet_ms = elapsed(prepare)
                require(len(packet) >= 192, "incomplete Photoreal packet")
            else:
                args = ["node", ROOT / "examples/compute/studio.mjs", str(w), str(spp)]
                packet = self.request(tokens(["gpu", *camera]))
            if w != h:
                args.extend(["--height", str(h)])
            if allow:
                args.append("--allow-software")
            if "progressive" in opts:
                Path(folder).parent.mkdir(parents=True, exist_ok=True)
                args.extend(["--progressive", folder])
            size = w*h*device.stride(opts["photo"], linear) if extra else 0
            if stills is not None:
                body, meta = stills.push(packet, size, w, h, spp, allow)
            elif size > device.STREAM_BYTES:
                stream = device.PhotoStream(w, spp, 1, allow, h, profile)
                try:
                    body, meta = stream.push(packet, size)
                finally:
                    stream.close()
            else:
                result = subprocess.run(args, input=packet, capture_output=True,
                                        timeout=device.render_timeout())
                if result.returncode:
                    raise ValueError(device.process_error(result))
                header, _, body = result.stdout.partition(b"\n")
                meta = json.loads(header)
            require(isinstance(meta, dict) and type(meta.get("fallback")) is bool,
                    "invalid WebGPU response")
            require(not meta["fallback"] or allow, "WebGPU selected a software adapter")
            if meta["fallback"]:
                meta["compute_readback_ms"] = None
            if "auto_profile" in opts:
                calibration = opts["auto_profile"]
                require((meta.get("backend"), meta.get("adapter")) ==
                        (calibration.get("backend"), calibration.get("adapter")),
                        "adapter changed after calibration")
            if extra:
                develop = device.develop(opts["photo"], w, spp, linear, camera, extra, body, h)
                body = self.request(tokens(develop), body)
                if profile:
                    meta["stages"] = self.profile(meta, packet_ms)
                meta.update(integrator="photoreal", bounces=opts["photo"].get("bounces", 7),
                            denoise=bool(opts["photo"].get("denoise")) and not linear)
            require(len(body) == w * h * (12 if linear else 3), "incomplete WebGPU pixels")
            return body, meta

        def cpu_render():
            meta = {"backend": "cpu"}
            if extra:
                device.check_memory(w, opts["photo"], linear, False, height=h)
                meta = {"backend": "photoreal", "bounces": opts["photo"].get("bounces", 7)}
            body = self.request(tokens([
                *device.gate(w, h), ("photo-" if extra else "") + ("linear" if linear else "pixels"),
                w, spp, workers, depth, *camera, *extra,
            ]))
            if profile:
                meta["stages"] = self.profile(meta)
            if extra and opts["photo"].get("noise"):
                taken = int(self.request("photo-budget")[0])
                require(0 < taken <= w*h*spp, "invalid sample count")
                meta.update(samples_taken=taken, mean_spp=round(taken / (w*h), 3))
            return body, meta

        unsupported = ""
        if extra:
            unsupported = device.unsupported_photo(
                opts["photo"], photo.EXTENSIONS, self.model.imported
            )
            if workers and not unsupported:
                unsupported = "WebGPU does not support a CPU worker override"
        elif fast_gpu:
            if linear:
                unsupported = "Fast WebGPU cannot produce linear EXR pixels"
            elif workers or (depth != 1 and (mode == "auto" or "depth" in opts)):
                unsupported = "Fast WebGPU needs depth 1 and no worker override"
        if "auto_profile" in opts:
            require(mode == "auto" and extra and not linear
                    and view is None and "vapor" not in opts and not workers and spp <= 256,
                    "an auto profile needs Photoreal, PNG/PPM, auto, no vapor or workers")
            choice = routing.calibrated_choice(
                self, dict(width=w, height=h, spp=spp, photo=opts["photo"]), opts["auto_profile"], unsupported)
        elif legacy_gpu:
            require(max(w, h) <= 2048 and not unsupported,
                    "WebGPU needs both dimensions <= 2048, depth 1 and no worker override")
            choice = device.Choice("gpu")
            mode = "gpu"
        else:
            probe_options = {}
            if stills is not None:
                expected = w * h * device.stride(opts["photo"], linear)
                probe_options["probe"] = lambda: stills.probe(w, h, spp, expected, allow)
            choice = device.select(mode, w, spp, height=h, unsupported=unsupported, allow_software=allow,
                                   photoreal=bool(extra), **probe_options)
        if not extra and choice.device == "gpu":
            depth = 1  # Fast WebGPU has one reflected split.

        def fallback_cpu():
            nonlocal depth
            if not extra and "depth" not in opts:
                depth = 2 if not draft else 1
            return cpu_render()

        rgb, meta = device.render(mode, choice, fallback_cpu, gpu_render)
        render_ms = elapsed(start)
        require(len(rgb) == w * h * (12 if linear else 3), "incomplete pixels")
        encoding = now()
        body = (
            export.exr(w, rgb, h)
            if linear
            else (
                export.png(w, rgb, h)
                if path.endswith(".png")
                else f"P6\n{w} {h}\n255\n".encode() + rgb
            )
        )
        encoded = elapsed(encoding)
        writing = now()
        result = save(path, body) if view is None else {"png": body}
        if profile and meta.get("stages"):
            meta["stages"].update(encode_ms=encoded, write_ms=elapsed(writing))
        return dict(
            **result,
            requested_device=mode,
            width=w,
            height=h,
            spp=spp,
            **({} if extra else {"depth": depth}),
            **meta,
            render_ms=None if meta.get("fallback") else render_ms,
            total_ms=None if meta.get("fallback") else elapsed(start),
        )

    def animate(self, opts, *, pilot=None):
        begin = now()
        # A take creates its own stream. Do not reserve a second device
        # or keep the old still-image buffers while rendering the sequence.
        if self.stills is not None:
            self.stills.close()
        fields(opts, "out photo start end fps width spp",
               "height profile resident shutter slices workers camera vapor device allow_software resume shard shards temporal vertex_history auto_profile")
        profiling = opts.get("profile", False)
        require(type(profiling) is bool, "profile must be boolean")
        start, end = (number(opts[k], 0, 3600) for k in ("start", "end"))
        require(start < end, "start must be before end")
        fps = number(opts["fps"], 0.001, 1000)
        shutter = number(opts.get("shutter", 0.5), 0, 1)
        slices = count(opts.get("slices", 8))
        w = count(opts["width"], 1, 8192)
        h = count(opts.get("height", w), 1, 8192)
        spp = count(opts["spp"])
        workers = count(opts.get("workers", 0), 0, 128)
        require(spp % slices == 0, "spp must be divisible by slices")
        extra = self.photo(opts["photo"])
        camera = CameraPath(opts["camera"]) if "camera" in opts else None
        vapor = [0, 0, 0, 1, 0, 0]
        if "vapor" in opts:
            vapor = vapor_settings(opts["vapor"], start)
        timed_vapor = "vapor" in opts and "seconds" not in opts["vapor"]
        path = opts["out"]
        require(isinstance(path, str) and path, "expected output directory")
        folder = Path(path)
        require(not folder.is_symlink(), "animation output must be a directory, not a symlink")
        mode = opts.get("device", "cpu")
        allow = opts.get("allow_software", False)
        resume = opts.get("resume", False)
        require(type(allow) is bool and (not allow or mode == "gpu"),
                "allow_software requires --device gpu")
        resident = opts.get("resident", False)
        require(type(resident) is bool, "resident must be boolean")
        if resident:
            cfg = opts["photo"]
            require(mode == "gpu" and cfg.get("denoise") and cfg.get("detail")
                    and not cfg.get("oidn") and spp > 1,
                    "resident needs gpu, denoise and detail, no OIDN, and at least two samples")
            require(w*h <= 2560*1080, "resident film exceeds 2560 x 1080 pixels; use paged WebGPU")
        require(type(resume) is bool and not (resume and allow), "invalid resume mode")
        require(not resume or mode == "cpu", "resume requires fixed CPU rendering")
        require(spp <= 256 and w <= 8192, "invalid Photoreal budget")
        shards = count(opts.get("shards", 1), 1, 65536)
        shard = count(opts.get("shard", 0), 0, shards - 1)
        temporal = opts.get("temporal", False)
        vertices = opts.get("vertex_history", False)
        require(type(vertices) is bool and (not vertices or temporal), "vertex history requires temporal")
        history_start = "photo-history 2" if vertices else "photo-history 1"
        require(type(temporal) is bool and not (temporal and (resume or shards > 1)),
                "temporal needs adjacent frames in one uninterrupted take")
        frames = frame_count(start, end, fps)
        require(shards <= frames, "more shards than frames")
        unsupported = device.unsupported_photo(opts["photo"], photo.EXTENSIONS, self.model.imported)
        if workers:
            unsupported = "WebGPU does not support a CPU worker override"
        if "auto_profile" in opts:
            require(mode == "auto" and not workers and not resume and shards == 1,
                    "a take profile needs auto without workers, resume or shards")
            choice = routing.calibrated_choice(self, opts, opts["auto_profile"], unsupported)
        else:
            choice = device.select(mode, w, spp, height=h, unsupported=unsupported,
                                   allow_software=allow, photoreal=True)
        folder.mkdir(parents=True, exist_ok=True)
        if resume:
            key = frame_key(self.model, opts, ROOT / "build/studio")
            done = resume_records(folder, key, frames)
        else:
            require(not any(folder.iterdir()), "animation output directory must be empty")
            done = {}

        data, prior_time = self.model.data, self.time
        static = not self.model.imported and all(
            "motion" not in p and p.get("shape") not in ("cloth", "liquid", "ferrofluid", "membrane")
            for p in data["parts"].values()
        )
        reusable = static and not camera and not timed_vapor
        pending = False
        stream = None
        cached = None
        total_update = total_render = 0
        used = set()
        rendered = reused = skipped = 0
        software = False
        history = {}
        if temporal:
            self.request(history_start)
        try:
            for frame in (pilot[0] if pilot else range(shard, frames, shards)):
                center = start + frame / fps
                started = now()
                update_ms = render_ms = native_ms = encode_ms = 0
                if frame in done:
                    used.add(done[frame])
                    skipped += 1
                    output(ok=True, event="frame", frame=frame, time=center, resumed=True,
                           device=done[frame], path=str(folder / f"frame-{frame:04d}.png"))
                    continue

                def check_receipt(metadata):
                    require(metadata.get("resident", False) is resident, "unexpected GPU film type")
                    if "auto_profile" in opts:
                        profile = opts["auto_profile"]
                        require((metadata.get("backend"), metadata.get("adapter")) ==
                                (profile.get("backend"), profile.get("adapter")),
                                "adapter changed after calibration")

                def expose(gpu, pool=None):
                    nonlocal update_ms, native_ms, render_ms, pending, stream
                    device.check_memory(w, opts["photo"], False, gpu, temporal, h, slices)
                    if temporal and not gpu and choice.device == "gpu":
                        self.request(history_start)  # discard any failed-device history
                    if gpu and not stream:
                        stream = device.PhotoStream(w, spp, slices, allow, h, profiling, resident)
                    meta = {}
                    packet_ms = overlap = 0
                    inflight = None
                    for i, t in enumerate(slice_times(center, shutter / fps, slices)):
                        if not static:
                            update = self.update(data, t, skip_unchanged=True)
                            update_ms += update["update_ms"]
                            native_ms += update.get("native_ms", 0)
                        lens = self.model.camera.copy()
                        if camera:
                            pose = camera.sample(t)
                            lens[:6], lens[9] = pose[:6], pose[6]
                        if timed_vapor:
                            vapor[-1] = t
                        started_render = now()
                        if gpu:
                            view = [*lens, *vapor]
                            packet = self.request(tokens(["photo-gpu", *view, *extra]))
                            packet_ms += elapsed(started_render)
                            cfg = opts["photo"]
                            stride = 16 if resident else device.stride(cfg)
                            expected = w*h*stride if i+1 == slices else 0
                            # Only the main thread touches the native session. While
                            # Dawn owns one immutable packet it can prepare the next
                            # pose. Join before any subsequent write to the GPU pipe.
                            if inflight is not None:
                                check_receipt(inflight.result()[1])
                                inflight = None
                            if pool is not None and not expected and len(packet) <= (128 << 20):
                                inflight = pool.submit(stream.push, packet, 0)
                                overlap += 1
                            else:
                                body, meta = stream.push(packet, expected)
                                check_receipt(meta)
                            del packet
                            if expected:
                                if resident:
                                    meta["overlapped_slices"] = overlap
                                    args = [*device.gate(w, h), "photo-resolved", w, spp, *view, *extra]
                                else:
                                    args = device.develop(cfg, w, spp, False, view, extra, body, h, slices)
                                rgb = self.request(tokens(args), body)
                        else:
                            pending = True
                            rgb = self.request(tokens([*device.gate(w, h), "photo-slice", i, slices,
                                                       w, spp, workers, 2,
                                                       *lens, *vapor, *extra]))
                            if i+1 < slices:
                                require(rgb == ["slice"], "expected shutter slice acknowledgement")
                            else:
                                pending = False
                        render_ms += elapsed(started_render)
                    if profiling:
                        meta["stages"] = self.profile(meta, packet_ms)
                    if opts["photo"].get("noise"):
                        taken = meta.get("samples_taken") if gpu else int(self.request("photo-budget")[0])
                        require(type(taken) is int and 0 < taken <= w*h*spp, "invalid shutter sample count")
                        meta.update(samples_taken=taken, mean_spp=round(taken / (w*h), 3))
                    require(isinstance(rgb, bytes) and len(rgb) == w*h*3, "incomplete shutter pixels")
                    return rgb, meta

                def expose_gpu():
                    # Join on every exit (including a failed scene update). The
                    # stream's watchdog still guards each upload separately.
                    if (resident and slices > 1 and os.environ.get("PRISMA_WEBGPU_OVERLAP", "1") == "1"
                            and (device.available_memory() or 0) >= (1 << 30)):
                        from concurrent.futures import ThreadPoolExecutor
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            return expose(True, pool)
                    return expose(True)

                if cached is not None:
                    if pilot:
                        rgb, meta = cached
                    else:
                        png, meta = cached
                    reused += 1
                else:
                    rgb, meta = device.render(mode, choice, lambda: expose(False), expose_gpu)
                    if choice.device == "gpu" and meta["device"] == "cpu":
                        # No slice from a failed device may enter the CPU frame.
                        choice = device.Choice("cpu", meta["device_fallback"])
                        if stream:
                            stream.close()
                            stream = None
                    encoding = now()
                    png = None if pilot else export.png(w, rgb, h)
                    encode_ms = elapsed(encoding)
                    rendered += 1
                    if reusable:
                        cached = (rgb if pilot else png), meta
                software |= bool(meta.get("fallback"))
                used.add(meta["device"])
                if pilot:
                    pilot[1](frame, rgb, meta)
                    total_update += update_ms
                    total_render += render_ms
                    continue
                writing = now()
                dest = folder / f"frame-{frame:04d}.png"
                if resume and dest.exists():
                    require(dest.is_file() and not dest.is_symlink() and dest.read_bytes() == png,
                            "unsealed frame checksum mismatch")
                    result = dict(path=str(dest), bytes=len(png))
                else:
                    result = save(str(dest), png)
                if resume:
                    receipt = dict(key=key, index=frame, sha256=sha256(png).hexdigest(), device=meta["device"])
                    save(str(dest.with_suffix(".json")), json.dumps(receipt).encode())
                if profiling and not software:
                    # A reused PNG incurred no rendering or filter work.
                    stages = {} if reusable and reused else dict(meta["stages"])
                    stages.update(update_native_ms=round(native_ms, 3), encode_ms=encode_ms,
                                  write_ms=elapsed(writing))
                    meta = dict(meta, stages=stages)
                output(ok=True, event="frame", frame=frame, time=center, **result, **meta,
                       reused=bool(reusable and reused), update_ms=round(update_ms, 3),
                       render_ms=None if software else round(render_ms, 3),
                       total_ms=None if software else elapsed(started))
                total_update += update_ms
                total_render += render_ms
        finally:
            try:
                if stream:
                    stream.close()
                if pending:
                    self.request("photo-cancel")
                if temporal:
                    accepted, moving, *tracked = self.request("photo-history 0")
                    history = dict(temporal=True, reprojected_pixels=int(accepted),
                                   moving_pixels=int(moving))
                    if vertices:
                        history.update(vertex_history=True, mapped_pixels=int(tracked[0]))
            finally:
                restored = self.update(data, prior_time, skip_unchanged=True)
        return dict(
            event="animation", backend="photoreal", requested_device=mode,
            device=next(iter(used)) if len(used) == 1 else "mixed", software=software,
            device_fallback=choice.reason, rendered=rendered, reused=reused, resumed=skipped,
            shard=shard, shards=shards, out=path, frames=rendered+reused+skipped, width=w, height=h, spp=spp,
            start=start, end=end, fps=fps, shutter=shutter, slices=slices,
            update_ms=round(total_update, 3), render_ms=None if software else round(total_render, 3),
            **history, restore_ms=restored["update_ms"], total_ms=None if software else elapsed(begin),
        )


def benchmark(session, args):
    """Warm scene, fresh output. Never pool different adapters or time emulation."""
    count(args.runs, 2, 100)
    options = {
        k: v for k, v in vars(args).items()
        if k in ("width", "height", "spp", "workers", "depth", "device") and v is not None
    }
    if args.photo:
        options["photo"] = read(args.photo)
    timings, hashes = [], set()
    with tempfile.TemporaryDirectory() as folder:
        for i in range(args.runs + 1):
            path = Path(folder) / f"frame-{i}.png"
            shot = session.action({"preview": dict(out=str(path), **options)})
            identity = tuple(shot.get(k) for k in ("device", "backend", "adapter", "device_fallback"))
            if not i:
                first = identity
            require(first == identity, "device changed during benchmark; retry with a fixed device")
            require(shot["total_ms"] is not None, "cannot benchmark a software adapter")
            hashes.add(sha256(path.read_bytes()).hexdigest())
            path.unlink()
            if i:
                timings.append(shot["total_ms"])
    require(len(hashes) == 1, "non-deterministic output")
    return dict(
        **{k: shot[k] for k in ("requested_device", "device", "backend", "adapter",
                                "device_fallback", "width", "height", "spp", "depth", "bounces") if k in shot},
        workers=(options.get("workers") or "auto") if shot["device"] == "cpu" else None,
        ms=timings,
        median_ms=round(median(timings), 3),
        sha256=hashes.pop(),
    )


def output(**result):
    print(json.dumps(result, separators=(",", ":"), allow_nan=False), flush=True)


class CommandParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = CommandParser(description=__doc__, allow_abbrev=False)
    jobs = parser.add_subparsers(dest="job", required=True)
    import author

    jobs.add_parser("devices", help="check the optional WebGPU adapter without rendering")
    from campaign import commands
    commands(jobs)
    author.commands(jobs)
    for name in (
        "validate",
        "import",
        "benchmark",
        "calibrate",
        "calibrate-take",
        "inspect",
        "diff",
        "live",
        "set",
        "export",
        "preview",
        "render",
        "animate",
    ):
        p = jobs.add_parser(name, allow_abbrev=False)
        p.add_argument("scene")
        if name == "live":
            p.add_argument("--sessions", action="store_true", help="use versioned document JSON Lines")
            p.add_argument("--reuse-gpu", action="store_true",
                           help="keep one WebGPU process for explicit Photoreal GPU requests")
        if name == "diff":
            p.add_argument("other")
        if name == "set":
            p.add_argument("path")
            p.add_argument(
                "value", help="JSON value; quote material names as JSON strings"
            )
        if name in ("preview", "render", "export", "set", "import"):
            p.add_argument("--out", required=True)
        if name in ("preview", "render", "export", "inspect", "live", "benchmark"):
            p.add_argument("--time", type=float, default=0)
        if name in ("preview", "render", "benchmark", "calibrate", "animate", "calibrate-take"):
            p.add_argument("--height", type=int, help="pixel rows (default: width); vertical field of view")
        if name in ("preview", "render", "animate"):
            p.add_argument("--profile", action="store_true", help="report Photoreal frame stages")
        if name == "calibrate":
            p.add_argument("--time", type=float, default=0)
            p.add_argument("--out", required=True, help="new auto profile JSON")
            p.add_argument("--photo", required=True)
            p.add_argument("--runs", type=int, default=3)
            p.add_argument("--width", type=int, required=True)
            p.add_argument("--spp", type=int, required=True)
        if name == "export":
            p.add_argument("--bake-cloth", type=float, metavar="SECONDS")
            p.add_argument("--keys", type=int, help="cloth poses including t=0 (2..33)")
        if name in ("animate", "calibrate-take"):
            p.add_argument("--out", required=True)
            p.add_argument("--photo", required=True, metavar="SETTINGS.json")
            for key in ("start", "end", "fps"):
                p.add_argument("--" + key, type=float, required=True)
            for key in ("width", "spp"):
                p.add_argument("--" + key, type=int, required=True)
            if name == "animate":
                p.add_argument("--resident", action="store_true", default=None,
                               help="keep sample selection, exposure and spatial filtering on the GPU")
                p.add_argument("--device", choices=("auto", "cpu", "gpu"))
                p.add_argument("--allow-software", action="store_true")
                p.add_argument("--auto-profile", metavar="PROFILE.json",
                               help="use a calibration from calibrate-take with --device auto")
                p.add_argument("--resume", action="store_true", help="verify and resume a CPU take")
                p.add_argument("--shard", type=int, help="zero-based frame partition")
                p.add_argument("--shards", type=int, help="number of independent frame partitions")
                p.add_argument("--workers", type=int)
            else:
                p.add_argument("--runs", type=int, default=3)
            p.add_argument("--vertex-history", action="store_true", help="with --temporal, follow native mesh vertices")
            p.add_argument("--temporal", action="store_true", help="reproject rigid motion and filter illumination")
            p.add_argument("--shutter", type=float)
            p.add_argument("--slices", type=int)
            p.add_argument("--camera", metavar="PATH.json")
            p.add_argument("--vapor", help="world-space vapor JSON (seconds default to slice time)")
        if name in ("preview", "render"):
            p.add_argument(
                "--photo",
                metavar="SETTINGS.json",
                help="Photoreal path tracing; asset paths relative to working directory",
            )
            p.add_argument("--auto-profile", metavar="PROFILE.json",
                           help="use a matched prisma calibrate result with --device auto")
            p.add_argument("--webgpu", action="store_true")
            p.add_argument(
                "--vapor",
                help="world-space vapor: JSON base, height, density, optional seconds",
            )
            p.add_argument(
                "--progressive",
                metavar="NEW_DIRECTORY",
                help="save intermediate WebGPU PPMs",
            )
            p.add_argument("--allow-software", action="store_true")
        if name in ("preview", "render", "benchmark"):
            p.add_argument("--device", choices=("auto", "cpu", "gpu"),
                           help="render device (default cpu)")
        if name == "benchmark":
            p.add_argument("--photo", metavar="SETTINGS.json")
            p.add_argument("--runs", type=int, default=5)
        if name in ("preview", "render", "benchmark"):
            for key in ("width", "spp", "workers", "depth"):
                p.add_argument("--" + key, type=int)
    args = parser.parse_args()
    if args.job == "campaign":
        from campaign import execute
        output(ok=True, **execute(args, ROOT / "build/campaign"))
        return
    binary = ROOT / "build/studio"
    if args.job == "devices":
        adapter = device.probe_adapter()
        output(
            ok=True, default="cpu", worker_built=binary.is_file(),
            host_available_bytes=device.available_memory(), video_memory=device.video_memory(),
            gpu_available=not (adapter.reason or adapter.software),
            backend=adapter.backend, adapter=adapter.name, software=adapter.software,
            storage_limit_bytes=adapter.storage_limit_bytes, buffer_limit_bytes=adapter.buffer_limit_bytes,
            reason=adapter.reason or ("software adapter only" if adapter.software else ""),
        )
        return
    require(binary.is_file(), "run make build/studio first")
    reuse = args.job in ("live", "mcp") and (
        args.reuse_gpu or os.environ.get("PRISMA_WEBGPU_STILLS") == "1"
    )
    cache = closing(device.StillStream()) if reuse else nullcontext()
    if args.job == "mcp" and reuse:
        with cache as stills:
            return author.run(args, binary, partial(Session, stills=stills))
    if args.job in author.COMMANDS:
        return author.run(args, binary, Session)
    folder = Path(args.scene).parent
    if args.job == "import" and (
        args.scene.lower().endswith((".gltf", ".obj")) or not export.editable(args.scene)
    ):
        data, args.time = document(args.scene), 0
    elif args.job == "import":
        data, args.time = export.recipe(args.scene)
    else:
        data = document(args.scene)
    with subprocess.Popen(
        [binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker, cache as stills:
        session = Session(worker, folder, stills=stills)
        job = args.job
        docs = None
        if job == "live" and args.sessions:
            from sessions import Documents

            require(args.time == 0, "sessions start at time zero")
            docs = Documents()
            status = docs.request(session, dict(op="open", scene=data))
        else:
            status = session.update(data, getattr(args, "time", 0))
        if job == "live":
            output(ok=True, **status)
            while True:
                line = sys.stdin.buffer.readline(LIMIT + 1)
                if not line:
                    break
                try:
                    if len(line) > LIMIT:
                        while line and not line.endswith(b"\n"):
                            line = sys.stdin.buffer.readline(LIMIT + 1)
                        raise ValueError(f"input exceeds {LIMIT >> 30} GiB")
                    cmd = parse(line)
                    reply = session.action(cmd) if docs is None else docs.request(session, cmd, local=True)
                    output(ok=True, **(dict(content=reply) if isinstance(reply, list) else reply))
                except ERRORS as e:
                    output(ok=False, error=str(e))
            return
        if job == "import":
            status.update(session.action({"save": args.out}), time=args.time)
        elif job == "set":
            data = edit(session.model.data, {args.path: parse(args.value)})
            status = session.update(data)
            status.update(session.action({"save": args.out}))
        elif job == "diff":
            other = document(args.other)
            session.folder = Path(args.other).parent
            session.update(other)
            status = {"changed": list(differences(data, other))}
        elif job == "inspect":
            status.update(session.action({"inspect": True}))
        elif job == "benchmark":
            status.update(benchmark(session, args))
        elif job == "calibrate":
            cfg = dict(width=count(args.width, 1, 8192), spp=count(args.spp, 1, 256),
                       photo=read(args.photo))
            if args.height is not None:
                cfg["height"] = count(args.height, 1, 8192)
            session.photo(cfg["photo"])
            profile = routing.calibrate(session, cfg, args.runs)
            status.update(save(args.out, json.dumps(profile, indent=2).encode()))
            status.update(profile)
        elif job == "export":
            if args.bake_cloth is None:
                require(args.keys is None, "--keys needs --bake-cloth")
                status.update(session.action({"export": args.out}))
            else:
                from cloth_export import bake

                require(args.out.endswith(".glb"), "cloth animation needs .glb")
                keys = 17 if args.keys is None else args.keys
                start = now()
                status.update(save(args.out, bake(session, args.bake_cloth, keys)))
                status.update(cloth_keys=keys, export_ms=elapsed(start))
        elif job in ("animate", "calibrate-take"):
            opts = {
                k: v for k, v in vars(args).items()
                if k not in ("scene", "job") and v is not None
            }
            opts["photo"] = read(opts["photo"])
            if "camera" in opts:
                opts["camera"] = read(opts["camera"])
            if "vapor" in opts:
                opts["vapor"] = parse(opts["vapor"])
            if job == "calibrate-take":
                target = opts.pop("out")
                runs = opts.pop("runs")
                profile = routing.calibrate(session, opts, runs)
                status.update(save(target, json.dumps(profile, indent=2).encode()))
                status.update(profile)
            else:
                if "auto_profile" in opts:
                    opts["auto_profile"] = read(opts["auto_profile"])
                status = dict(setup_ms=status["update_ms"], **session.action({job: opts}))
        elif job in ("preview", "render"):
            opts = {
                k: v
                for k, v in vars(args).items()
                if k
                in (
                    "out",
                    "width",
                    "height",
                    "spp",
                    "workers",
                    "depth",
                    "webgpu",
                    "auto_profile",
                    "device",
                    "allow_software",
                    "progressive",
                    "profile",
                    "vapor",
                    "photo",
                )
                and v is not None
            }
            if "auto_profile" in opts:
                opts["auto_profile"] = read(opts["auto_profile"])
            if "photo" in opts:
                opts["photo"] = read(opts["photo"])
            if "vapor" in opts:
                opts["vapor"] = parse(opts["vapor"])
            status.update(session.action({job: opts}))
        output(ok=True, **status)


if __name__ == "__main__":
    try:
        main()
    except ERRORS as error:
        output(ok=False, error=str(error))
        sys.exit(1)
