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

from animation import frame_key
import device
from model import count, require


ROOT = Path(__file__).resolve().parents[1]
VERSION = 1


def fingerprint(session, opts, adapter):
    """Do not reuse results after a change of model, asset, build or adapter."""
    cfg = dict(
        photo=opts["photo"],
        width=opts["width"],
        spp=opts["spp"],
        time=float(session.time),
        adapter=asdict(adapter),
        version=VERSION,
        system=platform.platform(),
        cpu=platform.processor(),
        threads=os.cpu_count(),
        timeout_s=device.render_timeout(),
        page_kib=os.environ.get("PRISMA_WEBGPU_PAGE_KIB", "65536"),
    )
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


def calibrate(session, options, runs):
    count(runs, 3, 21)
    adapter = device.probe_adapter()
    require(
        not adapter.reason and not adapter.software,
        adapter.reason or "calibration needs hardware, not a software adapter",
    )
    key = fingerprint(session, options, adapter)
    timings = {"cpu": [], "gpu": []}
    images, hashes = {}, {}
    with TemporaryDirectory() as folder:
        for i in range(runs + 1):
            # Discard the first pair. Alternate order to limit warm-up bias.
            for tag in ("cpu", "gpu") if i % 2 else ("gpu", "cpu"):
                path = Path(folder) / "shot.ppm"
                info = session.frame(dict(options, out=str(path), device=tag))
                require(info["device"] == tag and not info.get("fallback"), "device changed")
                if tag == "gpu":
                    require(
                        (info.get("adapter"), info["backend"]) == (adapter.name, adapter.backend),
                        "adapter changed during calibration",
                    )
                pixels = path.read_bytes().split(b"\n", 3)[3]
                path.unlink()
                digest = sha256(pixels).hexdigest()
                require(hashes.setdefault(tag, digest) == digest, "unstable calibration output")
                if i:
                    timings[tag].append(info["render_ms"])
                images[tag] = pixels
    require(
        key == fingerprint(session, options, device.probe_adapter()), "calibration inputs changed"
    )
    size = options["width"] ** 2 * 3
    require(all(len(v) == size for v in images.values()), "truncated calibration frame")
    square = within = 0
    for a, b in zip(images["cpu"], images["gpu"]):
        delta = abs(a - b)
        square += delta * delta
        within += delta <= 2
    now = time()
    profile = dict(
        version=VERSION,
        created=now,
        key=key,
        software=False,
        backend=adapter.backend,
        adapter=adapter.name,
        width=options["width"],
        spp=options["spp"],
        sha256=hashes,
        cpu_ms=timings["cpu"],
        gpu_ms=timings["gpu"],
        rmse=math.sqrt(square / size),
        within_two=within / size,
    )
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
    return device.select("gpu", opts["width"], opts["spp"], photoreal=True, probe=lambda: adapter)
