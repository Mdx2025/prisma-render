"""Keep the geometry claims independent of external photographs."""

from base64 import b64encode
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_animation import ROOT, Session

sys.path.insert(0, str(ROOT / "benchmarks/next"))
from assisted import third_view
from holdout import editing
from agent_stdio import call
from components import fit_parts
from box_boundary import top_seam
from export import png
from vision import Reference


def sample(pixel):
    return png(160, bytes(c for y in range(160) for x in range(160)
                          for c in pixel(x, y)))


def box(x, y):
    if 30 <= x < 130 and 20 <= y < 140:
        return (215, 190, 140) if y < 40 else (85, 64, 52)
    return (0, 0, 0)


def jar(x, y):
    if 16 <= y < 40 and 57 <= x < 103:
        return (40, 100, 194)
    if 40 <= y < 144 and 48 <= x < 112:
        return (230, 160, 92)
    return (0, 0, 0)


def cup(x, y):
    radius = ((x-96)/42)**2 + ((y-78)/42)**2
    if (22 <= x < 99 and 20 <= y < 132) or (x >= 96 and .48 < radius < 1):
        return (180, 104, 82)
    return (0, 0, 0)


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected invalid combination or unidentifiable depth")


def main():
    def ref(pixel):
        return Reference(sample(pixel), 12, isolate=True, keep_rgb=True)

    with subprocess.Popen([ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        s = Session(worker)
        assert len(third_view(s)) == 3
        for label, fixture in (("container", jar), ("carton", box), ("mug", cup)):
            data, info = fit_parts(s, ref(fixture), 150, label)
            assert info["selected"]["mode"] == label
            assert all(editing(s, label, data).values())
        front = ref(box)
        def infer(image, sin):
            return top_seam(image, list(image.rows())[::-1], sin)

        ratio, seam = infer(front, .5)
        assert abs(ratio-.4) < 1e-6 and seam == 40
        reject(lambda: infer(front, 0))
        stripe = ref(lambda x, y: box(x, y) if not 61 <= y <= 67 else box(x, 26))
        reject(lambda: infer(stripe, .5))
        reject(lambda: fit_parts(s, front, 150, "carton", depth=.9, side=front))
        shape, info = fit_parts(s, front, 150, "carton", elevation=30, depth=.4)
        assert info["observed"]["depth_source"] == "supplied"
        assert info["observed"]["depth_to_width"] == .4
        args = dict(mode="carton", png=b64encode(sample(box)).decode(), elevation=30, depth_ratio=.4)
        result = call(s, dict(name="prisma_fit", arguments=args))
        assert json.loads(result[0]["text"]) == shape
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "front.png").write_bytes(sample(box))
            command = [ROOT / "prisma", "fit", "front.png", "--mode", "carton",
                       "--depth-ratio", ".4", "--elevation", "30", "--out", "new.json"]
            out = subprocess.check_output(command, cwd=root)
            assert json.loads(out)["observed"] == info["observed"]
            assert json.loads((root / "new.json").read_bytes()) == shape
    print("PASS component edits, third view, top edge hypothesis and ambiguous input")


if __name__ == "__main__":
    main()
