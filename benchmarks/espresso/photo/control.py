"""CPU control, original or V2 geometry and neutral lighting. Run from repo root."""

import argparse
from pathlib import Path
import json
import subprocess
import time
from statistics import median

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
parser = argparse.ArgumentParser()
parser.add_argument("directory", type=Path)
parser.add_argument("spp", type=int, nargs="?", default=64)
parser.add_argument("--width", type=int, choices=(384, 1024), default=384)
parser.add_argument("--morning", action="store_true", help="second camera and V2 model")
parser.add_argument(
    "--memory", action="store_true", help="also read Linux CLI and worker RSS peaks"
)
args = parser.parse_args()
folder = args.directory.resolve()
spp = args.spp
if not 1 <= spp <= 256:
    parser.error("spp must be 1..256")
folder.mkdir(parents=True)
config = json.loads((HERE / "control.json").read_text())
# Catch drift between the model cameras and the conversion in cycles.py.
source = HERE.parent / "espresso.json"
expected = dict(eye=[465, 364, 760], target=[0, 138, 9], fov=27.6)
counts = (150, 55626)
if args.morning:
    from takes import take

    scene, _ = take("morning", folder)
    source = folder / "morning.json"
    source.write_text(json.dumps(scene, indent=2) + "\n")
    expected = dict(eye=[-365, 321, 750], target=[0, 134, 14], fov=32)
    counts = (418, 138046)
assert json.loads(source.read_text())["camera"] == expected
with subprocess.Popen(
    [ROOT / "prisma", "live", source],
    text=True,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
) as p:

    def request(data=None):
        if data:
            print(json.dumps(data), file=p.stdin, flush=True)
        response = json.loads(p.stdout.readline())
        assert response["ok"], response
        return response

    head = request()
    assert (head["parts"], head["triangles"]) == counts
    request({"export": str(folder / "Espresso.glb")})
    times = []
    for i in range(4):
        begin = time.perf_counter()
        result = request(
            {
                "render": dict(
                    photo=config,
                    width=args.width,
                    spp=spp,
                    workers=3,
                    out=str(folder / f"prisma{i}.exr"),
                )
            }
        )
        wall = time.perf_counter() - begin
        if i:
            times.append(wall)
        print(result, flush=True)
    print(
        json.dumps(
            dict(threads=3, width=args.width, spp=spp, seconds=times, median=median(times))
        )
    )
    if args.memory:
        # Read before the optional display render, while both processes live.
        # Their individual peaks need not occur at the same instant.
        def peak(pid):
            lines = Path(f"/proc/{pid}/status").read_text().splitlines()
            value, unit = next(s.split()[1:] for s in lines if s.startswith("VmHWM:"))
            assert unit == "kB" and int(value) > 0
            return int(value)

        children = Path(f"/proc/{p.pid}/task/{p.pid}/children").read_text()
        (native,) = children.split()
        print(json.dumps(dict(cli_peak_kib=peak(p.pid), worker_peak_kib=peak(native))))
    request(
        {
            "render": dict(
                photo=config,
                width=args.width,
                spp=spp,
                workers=3,
                out=str(folder / "prisma.png"),
            )
        }
    )
    p.stdin.close()
    assert p.wait() == 0
