"""Compare complete CPU files across two or more independently built Studio workers."""
from contextlib import ExitStack
from pathlib import Path
from subprocess import PIPE, Popen
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, "studio")
from cli import Session, read

scenes = [
    ("examples/studio/dial.json", "examples/studio/tabletop.json"),
    ("examples/studio/mill.json", "examples/studio/tabletop.json"),
    ("benchmarks/espresso/espresso.json", "benchmarks/espresso/photo/studio.json"),
]
if len(sys.argv) < 3:
    raise SystemExit("usage: compare_workers.py REFERENCE WORKER [WORKER ...]")

with ExitStack() as stack:
    folder = Path(stack.enter_context(TemporaryDirectory()))
    sessions = [Session(stack.enter_context(Popen([worker], stdin=PIPE, stdout=PIPE)))
                for worker in sys.argv[1:]]
    count = 0
    for scene, config in scenes:
        for session in sessions:
            session.update(read(Path(scene)))
        settings = read(Path(config))
        assert settings["denoise"]
        for w, h, detail in [(33, 19, None), (7, 17, False), (31, 23, True),
                             (113, 73, True), (257, 137, False), (480, 270, True)]:
            opts = {"width": w, "height": h, "spp": 4, "device": "cpu"}
            if detail is not None:
                opts["photo"] = dict(settings, detail=detail)
            for i, session in enumerate(sessions):
                path = folder / f"{count}-{i}.ppm"
                result = session.action({"render": dict(opts, out=str(path))})
                assert result["device"] == "cpu"
                data = path.read_bytes()
                header = f"P6\n{w} {h}\n255\n".encode()
                assert data.startswith(header) and len(data) == len(header) + w * h * 3
                if i == 0:
                    expected = data
                else:
                    assert data == expected, (sys.argv[i+1], scene, w, h, detail)
            count += 1
    print(f"PASS: {count} matching Fast and Photoreal files across {len(sessions)} workers")
