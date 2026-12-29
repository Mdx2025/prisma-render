"""Integration checks for device-aware shutters, media, instancing and dynamics."""

import argparse
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_animation import KEYS, ROOT, Session, command, rgb_png, scene
import device
import routing
from cli import isolated_boxes
from create import Scene
from landscape import projected_sides, landscape, drift
from model import read


def check_routing(s):
    s.update(scene())
    shot = dict(width=48, spp=4, photo=dict(denoise=True))
    hardware = device.Adapter("", False, "vulkan", "board")
    key = routing.fingerprint(s, shot, hardware)
    sample = dict(
        version=1,
        key=key,
        created=10,
        software=False,
        cpu_ms=[10, 9, 11],
        gpu_ms=[8, 9, 42],
        rmse=0.2,
        within_two=0.999,
    )
    assert not routing.recommendation(sample, key, 11)
    for changed in [
        dict(software=True),
        dict(key="no"),
        dict(created=-90000),
        dict(within_two=0.994),
        dict(gpu_ms=[8, 9.001, 10]),
        dict(rmse=1.1),
        dict(gpu_ms=[0, 0, 0]),
        dict(gpu_ms=[1]),
    ]:
        assert routing.recommendation(dict(sample, **changed), key, 11), changed
    with patch.object(routing, "time", return_value=11), patch.object(
        device, "probe_adapter", return_value=hardware
    ):
        assert routing.calibrated_choice(s, shot, sample, "").device == "gpu"
        for other in (dict(shot, spp=8), dict(shot, photo={}), dict(shot, width=56)):
            assert routing.calibrated_choice(s, other, sample, "").device == "cpu"
    with patch.object(device, "probe_adapter", return_value=device.Adapter(software=True)):
        assert routing.calibrated_choice(s, shot, sample, "").device == "cpu"
        try:
            routing.calibrate(s, shot, 3)
            raise AssertionError("cannot calibrate a software adapter")
        except ValueError as e:
            assert "software" in str(e)
    print("PASS calibration gates: matched inputs, median gain, age, image quality and hardware")


def check_pilot(s, folder):
    """Exercise live shutter sampling and the decision separately; no GPU timings."""
    s.update(scene())
    options = dict(start=0, end=1, fps=9, width=24, slices=2, spp=4, photo=dict(seed=3))
    hardware = device.Adapter("", False, "vulkan", "test-only")
    path = folder / "pilot"
    record = []
    a = s.animate(dict(options, device="cpu", out=str(path)),
                  pilot=(routing.pilot_indices(options), lambda i, pixels, _: record.append((i, pixels))))
    assert a["rendered"] == 3 and [i for i, _ in record] == [0, 4, 8] and s.time == 0
    assert not list(path.iterdir()) and record[0][1] != record[1][1]
    assert routing.pilot_indices(dict(options, temporal=True)) == list(range(6))
    s.update(scene(False))
    repeated = []
    static = s.animate(dict(options, out=str(path)),
                       pilot=(routing.pilot_indices(options), lambda _, data, meta: repeated.append(data)))
    assert static["rendered"] == 1 and static["reused"] == 2
    assert len(repeated) == 3 and len(set(repeated)) == 1 and len(repeated[0]) == 24 * 24 * 3
    s.update(scene())

    def simulated(opts, *, pilot):
        # Use controlled pixel pairs and timing values solely to test routing.
        frames, accept = pilot
        tag = opts["device"]
        for frame in frames:
            meta = dict(device=tag, backend="vulkan", adapter="test-only", fallback=False)
            pixels = record[frames.index(frame)][1]
            if bad_frame and frame == 4 and tag == "gpu":
                pixels = bytes([255]) * len(pixels)
            accept(frame, pixels, meta)
        return dict(render_ms=20 if tag == "cpu" else 17)

    with patch.object(device, "probe_adapter", return_value=hardware), patch.object(
        s, "animate", side_effect=simulated
    ):
        bad_frame = False
        profile = routing.calibrate(s, options, 3)
        assert profile["recommendation"] == "gpu" and profile["pilot_frames"] == [0, 4, 8]
        assert routing.calibrated_choice(s, dict(options, shutter=.5), profile, "").device == "gpu"
        for changed in [dict(slices=1), dict(temporal=True), dict(fps=10), dict(camera=KEYS)]:
            assert routing.calibrated_choice(s, dict(options, **changed), profile, "").device == "cpu"
        bad_frame = True
        assert routing.calibrate(s, options, 3)["recommendation"] == "cpu"
    with patch.object(device, "probe_adapter", return_value=hardware), patch.object(
        device.PhotoStream, "push",
        return_value=(b"", dict(backend="vulkan", adapter="different", fallback=False)),
    ), redirect_stdout(StringIO()):
        report = s.animate(dict(options, device="auto", auto_profile=profile, out=str(path)))
        assert report["rendered"] == 9 and report["device"] == "cpu"
        assert "adapter changed" in report["device_fallback"]
    for frame, rgb in record:
        assert rgb_png(path / f"frame-{frame:04d}.png") == rgb
    with patch.object(device, "probe_adapter", return_value=device.Adapter(software=True)):
        try:
            routing.calibrate(s, options, 3)
            raise AssertionError("no software timing profiles")
        except ValueError as e:
            assert "software" in str(e)
    print("PASS actual pilot poses, mock timing gate, worst-frame veto and post-profile recovery")


def check_sources(worker, folder):
    import base64
    from check_scenes import FRONT, board, quad

    session = Session(worker, folder)
    image = folder / "outside.png"
    image.write_bytes(board())
    data = quad(
        images=[dict(uri=image.name)],
        textures=[dict(source=0)],
        materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))],
    )
    binary = folder / "outside.bin"
    binary.write_bytes(base64.b64decode(data["buffers"][0]["uri"].split(",")[1]))
    data["buffers"][0]["uri"] = binary.name
    path = folder / "source.gltf"
    path.write_text(json.dumps(data))
    scene = {"version": 1, "import": path.name, "camera": FRONT}
    session.update(scene)
    shot = dict(width=36, spp=4, photo=dict(floor_radius=0))
    hardware = device.Adapter("", False, "metal", "dummy")
    key = routing.fingerprint(session, shot, hardware)
    assert set(session.model.imported.sources) == {path, binary, image}
    from animation import frame_key
    worker_path = ROOT / "build/studio"
    maps = {"first": {"color": str(image)}, "second": {"normal": str(binary)}}
    def identity(textures, **changes):
        take = dict(shot, photo=dict(textures=textures), start=0, end=1, fps=2, **changes)
        return frame_key(session.model, take, worker_path)
    assert identity(maps) == identity(dict(reversed(list(maps.items()))), workers=6, device="cpu",
                                      slices=8, shutter=.5, allow_software=False, temporal=False)
    for change in (dict(slices=1), dict(shutter=.75), dict(temporal=True)):
        assert identity(maps) != identity(maps, **change)

    # Explicitly selected denoisers are inputs to the pixels, but not
    # to a recipe that leaves neural filtering off. No dlopen in this test.
    ordinary = identity(maps)
    library = folder / "libOpenImageDenoise.so.2"
    plugin = folder / "libOpenImageDenoise_device_cpu.so.2.5.1"
    library.write_bytes(b"lib A")
    plugin.write_bytes(b"device A")
    neural = dict(shot, photo=dict(shot["photo"], oidn=True))
    def filtered_key():
        return frame_key(session.model, neural, worker_path)
    with patch.dict(os.environ, PRISMA_OIDN=str(library)):
        first_filter = filtered_key()
        plugin.write_bytes(b"device B")
        second_filter = filtered_key()
        library.write_bytes(b"lib B")
        assert len({first_filter, second_filter, filtered_key()}) == 3
        assert ordinary == identity(maps)
        assert key == routing.fingerprint(session, shot, hardware)

    opts = dict(
        shot,
        start=0,
        end=1,
        fps=2,
        slices=2,
        device="cpu",
        resume=True,
        out=str(folder / "import-take"),
    )
    with redirect_stdout(StringIO()):
        session.animate(opts)
        assert session.animate(opts)["resumed"] == 2
    image.write_bytes(board(12))
    try:
        routing.fingerprint(session, shot, hardware)
        raise AssertionError("accepted a stale texture")
    except ValueError as error:
        assert "asset changed" in str(error)
    session.update(scene)
    assert key != routing.fingerprint(session, shot, hardware)
    try:
        session.animate(opts)
        raise AssertionError("combined frames with different assets")
    except ValueError as error:
        assert "take mismatch" in str(error)
    # An externally textured mesh and embedded vertex data must survive a
    # disk-backed compressed transfer, including relative URI resolution.
    import gzip
    import struct

    del data["buffers"][0]["uri"]
    head = json.dumps(data).encode()
    head += b" " * (-len(head) % 4)
    buf = binary.read_bytes()
    packed = (
        struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + len(buf), len(head), b"JSON")
        + head
        + struct.pack("<II", len(buf), 0x004E4942)
        + buf
    )
    path = folder / "compact.glb.gz"
    path.write_bytes(gzip.compress(packed))
    views = []
    for name in ("source.gltf", "compact.glb.gz"):
        session.update(dict(scene, **{"import": name}))
        out = folder / (name + ".png")
        session.frame(dict(shot, out=str(out)))
        views.append(out.read_bytes())
    assert views[0] == views[1]
    assert set(session.model.imported.sources) == {path, image}
    for bad in (gzip.compress(packed + b"extra"), gzip.compress(packed)[:-4]):
        path.write_bytes(bad)
        try:
            session.update(dict(scene, **{"import": path.name}))
            raise AssertionError("accepted corrupt gzip GLB")
        except ValueError:
            pass
    print("PASS sidecar texture, compressed GLB, external buffer, calibration and resume identity")


def check_fracture(session):
    from fracture import shatter

    shots = []
    for _ in range(2):
        s = Scene()
        s.material("jade", color=[0.3, 0.9, 0.45], rough=0.4, metal=0)
        stats = shatter(s, "piece", "jade", cells=12, fps=24, seconds=0.5, seed=171)
        assert math.isclose(stats["area_mm2"], 160 * 100 * 0.998**2) and stats["contact_steps"] > 0
        assert len(s.parts) == 12
        for b in s.parts.values():
            assert len(b["motion"]) == 13
            for key in b["motion"]:
                angle = math.radians(key["rot"][2])
                for x, y in b["outline"]:
                    assert key["pos"][1] + x * math.sin(angle) + y * math.cos(angle) > -0.00001
        shots.append(json.loads(json.dumps(s.data)))
    assert shots[0] == shots[1]
    for t in (0, 0.25, 0.5, 0):
        info = session.update(shots[0], t)
        assert info["parts"] == 12 and info["triangles"] > 120
    print("PASS planar fracture, equal area, floor, contact steps and deterministic rewind", stats)


def check_memory():
    with patch.object(device, "available_memory", return_value=3 << 30):
        device.check_memory(4096, {}, False, True)
        for gpu in (False, True):
            try:
                device.check_memory(8192, {"detail": True, "denoise": True}, False, gpu)
                raise AssertionError("should reject before allocation")
            except ValueError as e:
                assert "host memory" in str(e)
    with patch.object(device, "available_memory", return_value=24 << 30):
        device.check_memory(8192, {"detail": True, "denoise": True}, False, True)
    data = bytes(range(251)) * 9000
    with BytesIO(data) as src, BytesIO() as dst:
        block = device.Readback(src, len(data))
        block.send(dst)
        assert block.file.closed and data == dst.getvalue()
    try:
        device.Readback(BytesIO(b"truncated"), 10)
        raise AssertionError("should reject a truncated page before sending it to the worker")
    except BrokenPipeError:
        pass
    # Reject an overlapping stripe even if it has the expected byte length.
    partial = []

    def wrong_band(self, packet, expected, stage):
        partial.append(stage)
        stage.append(BytesIO(bytes(expected)), expected)
        return None, dict(fallback=True, backend="vulkan", adapter="software",
                          scene_bytes=7, scene_upload_bytes=7, staged_pages=True,
                          pages=1, first_pixel=0, end_pixel=expected // 16)

    stream = device.PhotoStream(8, 1, 1, True)
    try:
        with patch.object(device, "SOFTWARE_BAND_BYTES", 512), patch.object(
            device.PhotoStream, "_push", wrong_band
        ):
            stream._bands(b"", 16)
            raise AssertionError("overlapping bands must not commit")
    except ValueError as e:
        assert "incomplete software validation band" in str(e)
        assert len(partial) == 2 and partial[0] is partial[1] and partial[0].file.closed
    finally:
        stream.close()
    print("PASS 8K host memory check, staged readback, truncated page and overlapping band")


def check_shards(folder):
    shot = folder / "scene.json"
    lights = folder / "photo.json"
    shot.write_text(json.dumps(scene()))
    lights.write_text(json.dumps({"blue_noise": True, "bounces": 3, "seed": 3}))
    opts = [
        "animate",
        shot,
        "--photo",
        lights,
        "--width",
        "40",
        "--spp",
        "4",
        "--slices",
        "2",
        "--fps",
        "4",
        "--start",
        "0",
        "--end",
        "1",
    ]
    resume = folder / "resume"
    complete = folder / "full"
    command(*opts, "--out", complete)
    old = folder / "stale.json"
    old.write_text('{"version":0}')
    stale = folder / "profiled"
    report = command(*opts, "--device", "auto", "--auto-profile", old, "--out", stale)[-1]
    assert report["device"] == "cpu" and report["device_fallback"]
    for image in complete.glob("*.png"):
        assert image.read_bytes() == (stale / image.name).read_bytes()
    rejected = command(*opts, "--device", "cpu", "--auto-profile", old, "--out", stale,
                       ok=False)[-1]
    assert "take profile" in rejected["error"]
    history = command(*opts, "--out", folder / "history", "--temporal")[-1]
    assert (
        history["temporal"] and history["moving_pixels"] > 0 and history["reprojected_pixels"] > 0
    )
    assert (
        "adjacent"
        in command(*opts, "--out", resume, "--temporal", "--resume", ok=False)[-1]["error"]
    )
    for i in (1, 0):
        summary = command(*opts, "--out", resume, "--resume", "--shards", "2", "--shard", str(i))[
            -1
        ]
        assert summary["rendered"] == 2 and not summary["resumed"]
    assert command(*opts, "--resume", "--out", resume)[-1]["resumed"] == 4
    for png in complete.glob("*.png"):
        assert png.read_bytes() == (resume / png.name).read_bytes()
    # Verify local fan-out and portable receipt merging independently.
    import sys

    launch = [sys.executable, ROOT / "studio/farm.py"]
    joined, parallel = folder / "joined", folder / "parallel"
    lanes = [folder / "odd", folder / "even"]
    # Abrupt process death immediately before the manifest link. Only
    # identified .part files may be left behind; garbage or symlinks
    # (even with a reserved name) must not be treated as valid output.
    lanes[0].mkdir()
    interrupted = """
from pathlib import Path
import os, sys
from animation import resume_records
os.link = lambda *args: os._exit(93)
resume_records(Path(sys.argv[1]), "0" * 64, 4)
"""
    aborted = subprocess.run([sys.executable, "-c", interrupted, lanes[0]], cwd=ROOT / "studio")
    assert aborted.returncode == 93 and not (lanes[0] / "take.json").exists()
    assert len(list(lanes[0].glob(".prisma-*.part"))) == 1
    for i, lane in enumerate(lanes):
        extra = ["--device", "cpu", "--shutter", "0.5"] if i else []
        command(*opts, "--out", lane, "--resume", "--shards", "2", "--shard", str(i),
                "--workers", str(1 + i), *extra)
    assert command(*opts, "--out", lanes[0], "--resume", "--shards", "2", "--shard", "0",
                   "--workers", "3")[-1]["resumed"] == 2
    odd = lanes[1]
    leftover = odd / (".prisma-" + "a" * 32 + ".part")
    leftover.write_bytes(b"truncated")
    foreign = odd / "unknown.part"
    foreign.write_bytes(b"never discard unknown files")
    assert "unexpected" in command(*opts, "--resume", "--out", odd, ok=False)[-1]["error"]
    foreign.unlink()
    if os.name == "posix":
        invalid = odd / (".prisma-" + "b" * 32 + ".part")
        invalid.symlink_to(leftover)
        assert "unsafe" in command(*opts, "--resume", "--out", odd, ok=False)[-1]["error"]
        invalid.unlink()
    print("PASS interrupted atomic manifest, stale stages, CPU worker and default flags")
    for invocation in (
        ["run", *opts[1:], "--out", parallel, "--devices", "cpu", "cpu", "--workers", "1"],
        ["merge", *lanes, "--out", joined, "--frames", "4"],
    ):
        subprocess.run(launch + invocation, check=True, stdout=subprocess.PIPE)
    for png in complete.glob("*.png"):
        assert (
            png.read_bytes()
            == (joined / png.name).read_bytes()
            == (parallel / png.name).read_bytes()
        )
    for invalid in ([lanes[0]], [lanes[1], lanes[1]]):
        fail = folder / "never"
        result = subprocess.run(
            launch + ["merge", *invalid, "--out", fail, "--frames", "4"], stdout=subprocess.PIPE
        )
        assert result.returncode and not fail.exists()
    original = resume / "frame-0001.png"
    copy = [original, original.with_suffix(".json")]
    copy[1].unlink()
    repaired = command(*opts, "--resume", "--out", resume)[-1]
    assert repaired["resumed"] == 3 and repaired["rendered"] == 1
    assert copy[1].is_file()
    old = [p.read_bytes() for p in copy]
    for p in copy:
        p.write_bytes((resume / ("frame-0000" + p.suffix)).read_bytes())
    assert "checksum" in command(*opts, "--resume", "--out", resume, ok=False)[-1]["error"]
    for p, contents in zip(copy, old):
        p.write_bytes(contents)
    original.write_bytes(b"bad")
    assert "checksum" in command(*opts, "--resume", "--out", resume, ok=False)[-1]["error"]
    lights.write_text(json.dumps({"blue_noise": True, "bounces": 3, "seed": 4}))
    assert "mismatch" in command(*opts, "--resume", "--out", resume, ok=False)[-1]["error"]
    assert original.read_bytes() == b"bad"
    print("PASS disjoint shutter jobs, resume, checksum and recipe rejection")


def check_fallback(s, folder):
    s.update(scene())
    options = dict(start=0, end=1, fps=2, slices=2, width=32, spp=4, photo={"seed": 5})
    attempts = []

    def fail_after_one(stream, packet, expected):
        attempts.append(expected)
        if expected:
            raise ValueError("lost in shutter")
        return b"", {"fallback": False}

    with redirect_stdout(StringIO()):
        s.animate(dict(options, out=str(folder / "cpu")))
        with patch.object(device, "select", return_value=device.Choice("gpu")), patch.object(
            device.PhotoStream, "push", fail_after_one
        ):
            info = s.animate(dict(options, device="auto", out=str(folder / "fallback")))
            assert info["device"] == "cpu" and info["device_fallback"] == "lost in shutter"
            assert attempts == [0, 32 * 32 * 16]
            try:
                s.animate(dict(options, device="gpu", out=str(folder / "strict")))
                raise AssertionError("strict gpu cannot fall back")
            except ValueError as e:
                assert "lost in shutter" in str(e)
    assert not list((folder / "strict").iterdir())
    for path in (folder / "cpu").glob("*.png"):
        assert path.read_bytes() == (folder / "fallback" / path.name).read_bytes()
    assert s.time == 0
    print(
        "PASS failed second GPU slice restarts full shutter; explicit GPU writes no partial image"
    )


def check_materials(s, folder):
    doc = scene(False)
    doc["parts"] = dict(
        body=dict(shape="sphere", pos=[0, 80, 0], material="glass", radius=72, sides=48)
    )
    doc["materials"] = dict(glass=dict(ior=1.35, metal=0, rough=0, color=[0.9, 0.99, 1]))
    s.update(doc)

    def render(i, cfg, mode="cpu"):
        path = folder / f"media-{i}.png"
        result = s.frame(
            dict(device=mode, photo={"bounces": 16, **cfg}, out=str(path), width=56, spp=16)
        )
        assert result["device"] == "cpu"
        return rgb_png(path)

    plain = render(0, {})
    a = render(1, dict(films=dict(glass=dict(nm=300))))
    b = render(2, dict(films=dict(glass=dict(nm=450))))
    c = render(3, dict(scattering=dict(glass=dict(distance_mm=32, forward=0.2))))
    d = render(4, dict(films=dict(glass=dict(nm=300, gradient=-3))), "auto")
    e = render(7, dict(scattering=dict(glass=dict(distance_mm=32, forward=0.2, attenuation_mm=2))))
    assert len(set([plain, a, b, c, d, e])) == 6
    assert sum(abs(x - y) for x, y in zip(a, b)) > 500
    pilot = dict(
        caustics=65536,
        floor_rough=0.7,
        gain=0.03,
        lights=[
            dict(pos=[-112, 260, -38], target=[0, 80, 0], size=[50, 50], radiance=[18, 18, 18])
        ],
    )
    guided = render("pilot", pilot)
    assert guided == render("pilot2", pilot)
    assert guided != render("unguided", dict(pilot, caustics=0))
    assert plain != render("dispersive", dict(abbe=20, nested_media=True))
    height = folder / "relief.ppm"
    height.write_bytes(b"P6\n4 4\n255\n" + (b"\0" * 3 + b"\xff" * 6 + b"\0" * 3) * 4)
    relief = dict(textures=dict(glass=dict(height=str(height), displacement_mm=9, scale_mm=23)))
    base = render("base", relief)
    fine = render("fine", dict(relief, micro_levels=2))
    assert base != fine and plain == render("clean", {})
    s.update(dict(doc, instancing="always"))
    inst = render("inst", dict(relief, micro_levels=2))
    assert sum(abs(x - y) for x, y in zip(inst, fine)) / len(fine) < 1
    s.update(doc)
    print("PASS Abbe glass and flat/instanced microdisplacement")
    assert plain == render(5, dict(sample_clamp=10))
    assert plain != render(6, dict(sample_clamp=0.02))
    opts = dict(width=48, spp=64)
    basic, detailed = [
        s.frame(dict(opts, photo=dict(noise=1, **more), out=str(folder / f"adaptive-{i}.png")))
        for i, more in enumerate(({}, {"edge_samples": 64}))
    ]
    assert 16 <= basic["mean_spp"] < detailed["mean_spp"] < 64
    assert basic["samples_taken"] < detailed["samples_taken"]
    for bad in (
        dict(films=dict(nope=dict(nm=300))),
        dict(scattering=dict(glass=dict(distance_mm=0))),
        dict(films=dict(glass=dict(nm=5)), scattering=dict(glass=dict(distance_mm=10))),
    ):
        try:
            s.photo(bad)
            raise AssertionError("invalid optics")
        except ValueError:
            pass
    nested = json.loads(json.dumps(doc))
    nested["parts"]["core"] = dict(
        shape="sphere", pos=[0, 80, 0], material="core", radius=44, sides=48
    )
    nested["materials"]["core"] = dict(ior=1.6, metal=0, rough=0, color=[1, 0.6, 0.1])
    s.update(nested)
    for i, cfg in enumerate(({}, dict(dispersion=0.2, glass_rough=0.12))):
        assert render(f"old{i}", cfg) != render(f"new{i}", dict(cfg, nested_media=True))
    print("PASS Studio thin-film thickness, random walk, clamp, nested smooth and dispersive glass")


def check_landscape(s, folder):
    batch = Scene(eye=[0, 200, 500], target=[0, 70, 0], fov=45)
    batch.material("bark", color=[0.14, 0.05, 0.02], rough=0.6, metal=0)
    batch.material("leaves", color=[0.08, 0.27, 0.09], rough=0.7, metal=0)
    cameras = [batch.data["camera"]]
    near = projected_sides([0, 70, 0], 90, cameras, 640)
    far = projected_sides([0, 70, -9000], 90, cameras, 640)
    assert far < near and projected_sides([0, 70, 0], 90, 2 * cameras, 640) == near
    assert projected_sides([0, 200, 500], 90, cameras, 640) == 96
    sites = [[(i % 40 - 20) * 80, 0, -76 * (i // 40)] for i in range(2400)]
    levels = landscape(batch, "p", sites, list(batch.materials), width=512)
    assert sum(levels.values()) == len(sites) and len(levels) >= 2
    stats = s.update(batch.data)
    assert stats["shapes"] <= 2 * len(levels) * 6 and stats["parts"] == 2 * len(sites), stats
    path = folder / "forest.json"
    batch.save(path)
    assert path.stat().st_size > 1024**2
    assert s.update(json.loads(path.read_text()))["triangles"] == stats["triangles"]
    packed = folder / "forest.json.gz"
    batch.save(packed)
    assert packed.stat().st_size < path.stat().st_size / 2
    assert read(packed) == read(path)
    packed.write_bytes(packed.read_bytes()[:-6])
    try:
        read(packed)
        raise AssertionError("short gzip recipe")
    except ValueError as ex:
        assert "gzip" in str(ex)
    assert s.frame(dict(width=32, spp=1, out=str(folder / "grove.png")))["device"] == "cpu"
    # Airborne drag, first impact and invariance to output cadence.
    for fps in (15, 60):
        dust = Scene()
        dust.part("snow", "sphere", "leaves", radius=0.3, pos=[0, 100, 0])
        dust.part("rock", "sphere", "leaves", radius=2, pos=[5, 5, 0])
        hits = drift(
            dust,
            {"snow": [0, 0, 0], "rock": [0, -60, 0]},
            fps=fps,
            floor=0,
            wind=(10, 0, 0),
            gravity=(0, -60, 0),
            drag=1,
        )
        assert hits["rock"] and not hits["snow"]
        assert abs(dust.parts["snow"]["motion"][-1]["pos"][0] - 10 / math.e) < 1e-8
        assert min(k["pos"][1] for k in dust.parts["rock"]["motion"]) >= 2
    print("PASS projected LOD, shared shapes, large JSON, wind and floor contacts", levels)


def check_tiles(worker, test, folder):
    from check_scenes import FRONT, glowing, png
    from model import tokens

    # Deliberately cross both right and bottom partial tiles. Compare not
    # just sample rays: the whole GPU upload must preserve every source byte.
    texels = bytes((i * 31 + (i // 23) * 5) % 256 for i in range(279 * 279 * 3))
    (folder / "tile.png").write_bytes(png(279, texels))
    data = glowing(scale=[1.1, 1.4], offset=[0.17, -0.22])
    data["images"][0]["uri"] = "tile.png"
    from check_scenes import quad
    (folder / "map.gltf").write_text(json.dumps(quad(**data)))
    doc = {"version": 1, "import": "map.gltf", "camera": FRONT}
    cfg = dict(floor_radius=0, bounces=2)
    packets = []
    for label, target in (("plain", Session(worker, folder)), ("tiled", test)):
        meta = target.update(doc)
        if label == "tiled":
            assert meta["scratch_bytes"] >= 9 * 9 * 4096
        target.frame(dict(width=48, spp=4, photo=cfg, out=str(folder / (label + "-tex.png"))))
        packets.append(target.request(tokens([
            "photo-gpu", *target.model.camera, 0, 0, 0, 1, 0, 0, *target.photo(cfg)
        ])))
    assert len(packets[0]) > 279 * 279 * 4 and packets[0] == packets[1]
    assert (folder / "plain-tex.png").read_bytes() == (folder / "tiled-tex.png").read_bytes()
    print("PASS virtual texture pages with partial edge tiles, identical CPU and packed GPU texels")


def check_paging(s, folder):
    import sys

    if not sys.platform.startswith("linux"):
        return
    scratch = folder / "scratch"
    scratch.mkdir()
    scene_doc = scene(False)
    scene_doc["parts"] = dict(
        orb=dict(shape="sphere", radius=69, sides=192, pos=[0, 80, 0], material="black")
    )
    options = dict(width=36, spp=4, photo=dict(bounces=5))
    s.update(scene_doc)
    s.frame(dict(options, out=str(folder / "plain.png")))
    for path in (scratch, scratch / "not-a-folder"):
        with subprocess.Popen(
            [ROOT / "build/studio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=dict(os.environ, PRISMA_SCRATCH_DIR=str(path)),
        ) as worker:
            test = Session(worker, folder)
            if path != scratch:
                try:
                    test.update(scene_doc)
                    raise AssertionError("missing scratch directory")
                except ValueError as error:
                    assert "scratch" in str(error)
                continue
            info = test.update(scene_doc)
            assert info["scratch_peak_bytes"] >= info["scratch_bytes"] > 0, info
            test.frame(dict(options, out=str(folder / "mapped.png")))
            assert (folder / "mapped.png").read_bytes() == (folder / "plain.png").read_bytes()
            assert not list(path.iterdir())
            test.update(scene(False))
            live, peak = map(int, test.request("scratch"))
            assert live < info["scratch_bytes"]
            print("PASS file-backed heap vs RAM, peak mapped bytes", peak)
            check_tiles(s.worker, test, folder)
    assert not list(scratch.iterdir())


def check_layout(s, folder):
    # Disconnected and touching parts well above the old broad-phase cutoff.
    boxes = {str(i): [2 * i, 0, 0, 2 * i + 1, 1, 1] for i in range(5000)}
    boxes["3000"][3] += 1
    assert isolated_boxes(boxes, 0.05) == [k for k in boxes if k not in ("3000", "3001")]
    source = scene(False)
    info = s.update(dict(source, instancing="always"))
    assert info["layout"] == "instanced", info
    assert s.inspection()["triangles"] == info["triangles"]
    source["parts"] = {
        "pool": dict(
            shape="ferrofluid",
            width=160,
            material="black",
            pos=[0, 80, 0],
            resolution=48,
            field=1.5,
        )
    }
    source["camera"]["eye"][1] = 260
    high = s.update(source, 1)
    assert high["triangles"] == 2 * 47 * 47 and high["bounds_mm"][4] > 81
    flat = s.update(source, 0)
    assert abs(flat["bounds_mm"][4] - 80) < 0.001
    assert s.update(source, 1)["bounds_mm"] == high["bounds_mm"]
    with redirect_stdout(StringIO()):
        take = s.animate(
            dict(
                photo={},
                out=str(folder / "moving"),
                width=44,
                spp=2,
                slices=1,
                start=0,
                end=1,
                fps=2,
            )
        )
    assert take["rendered"] == 2 and take["reused"] == 0
    assert len({p.read_bytes() for p in (folder / "moving").glob("*.png")}) == 2
    print("PASS exact large-scene gaps, forced instancing, dynamic surface rewind and motion")


def check_import(worker, folder, allow):
    from check_scenes import FRONT, board, png, quad, uri

    pixels = bytes([140, 107, 235, 255, 111, 251, 156, 0, 225, 78, 25, 0, 220, 124, 35, 255])
    images = [board(), png(2, pixels, 4), png(1, bytes([155, 120, 248]))]
    texture = dict(
        index=0, extensions={"KHR_texture_transform": dict(scale=[2, 2], offset=[-0.4, 0.2])}
    )
    mat = dict(baseColorTexture=texture, metallicRoughnessTexture=dict(index=1), metallicFactor=0.3)
    data = quad(
        images=[dict(uri=uri(b, "image/png")) for b in images],
        samplers=[dict(wrapS=33648, wrapT=33071)],
        textures=[dict(source=i, sampler=0) for i in range(3)],
        materials=[dict(pbrMetallicRoughness=mat, normalTexture=dict(index=2, scale=0.4))],
    )
    session = Session(worker, folder)
    for name in ("paint", "cutout", "blend", "emissive"):
        if name == "cutout":
            texture["index"] = 1
            data["materials"][0]["alphaMode"] = "MASK"
        if name == "blend":
            data["materials"][0]["alphaMode"] = "BLEND"
            mat["baseColorFactor"] = [1, 1, 1, 0.72]
        if name == "emissive":
            data["materials"][0].update(
                alphaMode="OPAQUE", emissiveFactor=[0.7, 0.33, 0.1], emissiveTexture=dict(index=0)
            )
        (folder / f"{name}.gltf").write_text(json.dumps(data))
        status = session.update({"version": 1, "import": f"{name}.gltf", "camera": FRONT})
        assert not status.get("notes"), status
        images = []
        for mode in ("cpu", "gpu"):
            path = folder / f"{name}-{mode}.png"
            shot = session.frame(
                dict(
                    out=str(path),
                    width=48,
                    spp=8,
                    photo=dict(bounces=3, floor_radius=0, sample_clamp=4),
                    device=mode,
                    allow_software=mode == "gpu" and allow,
                )
            )
            assert shot["device"] == mode
            images.append(rgb_png(path))
        error = math.sqrt(sum((x - y) ** 2 for x, y in zip(*images)) / len(images[0]))
        print("WebGPU import", name, "RMSE", error, flush=True)
        assert error < 2 and max(images[0]) - min(images[0]) > 50


def check_adaptive(s, folder, allow):
    s.update(scene(False))
    for guides in (False, True):
        photo = dict(
            denoise=guides, detail=guides, bounces=4, edge_samples=32, blue_noise=True, noise=0.19
        )
        shots, samples = [], []
        for tag, page in (("cpu", 0), ("gpu", 2), ("gpu", 65536)):
            path = folder / f"adapt-{guides}-{tag}-{page}.png"
            with patch.dict(os.environ, PRISMA_WEBGPU_PAGE_KIB=str(page)):
                info = s.frame(
                    dict(
                        out=str(path),
                        width=37,
                        spp=49,
                        device=tag,
                        photo=photo,
                        allow_software=tag == "gpu" and allow,
                    )
                )
            assert info["device"] == tag and 16 <= info["mean_spp"] < 49, info
            samples.append(info["samples_taken"])
            shots.append(rgb_png(path))
        # Pages split in the middle of scanlines. They must not change the result.
        assert shots[1] == shots[2] and samples[1] == samples[2]
        assert abs(samples[0] - samples[1]) < 0.03 * samples[0]
        rmse = math.sqrt(sum((x - y) ** 2 for x, y in zip(*shots[:2])) / len(shots[0]))
        print("WebGPU adaptive", guides, "RMSE", rmse, "samples", samples, flush=True)
        assert rmse < 3
    with redirect_stdout(StringIO()):
        take = s.animate(
            dict(
                start=0,
                end=1,
                fps=2,
                slices=1,
                camera=KEYS,
                photo=photo,
                width=32,
                spp=48,
                device="gpu",
                allow_software=allow,
                out=str(folder / "adaptive-stream"),
            )
        )
    assert take["device"] == "gpu" and take["rendered"] == 2


def check_transport(s, folder, allow):
    doc = scene(False)
    doc["parts"] = dict(
        body=dict(shape="sphere", pos=[0, 80, 0], material="glass", radius=72, sides=48)
    )
    doc["materials"] = dict(glass=dict(ior=1.35, metal=0, rough=0, color=[0.9, 0.99, 1]))
    for name, opts in (
        ("film", dict(films=dict(glass=dict(nm=380, gradient=-3)))),
        (
            "scattering",
            dict(scattering=dict(glass=dict(distance_mm=47, forward=0.2, attenuation_mm=23))),
        ),
        ("day", dict(sky=dict(elevation=51, size=6), haze=dict(density=0.65), blue_noise=True)),
        (
            "puffs",
            dict(
                haze=dict(
                    density=0,
                    puffs=[
                        dict(center=[0, 24, 20], radius=37, density=9),
                        dict(center=[-18, 8, 5], radius=42, density=6),
                    ],
                ),
                blue_noise=True,
            ),
        ),
        ("nested", dict(nested_media=True, glass_rough=0.22, dispersion=0.25, blue_noise=True)),
        ("abbe", dict(nested_media=True, abbe=44, blue_noise=True)),
        ("caustics", dict(caustics=32768, nested_media=True, blue_noise=True)),
        (
            "mist-caustics",
            dict(
                caustics=8192,
                nested_media=True,
                blue_noise=True,
                floor_radius=900,
                lights=[
                    dict(pos=[-112, 260, -38], target=[0, 80, 0],
                         size=[50, 50], radiance=[18, 18, 18])
                ],
                sky=dict(azimuth=125, elevation=30, sun=2.5),
                haze=dict(density=0.1, color=[0.65, 0.67, 0.72], forward=0.4),
            ),
        ),
        ("instances", dict(films=dict(glass=dict(nm=510, gradient=-2.7)), blue_noise=True)),
    ):
        if name == "nested":
            doc["parts"]["inner"] = dict(doc["parts"]["body"], radius=42, material="liquid")
            doc["materials"]["liquid"] = dict(ior=1.58, metal=0, rough=0, color=[0.93, 0.48, 0.04])
        if name == "instances":
            doc["instancing"] = "always"
            doc["parts"] = {
                f"ball{i}": dict(
                    shape="sphere",
                    material="glass" if i % 2 else "liquid",
                    pos=[(i % 5 - 2) * 39, 22 + (i // 5) * 39, i % 2 * 15],
                    rot=[i * 7, 0, 0],
                    radius=18,
                    sides=36 if i % 3 else 52,
                )
                for i in range(20)
            }
        s.update(doc)
        images = []
        for mode in ("cpu", "gpu"):
            path = folder / f"{name}-{mode}.png"
            shot = s.frame(
                dict(
                    out=str(path),
                    width=32,
                    spp=16,
                    device=mode,
                    photo=dict(bounces=8, **opts),
                    allow_software=mode == "gpu" and allow,
                )
            )
            assert shot["device"] == mode
            images.append(rgb_png(path))
        error = math.sqrt(sum((x - y) ** 2 for x, y in zip(*images)) / len(images[0]))
        print("WebGPU transport", name, "RMSE", error, flush=True)
        assert error < 3 and max(images[0]) - min(images[0]) > 20


def check_gpu(s, folder, allow):
    adapter = device.probe_adapter()
    assert not adapter.reason and (allow or not adapter.software), adapter
    subprocess.run(
        ["node", ROOT / "tests/trajectory.mjs"] + (["--allow-software"] if allow else []),
        check=True, timeout=120,
    )
    photo = dict(
        bounces=4,
        seed=32,
        blue_noise=True,
        energy=True,
        metal_edge=0.3,
        denoise=True,
        detail=True,
        hdri=str(ROOT / "benchmarks/espresso/photo/studio.hdr"),
    )
    for moving in (False, True):
        doc = scene(moving)
        if moving:
            doc["instancing"] = "always"
        doc["materials"]["black"].update(color=[0.6, 0.3, 0.4], rough=0.43)
        s.update(doc)
        opts = dict(start=0, end=1, fps=2, slices=2, width=48, spp=8, photo=photo, camera=KEYS)
        shots = []
        for tag, limit in (("cpu", 16), ("gpu", 16), ("gpu", 65536)):
            path = folder / f"{tag}-{limit}-{moving}"
            opts.update(device=tag, allow_software=allow and tag == "gpu", out=str(path))
            with patch.dict(os.environ, PRISMA_WEBGPU_PAGE_KIB=str(limit)), redirect_stdout(
                StringIO()
            ) as log:
                info = s.animate(opts)
            assert info["device"] == tag and info["frames"] == 2
            if tag == "gpu":
                meta = json.loads(log.getvalue().splitlines()[-1])
                assert meta["reused_scene"] == (not moving)
                assert 0 < meta["scene_upload_bytes"] < meta["scene_bytes"]
                if not moving:
                    assert meta["scene_upload_bytes"] == 192
                assert (meta["pages"] > 1) == (limit < 65536)
                assert (info["render_ms"] is None) == adapter.software
            shots.append(b"".join(rgb_png(p) for p in sorted(path.glob("*.png"))))
        assert shots[1] == shots[2]
        error = math.sqrt(sum((x - y) ** 2 for x, y in zip(*shots[:2])) / len(shots[0]))
        print("WebGPU shutter", moving, "RMSE", error, flush=True)
        assert error < 3
    print("PASS paged WebGPU animation, camera reuse, moving geometry and guided development")
    doc = scene(False)
    for point in (doc["camera"]["eye"], doc["camera"]["target"], doc["parts"]["block"]["pos"]):
        point[0] += 60000
    doc["materials"]["black"].update(color=[0.7, 0.4, 0.2], rough=0.45)
    s.update(doc)
    frames = []
    for tag in ("cpu", "gpu"):
        target = folder / f"far-{tag}.png"
        with patch.object(device, "STREAM_BYTES", 1024):
            meta = s.frame(
                dict(
                    photo=photo,
                    width=40,
                    spp=8,
                    device=tag,
                    out=str(target),
                    allow_software=tag == "gpu" and allow,
                )
            )
        assert meta["device"] == tag
        frames.append(rgb_png(target))
    error = math.sqrt(sum((x - y) ** 2 for x, y in zip(*frames)) / len(frames[0]))
    assert error < 3, error
    if adapter.software:
        # The boundary splits a scanline and the last page is only partial.
        target = folder / "far-bands.png"
        with patch.object(device, "STREAM_BYTES", 1024), patch.object(
            device, "SOFTWARE_BAND_BYTES", 48 * 805 + 1
        ):
            meta = s.frame(
                dict(photo=photo, width=40, spp=8, device="gpu",
                     out=str(target), allow_software=True)
            )
        assert meta["bands"] == 2 and meta["readback_bytes"] == 40 * 40 * 48
        assert meta["render_ms"] is None and frames[1] == rgb_png(target)
        print("PASS independent software bands, identical joined image across a scanline")
    # Raw radiance does not use an installed OIDN or allocate guide planes.
    s.frame(
        dict(
            photo=dict(photo, oidn=True),
            width=32,
            spp=8,
            device="gpu",
            allow_software=allow,
            out=str(folder / "raw.exr"),
        )
    )
    print("PASS translated scene, staged guides and raw EXR, RMSE", error)
    s.update(scene())
    with redirect_stdout(StringIO()):
        info = s.animate(
            dict(
                opts,
                device="gpu",
                allow_software=allow,
                temporal=True,
                out=str(folder / "gpu-history"),
            )
        )
    assert info["device"] == "gpu" and info["moving_pixels"] > 0 and info["reprojected_pixels"] > 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--allow-software", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as temp, subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        folder = Path(temp)
        s = Session(worker)
        check_memory()
        check_routing(s)
        check_pilot(s, folder)
        check_shards(folder)
        check_fallback(s, folder)
        check_materials(s, folder)
        check_layout(s, folder)
        check_landscape(s, folder)
        check_paging(s, folder)
        check_fracture(s)
        check_sources(worker, folder)
        if args.gpu:
            check_adaptive(s, folder, args.allow_software)
            check_transport(s, folder, args.allow_software)
            check_gpu(s, folder, args.allow_software)
            check_import(worker, folder, args.allow_software)


if __name__ == "__main__":
    main()
