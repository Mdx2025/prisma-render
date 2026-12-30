"""Sensor geometry, multiple shutter samples and bounded WebGPU batches."""

import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
import math
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_animation import ROOT, Session, scene
from check_photo_gpu import SCENE
import device
from animation import frame_key
from vision import coverage, pixels


def render(s, folder, label, w, h=None, suffix="png", **opts):
    file = folder / f"{label}.{suffix}"
    params = dict(width=w, out=str(file), **opts)
    if h is not None:
        params["height"] = h
    else:
        h = w
    info = s.frame(params)
    assert (info["width"], info["height"]) == (w, h)
    if suffix == "exr":
        raw = file.read_bytes()
        assert raw.count(b"box2i\0" + struct.pack("<I4i", 16, 0, 0, w-1, h-1)) == 2
        header = raw.index(b"screenWindowWidth\0float\0") + len(b"screenWindowWidth\0float\0") + 9
        for y in range(h):
            off = struct.unpack_from("<Q", raw, header + 8*y)[0]
            assert off == header + 8*h + (8 + w*12)*y
            assert struct.unpack_from("<ii", raw, off) == (y, w*12)
        assert off + 8 + 12*w == len(raw)
        return raw, info
    x, y, n, rgb, _ = pixels(file)
    assert (x, y, n, len(rgb)) == (w, h, 3, w*h*3)
    return rgb, info


def rejects(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("accepted an invalid film")


def parity(cpu, gpu):
    assert len(cpu) == len(gpu)
    err = [abs(x - y) for x, y in zip(cpu, gpu)]
    rmse = math.sqrt(sum(d*d for d in err) / len(err))
    share = sum(d <= 2 for d in err) / len(err)
    assert rmse <= 1 and share >= .995, (rmse, share, max(err))
    print("PASS RGB8: RMSE %.3f, within two %.5f, max %d" % (rmse, share, max(err)))


def compound_glass(s, folder, software):
    """A refractive base touching the floor must respect the CPU's exclusive upper bound."""
    from author import study
    from create import orbit

    data = study("perfume")
    from examples.create.studies import studio_lights

    s.update(data)
    rig = studio_lights("perfume", data, 150)
    rig.update(noise=.13, edge_samples=32, hide_panels=True, detail=True, denoise=True, seed=0)
    images = []
    for name in ("cpu", "gpu"):
        where = folder / ("glass-" + name)
        opts = dict(start=1, end=math.nextafter(25/24, 0), fps=24, shutter=.42, slices=2,
                    temporal=False, camera=orbit(data["camera"], seconds=2, degrees=45, keys=9),
                    out=str(where), device=name, width=112, height=63, spp=64, photo=rig)
        if name == "gpu":
            opts.update(resident=True, allow_software=software)
        with redirect_stdout(StringIO()) as output:
            status = s.animate(opts)
        receipt = json.loads(output.getvalue())
        assert status["rendered"] == 1 and receipt["device"] == name and not receipt["reused"]
        assert name == "cpu" or receipt["resident"]
        x, y, n, rgb, _ = pixels(where / "frame-0000.png")
        assert (x, y, n) == (112, 63, 3) and max(rgb) - min(rgb) > 128
        images.append(rgb)
    parity(*images)


def failed_pose(s, folder):
    """A bad GPU receipt must not commit a partial image or poison the next CPU take."""
    from threading import current_thread, main_thread

    for enough in (False, True):
        name = "fail-overlap-" + str(enough)
        attempts = []
        def reject_first(self, packet, expected):
            attempts.append((expected, current_thread() is not main_thread()))
            raise ValueError("rejected nonterminal shutter pose")

        with patch.object(device, "select", return_value=device.Choice("gpu")), \
                patch.dict(os.environ, PRISMA_WEBGPU_OVERLAP="1"), \
                patch.object(device, "available_memory", return_value=(2 << 30) if enough else 0), \
                patch.object(device.PhotoStream, "push", reject_first):
            try:
                shutter(s, folder, name, True, True, False, resident=True)
            except ValueError as error:
                assert str(error) == "rejected nonterminal shutter pose", error
            else:
                raise AssertionError("ignored a failed intermediate pose")
        assert attempts == [(0, enough)] and not list((folder/name).iterdir())
    print("PASS one in-flight pose, low memory fallback and atomic failure")


def shutter(s, folder, name, gpu, noise, software, temporal=True, slices=2, resident=False, overlap=None):
    s.update(scene())
    opts = dict(start=0, end=1, fps=3, width=56, height=31, spp=64, shutter=.6,
                slices=slices, temporal=temporal, device="gpu" if gpu else "cpu",
                allow_software=gpu and software, profile=True, out=str(folder / name),
                photo=dict(denoise=True, detail=True, bounces=3, blue_noise=True, seed=73))
    if resident:
        opts["resident"] = True
    if noise:
        opts["photo"].update(noise=.5, edge_samples=64)
    key = frame_key(s.model, opts, ROOT / "build/studio")
    assert key != frame_key(s.model, dict(opts, height=56), ROOT / "build/studio")
    with redirect_stdout(StringIO()) as output:
        status = s.animate(opts)
    assert status["rendered"] == 3 and status["height"] == 31
    rows = [json.loads(row) for row in output.getvalue().splitlines()]
    assert len(rows) == 3 and all(not r["reused"] and r["device"] == opts["device"] for r in rows)
    for row in rows:
        if row.get("fallback"):
            assert row["stages"] is None and "gpu_profile" not in row
        else:
            stages = row["stages"]
            assert all(v >= 0 for v in stages.values()) and (resident or stages["resolve_ms"] > 0)
            assert stages["packet_ms" if gpu else "cpu_sample_ms"] > 0
    if noise:
        assert all(min(16*slices, 64) <= r["mean_spp"] <= 64 for r in rows)
        if slices == 2:
            assert all(r["mean_spp"] < 64 for r in rows)
    if gpu:
        assert all(r["compute_submissions"] <= r["compute_dispatches"] for r in rows)
        assert not software or all(r["render_ms"] is None for r in rows if r["fallback"])
    if resident:
        assert all(r["resident"] and r["readback_bytes"] == 56*31*16 for r in rows)
        if overlap is not None:
            assert all(r["overlapped_slices"] == (slices-1 if overlap else 0) for r in rows)
    frames = [pixels(Path(r["path"])) for r in rows]
    assert all(frame[:3] == (56, 31, 3) for frame in frames)
    assert len({frame[-1] for frame in frames}) == 3
    return b"".join(frame[3] for frame in frames)


def gate_chart(s, folder, gpu=False, software=False, width=192, height=108):
    # 1 mm covers height/108 pixels at the front faces. A centre crop,
    # incorrect aspect or horizontal FOV will lose the corner targets.
    parts = {f"p{i}": dict(shape="box", material="red", size=[7, 7, 1],
                          pos=[x, 100+y, -.5])
             for i, (x, y) in enumerate([(x, y) for x in (-86, 86) for y in (-44, 44)])}
    parts["disk"] = dict(shape="cylinder", radius=27, height=1, sides=128,
                         material="red", pos=[0, 100, -.5], rot=[90, 0, 0])
    s.update(dict(version=1, parts=parts, materials=dict(red=dict(color=[.85, .003, .003],
                  rough=.87, metal=0)), background=[.5, .5, .5],
                  camera=dict(eye=[0, 100, 500], target=[0, 100, 0],
                              fov=math.degrees(2*math.atan(54/500)))))
    if width == 192 and height == 108:
        mask, info = coverage(s, width, height=height)
        assert len(mask) == width * height and info["height"] == height
        assert not info["hidden"] and not info["border_pixels"]
        assert all(mask[y*width+x] for y in (10, 98) for x in (10, 182))
        assert len(coverage(s, 32, height=51)[0]) == 32*51
        assert len(coverage(s, 1, height=57)[0]) == 57
        rejects(lambda: coverage(s, 32, height=1025))
        rejects(lambda: s.request("rect 1025 coverage 32 0 1 20 0 1 0 30"))
    for i, opts in enumerate([dict(depth=1), dict(photo=dict(bounces=2))]):
        rgb, _ = render(s, folder, f"chart-{width}-{gpu}-{i}", width, height,
                        spp=8, device="gpu" if gpu else "cpu",
                        allow_software=software, **opts)
        def red(x, y):
            k = 3*(int(y*height/108)*width + int(x*height/108))
            r, g, b = rgb[k:k+3]
            return r > 50 and r > 1.35*max(g, b)
        for x in (10, 182):
            for y in (10, 98):
                assert red(x, y), (x, y, i, "missing corner")
                assert not red(x, y-7) and not red(x, y+7)
        extent = [sum(red(96+a*t, 54+b*t) for t in range(-42, 42)) for a, b in ((1, 0), (0, 1))]
        assert all(abs(v-54) <= 2 for v in extent) and abs(extent[0]-extent[1]) <= 2, (i, extent)
        print("PASS circle: horizontal/vertical diameters in mm", extent, "at", width, height,
              "and four corners", "Photoreal" if i else "Fast", "GPU" if gpu else "CPU")


def check(s, folder, gpu, software):
    gate_chart(s, folder)
    if gpu:
        gate_chart(s, folder, True, software)
        compound_glass(s, folder, software)
        from check_deformation import check as deforming_history
        deforming_history(s, folder, rejects=rejects, parity=parity, software=software)
    s.update(SCENE)
    photo = dict(denoise=True, detail=True, bounces=3, glare=.1)
    for i, opts in enumerate([dict(depth=1, spp=9), dict(photo=photo, spp=9)]):
        first, _ = render(s, folder, f"default{i}", 43, **opts)
        other, _ = render(s, folder, f"explicit{i}", 43, 43, **opts)
        assert first == other
        base, _ = render(s, folder, f"wide{i}", 113, 51, **opts)
        other, _ = render(s, folder, f"ppm{i}", 113, 51, "ppm", **opts)
        assert base == other
        render(s, folder, f"tall{i}", 23, 65, "exr", **opts)
        render(s, folder, f"single{i}", 1, 17, **opts)
        for h in (0, -1, 8193):
            rejects(lambda: render(s, folder, "invalid", 36, h, **opts))
        if gpu:
            with patch.dict(os.environ, PRISMA_WEBGPU_PAGE_KIB="7", PRISMA_WEBGPU_BATCH="3"):
                test, info = render(s, folder, f"gpu{i}", 113, 51, **opts, device="gpu",
                                    allow_software=software)
                if i:
                    assert info["pages"] > 1 and info["compute_submissions"] < info["compute_dispatches"]
                parity(base, test)
    # A studio lamp facing the camera must disappear only on primary rays.
    lamp = dict(pos=[85, 96, 175], target=SCENE["camera"]["eye"],
                size=[600, 600], radiance=[9, 10, 9])
    visible = dict(lights=[lamp], bounces=2)
    hidden = dict(visible, hide_panels=True)
    a, _ = render(s, folder, "panel", 64, 36, photo=visible, spp=4)
    b, _ = render(s, folder, "hidden", 64, 36, photo=hidden, spp=4)
    assert a != b and sum(a) > sum(b)
    if gpu:
        c, _ = render(s, folder, "hidden-gpu", 64, 36, photo=hidden, spp=4, device="gpu",
                      allow_software=software)
        parity(b, c)
    assert device.select("auto", 800, 8, height=23, probe=lambda: None).device == "cpu"
    print("PASS square compatibility, tall EXR offsets, odd sized PNG/PPM, glare and routing")
    failed_pose(s, folder)
    for noise in (False, True):
        base = shutter(s, folder, f"cpu-{noise}", False, noise, False)
        if gpu:
            with patch.dict(os.environ, PRISMA_WEBGPU_PAGE_KIB="8", PRISMA_WEBGPU_BATCH="5"):
                test = shutter(s, folder, f"gpu-{noise}", True, noise, software)
            parity(base, test)
            with patch.dict(os.environ, PRISMA_WEBGPU_OVERLAP="1"), \
                    patch.object(device, "available_memory", return_value=2 << 30):
                resident = shutter(s, folder, f"resident-{noise}", True, noise, software,
                                   resident=True, overlap=True)
            parity(base, resident)
            if noise:
                with patch.dict(os.environ, PRISMA_WEBGPU_OVERLAP="0"):
                    serial = shutter(s, folder, "sequential", True, noise, software,
                                     resident=True, overlap=False)
                assert resident == serial, "overlap changed the GPU image"
    rejects(lambda: shutter(s, folder, "bad", False, False, False, resident=True))
    # With 16 per interval no pixel can stop early. Different grouping can
    # only introduce rounding differences, not a change of exposure time.
    x = shutter(s, folder, "x", False, False, False, False, 4)
    y = shutter(s, folder, "y", False, True, False, False, 4)
    assert max(abs(i-j) for i, j in zip(x, y)) <= 1
    print("PASS timed shutter, equal-weight adaptive poses, history and resume identity")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--allow-software", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as folder, subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        check(Session(worker), Path(folder), args.gpu or args.allow_software, args.allow_software)
