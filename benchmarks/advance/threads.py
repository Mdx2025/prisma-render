"""Vary CPU workers on a single machine. Single pairs, not medians."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from quality import ROOT, Session, compare, read


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("build/originals"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--spp", type=int, default=192)
    parser.add_argument("--workers", type=int, nargs=2, default=(4, 16))
    parser.add_argument("--edge-samples", type=int, default=64)
    parser.add_argument("--noise", type=float, default=0.06)
    args = parser.parse_args()
    if len(set(args.workers)) != 2 or not all(1 <= t <= 128 for t in args.workers):
        parser.error("specify two distinct worker counts from 1 to 128")
    if not 1 <= args.edge_samples <= args.spp <= 256 or not 0 < args.noise <= 1:
        parser.error("expected 1 <= edge-samples <= spp <= 256 and noise in (0, 1]")
    args.out.mkdir(parents=True, exist_ok=False)
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc, (args.out / "threads.jsonl").open("x") as log:
        session = Session(proc, args.inputs)
        for index, name in enumerate(("Lens", "Wish", "Bloom", "Tide", "Field")):
            model = read(args.inputs / (name + ".json"))
            photo = read(args.inputs / (name + "-lit.json"))
            info = session.update(model)
            if info.get("notes") or photo.get("noise"):
                raise ValueError("expected a complete fixed-sample reference")
            base = None
            # Alternate counts to reduce ordering bias. Adaptive is always last.
            order = list(args.workers)
            if index % 2:
                order.reverse()
            for n, mode in [(n, "fixed") for n in order] + [(args.workers[1], "adaptive")]:
                path = args.out / f"{name}-{n}-{mode}.png"
                options = {}
                if mode == "adaptive":
                    options.update(noise=args.noise, edge_samples=args.edge_samples)
                shot = session.frame(dict(
                    out=str(path), photo=dict(photo, **options), device="cpu",
                    workers=n, spp=args.spp, width=args.width,
                ))
                if shot["device"] != "cpu" or shot["spp"] != args.spp:
                    raise ValueError("unexpected device or sample budget")
                digest = sha256(path.read_bytes()).hexdigest()
                if base is None:
                    base = path
                if mode == "fixed" and path.read_bytes() != base.read_bytes():
                    raise ValueError(f"fixed pixels differ for {name}")
                result = dict(case=name, workers=n, mode=mode, width=args.width,
                              spp=args.spp, render_ms=shot["render_ms"], sha256=digest,
                              mean_spp=shot.get("mean_spp", args.spp), **options)
                if mode == "adaptive":
                    result.update(error=compare(base, path, args.width))
                print(json.dumps(result), file=log, flush=True)
                print(name, n, mode, round(shot["render_ms"] / 1000, 3), digest[:12], flush=True)
    print("PASS all fixed pairs identical")


if __name__ == "__main__":
    main()
