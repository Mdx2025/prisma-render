"""A Linux worker with a limited private heap, not a limit on total RSS."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from quality import ROOT, Session, decode
from create import Scene

MIB = 1024 * 1024


def usage(pid):
    status = Path(f"/proc/{pid}/status").read_text()
    return {
        name[:-1]: int(value) * 1024
        for line in status.splitlines()
        if line.startswith(("VmData:", "VmHWM:", "RssAnon:", "RssFile:"))
        for name, value, _ in (line.split(),)
    }


def measure(args, label, model, scratch, limit):
    import resource

    def restrict():
        # Affect this new Studio worker only, not Python, the host or other jobs.
        resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))

    env = dict(os.environ, PRISMA_SCRATCH_DIR=str(scratch) if scratch else "")
    path = args.out / f"{label}.png"
    row = dict(mode=label, data_limit=limit)
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        env=env, preexec_fn=restrict if limit else None,
    ) as worker:
        s = Session(worker)
        try:
            info = s.update(model)
        except ValueError as e:
            # An unrelated allocation failure, a crash or an incomplete file
            # is never evidence that the scratch run can complete.
            if label != "limited" or "bad_alloc" not in str(e) or path.exists():
                raise
            return dict(row, outcome="allocation refused during build")
        if info.get("notes"):
            raise ValueError(info["notes"])
        shot = s.frame(dict(device="cpu", width=160, spp=8, workers=2, out=str(path),
                            photo=dict(bounces=4, floor_radius=220)))
        if shot["device"] != "cpu":
            raise ValueError("unexpected device")
        rgb = decode(path, 160)
        if max(rgb) - min(rgb) < 32:
            raise ValueError("invalid contrast")
        live, peak = map(int, s.request("scratch"))
        return dict(row, outcome="ok", triangles=info["triangles"], mapped_bytes=live,
                    mapped_peak=peak, sha256=sha256(path.read_bytes()).hexdigest(),
                    **usage(worker.pid))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--data-mib", default=96, type=int)
    parser.add_argument("--sides", default=1152, choices=(768, 1152, 1536), type=int)
    args = parser.parse_args()
    if not sys.platform.startswith("linux") or not Path("/proc/self/status").is_file():
        parser.error("requires Linux with /proc and RLIMIT_DATA")
    if not 48 <= args.data_mib <= 512:
        parser.error("use a data limit of 48 to 512 MiB")
    limit = args.data_mib * MIB
    args.out.mkdir(parents=True, exist_ok=False)
    if shutil.disk_usage(args.out).free < 2 * 1024 * MIB:
        raise ValueError("reserve at least 2 GiB of scratch space")
    scene = Scene(eye=[80, 90, 196], target=[0, 48, 0], fov=35)
    scene.material("gold", "polishedBrass")
    scene.part("sphere", "sphere", "gold", radius=49, sides=args.sides, pos=[0, 49, 0])
    with TemporaryDirectory(dir=args.out) as folder:
        results = [
            measure(args, "reference", scene.data, None, None),
            measure(args, "limited", scene.data, None, limit),
            measure(args, "paged", scene.data, folder, limit),
        ]
        if list(Path(folder).iterdir()):
            raise ValueError("scratch file leaked")
    if len({(r["triangles"], r["sha256"]) for r in results if r["outcome"] == "ok"}) != 1:
        raise ValueError("paged result differs")
    report = dict(width=160, spp=8, workers=2, sides=args.sides, results=results)
    print(json.dumps(report, indent=2))
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
