"""Explicit, scene-specific calibration for Photoreal auto. No global cache."""

from dataclasses import asdict
from hashlib import sha256
import math
import os
from pathlib import Path
import platform
from statistics import median
from tempfile import TemporaryDirectory
from time import time

from animation import frame_count, frame_key
import device
from model import count, require


ROOT = Path(__file__).resolve().parents[1]
VERSION = 1


def fingerprint(session, opts, adapter):
    """Do not reuse results after a change of model, asset, build or adapter."""
    cfg = dict(
        photo=opts["photo"],
        width=opts["width"], height=opts.get("height", opts["width"]),
        spp=opts["spp"],
        time=float(session.time),
        adapter=asdict(adapter),
        version=VERSION,
        system=platform.platform(),
        cpu=platform.processor(),
        threads=os.cpu_count(),
        timeout_s=device.render_timeout(),
        batch_size=os.environ.get("PRISMA_WEBGPU_BATCH", "16"),
        page_kib=os.environ.get("PRISMA_WEBGPU_PAGE_KIB", "65536"),
    )
    if "start" in opts:
        cfg.update(start=opts["start"], end=opts["end"], fps=opts["fps"],
                   temporal=opts.get("temporal", False), slices=opts.get("slices", 8),
                   shutter=opts.get("shutter", .5), camera=opts.get("camera"),
                   vapor=opts.get("vapor"), vertex_history=opts.get("vertex_history", False))
    digest = sha256(frame_key(session.model, cfg, ROOT / "build/studio").encode())
    for name in ("kernel.mjs", "adaptive.mjs", "photo.mjs", "photo.wgsl", "pnpm-lock.yaml"):
        digest.update(sha256((device.PHOTO_RUNNER.parent / name).read_bytes()).digest())
    return digest.hexdigest()


def recommendation(profile, key, now):
    """Return a conservative CPU reason, or the empty string for a measured win."""
    if (
        not isinstance(profile, dict)
        or profile.get("key") != key
        or profile.get("version") != VERSION
    ):
        return "auto profile does not match this shot or adapter"
    if profile.get("software") is not False:
        return "auto requires a hardware profile"
    created = profile.get("created")
    if type(created) not in (int, float) or not 0 <= now - created <= 86400:
        return "auto profile expired"
    ms = [profile.get(tag + "_ms") for tag in ("cpu", "gpu")]
    if not all(
        isinstance(v, list)
        and 3 <= len(v) <= 21
        and all(type(t) in (int, float) and 0 < t < 1e12 for t in v)
        for v in ms
    ) or len(ms[0]) != len(ms[1]):
        return "auto profile lacks matched timings"
    error, share = profile.get("rmse"), profile.get("within_two")
    if (
        type(error) not in (int, float)
        or not 0 <= error <= 1
        or type(share) not in (int, float)
        or not 0.995 <= share <= 1
    ):
        return "auto profile failed the image tolerance"
    if median(ms[1]) > 0.9 * median(ms[0]):
        return "measured GPU saving below 10%"
    return ""


def pilot_indices(options):
    """Three poses, or a contiguous window for temporal history."""
    start, end, fps = (options[k] for k in ("start", "end", "fps"))
    require(0 <= start < end <= 3600 and .001 <= fps <= 1000, "invalid take interval")
    frames = frame_count(start, end, fps)
    return (list(range(min(frames, 6))) if options.get("temporal")
            else sorted({0, frames // 2, frames - 1}))


def calibrate(session, options, runs):
    count(runs, 3, 21)
    adapter = device.probe_adapter()
    require(
        not adapter.reason and not adapter.software,
        adapter.reason or "calibration needs hardware, not a software adapter",
    )
    key = fingerprint(session, options, adapter)
    indices = pilot_indices(options) if "start" in options else [0]
    timings = {"cpu": [], "gpu": []}
    hashes = {"cpu": {}, "gpu": {}}
    size = options["width"] * options.get("height", options["width"]) * 3
    errors = []
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for i in range(runs + 1):
            # Discard the first timing pair. Keep its RGB for comparison only.
            for tag in ("cpu", "gpu") if i % 2 else ("gpu", "cpu"):
                seen = []

                def observe(frame, pixels, meta):
                    require(meta["device"] == tag and not meta.get("fallback"), "device changed")
                    if tag == "gpu":
                        require(
                            (meta.get("adapter"), meta["backend"]) == (adapter.name, adapter.backend),
                            "adapter changed during calibration",
                        )
                    require(len(pixels) == size, "truncated calibration frame")
                    seen.append(frame)
                    digest = sha256(pixels).hexdigest()
                    require(hashes[tag].setdefault(frame, digest) == digest,
                            "unstable calibration output")
                    if not i:
                        (root / f"{tag}-{frame}").write_bytes(pixels)

                if "start" in options:
                    # One stream per pilot, not a new adapter on each sample.
                    info = session.animate(dict(options, out=str(root / "pilot"), device=tag),
                                           pilot=(indices, observe))
                else:
                    path = root / "shot.ppm"
                    info = session.frame(dict(options, out=str(path), device=tag))
                    observe(0, path.read_bytes().split(b"\n", 3)[3], info)
                    path.unlink()
                require(seen == indices, "incomplete calibration")
                if i:
                    timings[tag].append(info["render_ms"])
            if not i:
                for frame in indices:
                    square = within = 0
                    a, b = (root / f"cpu-{frame}"), (root / f"gpu-{frame}")
                    for x, y in zip(a.read_bytes(), b.read_bytes()):
                        delta = abs(x - y)
                        square += delta * delta
                        within += delta <= 2
                    errors.append((math.sqrt(square / size), within / size))
                    a.unlink()
                    b.unlink()
    require(
        key == fingerprint(session, options, device.probe_adapter()), "calibration inputs changed"
    )
    now = time()
    profile = dict(
        version=VERSION,
        created=now,
        key=key,
        software=False,
        backend=adapter.backend,
        adapter=adapter.name,
        width=options["width"], height=options.get("height", options["width"]),
        spp=options["spp"],
        sha256=hashes if "start" in options else {k: v[0] for k, v in hashes.items()},
        cpu_ms=timings["cpu"],
        gpu_ms=timings["gpu"],
        rmse=max(pair[0] for pair in errors),
        within_two=min(pair[1] for pair in errors),
    )
    if "start" in options:
        profile.update(pilot_frames=indices)
    reason = recommendation(profile, key, now)
    return dict(profile, recommendation="cpu" if reason else "gpu", reason=reason)


def calibrated_choice(session, opts, profile, unsupported):
    if unsupported:
        return device.Choice("cpu", unsupported)
    adapter = device.probe_adapter()
    if adapter.reason or adapter.software:
        return device.Choice("cpu", adapter.reason or "auto requires a hardware WebGPU adapter")
    reason = recommendation(profile, fingerprint(session, opts, adapter), time())
    if reason:
        return device.Choice("cpu", reason)
    # Re-check limits, never let a profile enable a software adapter.
    return device.select("gpu", opts["width"], opts["spp"], photoreal=True,
                         height=opts.get("height"), probe=lambda: adapter)
