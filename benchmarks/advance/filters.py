"""Compare display filters to an independent higher-sample RGB image of fine strands."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from quality import ROOT, Session, compare, decode
from studies import micro


def edges(pixels, width):
    """Unsigned horizontal/vertical differences on 8-bit display luminance."""
    values = [(54 * r + 183 * g + 19 * b + 128) >> 8
              for r, g, b in zip(pixels[::3], pixels[1::3], pixels[2::3])]
    return [abs(a-b) for step in (1, width)
            for i, (a, b) in enumerate(zip(values, values[step:]))
            if step != 1 or (i+1) % width]


def run(session, args):
    model, photo, pose = micro()
    info = session.update(model, pose)
    if info.get("notes") or info["parts"] < 15048:
        raise ValueError("expected the complete fine-strand study")
    out = args.out
    out.mkdir(parents=True, exist_ok=False)

    def capture(label, samples, seed, workers, index=0):
        # The raw reference and the option under test must not inherit
        # a second denoiser from a preset or an installed library.
        light = dict(photo, seed=seed, denoise=label in ("spatial", "detail"),
                     detail=label == "detail", oidn=label == "oidn")
        path = out / f"{label}-{samples}-{index}.png"
        shot = session.frame(dict(photo=light, width=args.width, spp=samples, workers=workers,
                                  device="cpu", out=str(path)))
        if (shot["device"] != "cpu" or shot["backend"] != "photoreal"
                or shot["spp"] != samples or shot.get("samples_taken") is not None):
            raise ValueError("expected fixed CPU render")
        return path, sha256(path.read_bytes()).hexdigest(), shot["render_ms"]

    reference, checksum, elapsed = capture("reference", args.reference, 229, args.workers)
    gradient = edges(decode(reference, args.width), args.width)
    # A fixed mask defined only on the reference does not reward new
    # gradients in a noisy sky or change according to the filter.
    indices = [i for i, v in enumerate(gradient) if v >= 16]
    reference_sum = sum(gradient[i] for i in indices)
    if len(indices) < args.width:
        raise ValueError("too few reference edges")

    records = []
    for samples in args.spp:
        for label in ["raw", "spatial", "detail"] + (["oidn"] if args.oidn else []):
            path, sha, t = capture(label, samples, 0, args.workers)
            profile = edges(decode(path, args.width), args.width)
            quality = compare(reference, path, args.width)
            retention = sum(profile[i] for i in indices) / reference_sum
            error = sum(abs(gradient[i]-profile[i]) for i in indices) / len(indices)
            entry = dict(label=label, spp=samples, seed=0, sha256=sha, render_ms=t,
                         edge_ratio=retention, edge_mae=error, **quality)
            if label == "oidn":
                repeated = [capture(label, samples, 0, n, i+1)[1]
                            for i, n in enumerate((1, args.workers))]
                if repeated != [sha, sha]:
                    raise ValueError("different OIDN pixels after a worker-count change")
                entry["repeated_sha256"] = repeated
            print(label, samples, "RMSE", round(quality["rmse"], 4), "edge MAE", round(error, 4),
                  "ratio", round(retention, 4), flush=True)
            records.append(entry)
    return dict(case="micro", width=args.width, workers=args.workers, pose=pose,
                triangles=info["triangles"], edges=len(indices), reference_spp=args.reference,
                threshold=16, reference_sha256=checksum, reference_seed=229,
                reference_render_ms=elapsed, results=records)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--oidn", action="store_true", help="also exercise an installed OIDN 2.x CPU device")
    p.add_argument("--width", type=int, default=384)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--spp", type=int, nargs="+", default=[16, 48])
    p.add_argument("--reference", type=int, default=256)
    args = p.parse_args()
    if (not 2 <= min(args.spp) <= max(args.spp) < args.reference <= 256
            or len(set(args.spp)) != len(args.spp) or not 1 <= args.workers <= 128):
        p.error("use distinct sample budgets below the reference, and 1–128 workers")
    with subprocess.Popen([ROOT / "build/studio"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as worker:
        result = run(Session(worker), args)
    (args.out / "filters.json").write_text(json.dumps(result, allow_nan=False, indent=2) + "\n")
