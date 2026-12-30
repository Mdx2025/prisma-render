"""Physical-adapter profiles. Never interprets software execution as a timing.

Compare two batch sizes and optionally measure sensitivity to repeated BVH
queries. The latter runs only a temporary instrumented shader, never the
production one. This is a perturbation, not a profiler's time attribution.
"""

from argparse import ArgumentParser
from contextlib import contextmanager, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import math
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
import time

from takes import CASES, ROOT, Session, configure, decode_png, exclusive_end, require
import device


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


def variant(src, old, new):
    require(src.count(old) == 1, "unexpected shader or host version")
    return src.replace(old, new)


@contextmanager
def replay_shader(active):
    original = device.PHOTO_RUNNER
    if not active:
        yield original
        return
    # One binary for both counts. The previous hit participates in both the
    # next query's input and the returned value, so the repeat is not dead.
    # Hit ids are triangle indices or 0xffffffff, never 0xfffffffe.
    with TemporaryDirectory(dir=original.parent) as tmp:
        temp = Path(tmp)
        for filename in ("kernel.mjs", "adaptive.mjs"):
            shutil.copy(original.with_name(filename), temp)
        src = variant(original.read_text(), "size: 36", "size: 40")
        src = variant(src, "Math.log2(spp)),height]", "Math.log2(spp)),height,Number(process.env.BVH_PASSES)]")
        (temp/original.name).write_text(src)
        code = original.with_suffix(".wgsl").read_text()
        code = variant(code, "bits: u32, height: u32 }", "bits: u32, height: u32, passes: u32 }")
        code = variant(code, "fn closest(ray:", "fn traversal(ray:")
        code = variant(code, "struct Ground {", """
fn closest(ray: Ray, limit: f32, anyHit: bool) -> Hit {
  var h = traversal(ray,limit,anyHit);
  for (var i=1u; i<batch.passes; i++) {
    let again = traversal(ray,select(limit,0.0,h.id==0xfffffffeu),anyHit);
    if (again.id != h.id || again.t != h.t || again.body != h.body) {
      return Hit(limit,0,0,miss,miss);
    }
    h = again;
  }
  return h;
}
struct Ground {""")
        (temp/"photo.wgsl").write_text(code)
        device.PHOTO_RUNNER = temp/original.name
        try:
            yield device.PHOTO_RUNNER
        finally:
            device.PHOTO_RUNNER = original


def capture(session, options, args, label, device_name, batch, passes):
    os.environ.update(PRISMA_WEBGPU_BATCH=str(batch), BVH_PASSES=str(passes))
    start = args.first/24
    end = exclusive_end(args.first, args.frames)
    rig = dict(options["photo"])
    if args.adaptive:
        rig.update(noise=args.noise, edge_samples=min(args.spp, args.edge_samples))
    out = args.out/label
    control = device_name == "cpu"
    request = dict(options, fps=24, start=start, end=end, width=args.width, height=args.height,
                   spp=args.spp, shutter=.42, slices=2, temporal=not args.no_history,
                   workers=args.workers if control else 0, device=device_name, photo=rig,
                   profile=True, out=str(out))
    if args.resident and not control:
        request["resident"] = True
    sink = StringIO()
    begin = time.perf_counter()
    with redirect_stdout(sink):
        result = session.animate(request)
    elapsed = time.perf_counter()-begin
    events = [json.loads(line) for line in sink.getvalue().splitlines()]
    require(len(events) == args.frames == result["rendered"] and not result["software"]
            and not result["reused"] and result["device"] == device_name, "invalid capture")
    for i, e in enumerate(events):
        p = Path(e.pop("path"))
        require(e["ok"] and e["frame"] == i and not e.get("fallback") and not e["reused"]
                and math.isclose(e["time"], (args.first+i)/24) and e["device"] == device_name
                and 0 < e["render_ms"] <= e["total_ms"] and p.stat().st_size == e["bytes"],
                "invalid timing or output")
        if not control:
            require(e.get("resident", False) == args.resident, "wrong film mode")
            require(e["batch_size"] == batch and e["adapter"] and e["gpu_profile"],
                    "missing adapter or stage attribution")
        e["sha256"] = digest(p)
    require(len({e["sha256"] for e in events}) == args.frames, "duplicated frames")
    row = dict(label=label, batch=batch, query_passes=passes, wall_s=elapsed, frames=events)
    print(label, round(elapsed, 3), [(round(e["total_ms"]), e.get("compute_submissions"),
          e.get("gpu_profile", {}).get("compute_pass_gpu_ms")) for e in events], flush=True)
    save(args.out/(label+".json"), row)
    return row


def parity(args, ref, gpu):
    def read(record, i):
        p = args.out/record["label"]/f"frame-{i:04d}.png"
        require(digest(p) == record["frames"][i]["sha256"], "frame changed")
        return decode_png(p.read_bytes(), args.width, args.height)
    metrics = []
    for i in range(args.frames):
        a, b = read(ref, i), read(gpu, i)
        delta = bytes(abs(x-y) for x, y in zip(a, b))
        rmse = math.sqrt(sum(v*v for v in delta)/len(a))
        within = sum(v <= 2 for v in delta)/len(a)
        metrics.append(dict(rmse=rmse, within_two=within, peak=max(delta),
                            passed=rmse <= 1 and within >= .995))
    return metrics


def compare(args):
    require(1 <= args.frames <= 48 and 0 <= args.first <= 48 - args.frames
            and args.spp % 2 == 0 and 2 <= args.spp <= 256 and 1 <= args.pairs <= 5, "invalid take")
    require(0 < args.noise <= 1 and 1 <= args.edge_samples <= 256, "invalid adaptive options")
    require(args.adaptive or (args.noise == .06 and args.edge_samples == 64),
            "noise and edge-samples require --adaptive")
    require(not (args.replay and args.single), "replay needs paired observations")
    require(not (args.replay and args.resident), "BVH replay uses the paged film only")
    args.out.mkdir(parents=True, exist_ok=False)
    meta = dict(case=args.scene, width=args.width, height=args.height, samples=args.spp,
                noise=args.noise if args.adaptive else 0, first=args.first, frames=args.frames,
                temporal=not args.no_history, shutter=.42,
                edge_samples=min(args.edge_samples, args.spp) if args.adaptive else 0,
                slices=2, fps=24, worker=digest(ROOT/"build/studio"),
                shader=digest(device.PHOTO_RUNNER.with_suffix(".wgsl")),
                host=digest(device.PHOTO_RUNNER), replay=args.replay, pairs=args.pairs,
                controller=digest(ROOT/"studio/cli.py"))
    if args.resident:
        meta["resident"] = {file: digest(device.PHOTO_RUNNER.with_name(file))
                            for file in ("resident.wgsl", "resident.mjs")}
    # Use a new device per take. First frame includes compilation; calculate
    # steady medians only over the remaining frames, never the launch.
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        session = Session(worker)
        opts = configure(session, args.scene, args)
        cpu = capture(session, opts, args, "cpu", "cpu", 0, 0) if args.cpu else None
        groups = {"A": [], "B": []}
        hashes = None
        with replay_shader(args.replay) as script:
            meta["measured_shader"] = digest(script.with_suffix(".wgsl"))
            for i in range(args.pairs):
                order = "B" if args.single else ("AB" if i % 2 == 0 else "BA")
                for tag in order:
                    batch = 1 if tag == "A" and not args.replay else args.batch
                    count = 2 if tag == "B" and args.replay else 1
                    row = capture(session, opts, args, tag+str(i), "gpu", batch, count)
                    received = [e["sha256"] for e in row["frames"]]
                    if hashes is None:
                        hashes = received
                        if cpu:
                            meta["cpu_parity"] = parity(args, cpu, row)
                    require(hashes == received, "different pixels: reject timing comparison")
                    groups[tag].append(row)
    def summary(rows):
        warm = [e for row in rows for e in row["frames"][1:]]
        values = [e["gpu_profile"]["compute_pass_gpu_ms"] for e in warm]
        return dict(process_median_s=median(r["wall_s"] for r in rows),
                    warm_median_ms=median(e["total_ms"] for e in warm) if warm else None,
                    pass_median_ms=median(values) if values and all(values) else None)
    meta["summary"] = {tag: summary(rows) for tag, rows in groups.items() if rows}
    save(args.out/"evidence.json", dict(meta, groups=groups, cpu=cpu))
    print(json.dumps(meta, allow_nan=False), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--scene", choices=CASES, default="field")
    p.add_argument("--width", type=int, default=320)
    p.add_argument("--height", type=int, default=180)
    p.add_argument("--spp", type=int, default=32)
    p.add_argument("--frames", type=int, default=3)
    p.add_argument("--first", type=int, default=24)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--pairs", type=int, default=3)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--cpu", action="store_true", help="include a CPU image comparison")
    p.add_argument("--resident", action="store_true")
    p.add_argument("--adaptive", action="store_true")
    p.add_argument("--noise", type=float, default=.06)
    p.add_argument("--edge-samples", type=int, default=64)
    p.add_argument("--no-history", action="store_true")
    p.add_argument("--replay", action="store_true", help="probe BVH cost at fixed batch size")
    p.add_argument("--single", action="store_true", help="omit A, render only the current runner")
    compare(p.parse_args())
