"""Temporal sampling and camera paths for Photoreal animation."""

from bisect import bisect_right
from fractions import Fraction
from math import ceil, hypot

from atomic_output import staged, write_once
from model import fields, number, require, vector


def frame_count(start, end, fps):
    # Decide the half-open frame count in decimal input units so floating-point
    # rounding cannot accidentally put a frame on the exclusive endpoint.
    a, b, rate = (Fraction(str(x)) for x in (start, end, fps))
    return ceil((b - a) * rate)


def slice_times(center, duration, slices):
    for i in range(slices):
        time = center + duration * ((i + 0.5) / slices - 0.5)
        yield max(0, min(3600, time))


class CameraPath:
    def __init__(self, keys):
        require(isinstance(keys, list) and keys, "expected one or more camera keyframes")
        self.times, self.poses = [], []
        for key in keys:
            fields(key, "time eye target fov")
            time = number(key["time"], 0, 3600)
            require(not self.times or time > self.times[-1],
                    "camera keyframe times must increase")
            pose = (*vector(key["eye"]), *vector(key["target"]), number(key["fov"], 1, 150))
            self.check(pose)
            self.times.append(time)
            self.poses.append(pose)

    @staticmethod
    def check(pose):
        require(hypot(pose[0] - pose[3], pose[2] - pose[5]) > 0.01,
                "vertical or coincident camera on path")

    def sample(self, time):
        if time <= self.times[0]:
            return self.poses[0]
        if time >= self.times[-1]:
            return self.poses[-1]
        i = bisect_right(self.times, time) - 1
        if time == self.times[i]:
            return self.poses[i]
        a, b = self.times[i:i + 2]
        left, right = self.poses[i:i + 2]
        prev = self.poses[max(0, i - 1)]
        following = self.poses[min(len(self.poses) - 1, i + 2)]
        # Time-aware Catmull-Rom tangents, with zero velocity at the clamped ends.
        # Multiply each derivative by this segment's duration for the cubic.
        m0 = (b - a) / (b - self.times[i - 1]) if i else 0
        m1 = (b - a) / (self.times[i + 2] - a) if i + 2 < len(self.times) else 0
        u = (time - a) / (b - a)
        smooth = u * u * (3 - 2 * u)
        f, g = u * (1 - u) ** 2 * m0, -(1 - u) * u * u * m1
        pose = tuple(x + (y - x) * smooth + (y - p) * f + (n - x) * g
                     for p, x, y, n in zip(prev, left, right, following))
        self.check(pose)
        return (*pose[:6], max(1, min(150, pose[6])))


def frame_key(model, opts, engine):
    """Content identity for a take, including imported mesh and material dependencies."""
    import hashlib
    import json
    import os
    from pathlib import Path

    assets = list(model.imported.sources) if model.imported else []
    if model.imported:
        require(model.imported.unchanged(), "imported asset changed; reload the scene")
    photo = opts["photo"]
    if "hdri" in photo:
        assets.append(photo["hdri"])
    for _, values in sorted(photo.get("textures", {}).items()):
        assets.extend(values[k] for k in ("color", "roughness", "normal", "height") if k in values)
    selected = {k: v for k, v in opts.items() if k not in ("out", "resume", "shard", "shards", "profile")}
    if "width" in opts:
        selected["height"] = opts.get("height", opts["width"])
    if photo.get("oidn"):
        # A different filter can change every pixel despite identical
        # sampling. Track explicitly configured libraries for CPU resume
        # and device profiles. Do not try to reproduce the system loader.
        configured = os.environ.get("PRISMA_OIDN")
        selected["oidn_library"] = configured
        if configured and Path(configured).is_file():
            library = Path(configured).resolve()
            assets.append(library)
            siblings = {
                entry.resolve() for entry in library.parent.iterdir()
                if entry.name.startswith(("libOpenImageDenoise_core.", "libOpenImageDenoise_device_cpu."))
                and entry.is_file()
            }
            assets.extend(sorted(siblings))
    if "start" in selected:
        # Take identity is about pixels, not scheduling. Calibration keys
        # are separate and must still cover the machine and core count.
        selected.pop("workers", None)
        selected.update(device=opts.get("device", "cpu"), shutter=float(opts.get("shutter", .5)),
                        slices=opts.get("slices", 8), temporal=opts.get("temporal", False),
                        vertex_history=opts.get("vertex_history", False),
                        allow_software=opts.get("allow_software", False))
        for name in ("start", "end", "fps"):
            selected[name] = float(selected[name])
    digest = hashlib.sha256(model.serialized)
    digest.update(json.dumps(selected, sort_keys=True, allow_nan=False).encode())
    # Include the worker's recipe compiler, generators and image encoders.
    scripts = sorted(Path(__file__).resolve().parent.glob("*.py"))
    for path in [engine, *scripts, *assets]:
        with Path(path).open("rb") as f:
            checksum = hashlib.sha256()
            for block in iter(lambda: f.read(1024 * 1024), b""):
                checksum.update(block)
            digest.update(checksum.digest())
    if model.imported:
        require(model.imported.unchanged(), "imported asset changed while hashing")
    return digest.hexdigest()


def resume_records(folder, key, frames):
    """Accept only complete, byte-verified frames. Never replace existing files."""
    from hashlib import sha256
    import json

    entries = []
    for path in folder.iterdir():
        if staged(path.name):
            # Other workers can be linking and unlinking their temporary
            # files concurrently. Do not follow or delete stale names.
            require(not path.is_symlink() and (path.is_file() or not path.exists()),
                    "unsafe staged entry")
            continue
        require(path.is_file() and not path.is_symlink(), "unsafe resume entry")
        entries.append(path)
    manifest = folder / "take.json"
    expected = {"key": key, "frames": frames}
    if not entries:
        try:
            write_once(manifest, json.dumps(expected).encode())
            return {}
        except FileExistsError:
            pass  # Concurrent shard began the take. Verify its identity below.
    require(not manifest.is_symlink() and manifest.is_file() and
            json.loads(manifest.read_text()) == expected, "resume take mismatch")
    done = {}
    for path in entries:
        if path == manifest:
            continue
        require(path.suffix in (".png", ".json") and path.stem.startswith("frame-")
                and path.stem[6:].isdigit(), "unexpected resume file")
        i = int(path.stem[6:])
        require(i < frames and path.stem == f"frame-{i:04d}", "invalid resume frame")
        if i in done:
            continue
        receipt = path.with_suffix(".json")
        png = path.with_suffix(".png")
        require(not png.is_symlink() and not receipt.is_symlink() and png.is_file(),
                "incomplete resume frame")
        if not receipt.exists():
            # A crash can occur after the atomic PNG link but before its
            # receipt. Recompute and compare it; never trust it on its own.
            continue
        require(receipt.is_file(), "invalid frame receipt")
        entry = json.loads(receipt.read_text())
        require(isinstance(entry, dict) and entry.get("device") == "cpu"
                and entry.get("key") == key and type(entry.get("index")) is int and entry["index"] == i
                and entry.get("sha256") == sha256(png.read_bytes()).hexdigest(),
                "resume checksum mismatch")
        done[i] = entry["device"]
    return done
