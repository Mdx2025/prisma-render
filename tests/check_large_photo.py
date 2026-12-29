"""Optional full-resolution CPU/WebGPU memory & paging test. Use a large host."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from cli import Session
import device
from create import Scene


def compare(a, b, width):
    size = width * width * 3
    header = f"P6\n{width} {width}\n255\n".encode()
    bad = seen = 0
    lo = 255
    hi = 0
    digest = [sha256(), sha256()]
    with a.open("rb") as left, b.open("rb") as right:
        for f in (left, right):
            assert f.read(len(header)) == header
        while True:
            x, y = left.read(1 << 18), right.read(1 << 18)
            assert len(x) == len(y)
            if not x:
                break
            seen += len(x)
            digest[0].update(x)
            digest[1].update(y)
            lo, hi = min(lo, min(x)), max(hi, max(x))
            if x != y:
                bad += sum(abs(u - v) > 2 for u, v in zip(x, y))
    assert seen == size and hi - lo > 40 and bad < size * 0.003, (seen, size, lo, hi, bad)
    return dict(rgb_sha256=[h.hexdigest() for h in digest], outside_two=bad, channels=seen)


def run(width, guided, allow):
    s = Scene(eye=[0, 50, 152], target=[0, 50, 0], fov=40)
    s.material("red", color=[0.8, 0.007, 0.041], metal=0, rough=0.55)
    s.part("tile", "box", "red", pos=[5, 50, 0], size=[48, 48, 24], rot=[8, -24, 8])
    with TemporaryDirectory() as tmp, subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        session = Session(worker)
        session.update(s.data)
        cfg = dict(floor_radius=0, bounces=1, blue_noise=True, denoise=guided, detail=guided)
        paths = []
        for tag in ("cpu", "gpu"):
            path = Path(tmp) / (tag + ".ppm")
            paths.append(path)
            meta = session.frame(
                dict(
                    width=width,
                    spp=1,
                    photo=cfg,
                    out=str(path),
                    device=tag,
                    allow_software=tag == "gpu" and allow,
                )
            )
            assert meta["device"] == tag
        assert meta["readback_bytes"] == device.stride(cfg) * width * width
        assert meta.get("staged_pages")
        assert meta["pages"] > 1 and meta["page_bytes"] <= 64 << 20
        if meta["fallback"] and meta["readback_bytes"] > device.SOFTWARE_BAND_BYTES:
            assert meta["bands"] > 1
        if meta["fallback"]:
            assert meta["total_ms"] is meta["render_ms"] is meta["compute_readback_ms"] is None
        report = {
            k: meta[k] for k in ("adapter", "fallback", "pages", "page_bytes", "readback_bytes")
        }
        print(
            json.dumps(dict(width=width, spp=1, guided=guided, bands=meta.get("bands", 1), **report, **compare(*paths, width))),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-software", action="store_true")
    parser.add_argument("--width", choices=(4096, 8192), type=int, required=True)
    parser.add_argument("--guided", action="store_true")
    args = parser.parse_args()
    run(args.width, args.guided, args.allow_software)
