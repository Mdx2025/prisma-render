"""Small CPU/WebGPU image controls, not a GPU speed measurement."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from quality import ROOT, Session, compare, read
from studies import STUDIES


def capture(worker, args, case, spp):
    if args.studies:
        session = Session(worker)
        model, photo, pose = STUDIES[case]()
        model, photo = json.loads(json.dumps([model, photo]))
        photo["detail"] = True
        report = session.update(model, pose)
        details = dict(pose=pose, triangles=report["triangles"])
    else:
        session = Session(worker, args.inputs)
        report = session.update(read(args.inputs / f"{case}.json"))
        photo = read(args.inputs / f"{case}-lit.json")
        details = {}
    if report.get("notes"):
        raise ValueError("an asset was omitted")
    images = {}
    for tag in ("cpu", "gpu"):
        path = args.out / f"{case}-{spp}-{tag}.png"
        images[tag] = path
        shot = session.frame(dict(
            photo=photo, device=tag, allow_software=tag == "gpu" and args.allow_software,
            width=args.width, spp=spp, out=str(path),
        ))
        assert shot["device"] == tag and shot["width"] == args.width and shot["spp"] == spp
    if shot["fallback"]:
        assert args.allow_software and shot["render_ms"] is shot["total_ms"] is None
    diff = compare(images["cpu"], images["gpu"], args.width)
    return dict(
        case=case, width=args.width, spp=spp, adapter=shot["adapter"], software=shot["fallback"],
        sha256={k: sha256(p.read_bytes()).hexdigest() for k, p in images.items()},
        within_profile_image_limits=diff["rmse"] <= 1 and diff["within_two"] >= .995, **details, **diff,
    )


def main():
    cases = ["Lens", "Wish", "Bloom", "Tide", "Field"]
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--inputs", type=Path, default=Path("build/originals"))
    parser.add_argument("--width", type=int, default=64)
    parser.add_argument("--spp", type=int, nargs="+", help="default: 4 and 32; 8 for studies")
    parser.add_argument("--studies", action="store_true",
                        help="use the built-in art studies instead of build/originals")
    parser.add_argument("--cases", nargs="+", choices=cases + list(STUDIES))
    parser.add_argument("--require-agreement", action="store_true",
                        help="fail after all captures if any pair exceeds the image tolerance")
    parser.add_argument("--allow-software", action="store_true")
    args = parser.parse_args()
    available = list(STUDIES) if args.studies else cases
    args.cases = args.cases or available
    args.spp = args.spp or ([8] if args.studies else [4, 32])
    if not set(args.cases) <= set(available):
        parser.error("select cases from the same group: " + ", ".join(available))
    if len(set(args.cases)) != len(args.cases) or len(set(args.spp)) != len(args.spp):
        parser.error("duplicate case or sample count")
    args.out.mkdir(parents=True, exist_ok=False)
    outside = []
    with subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        with (args.out / "devices.jsonl").open("x") as rows:
            for case in args.cases:
                for spp in args.spp:
                    record = capture(worker, args, case, spp)
                    if not record["within_profile_image_limits"]:
                        outside.append(f"{case}@{spp}")
                    print(json.dumps(record), file=rows, flush=True)
                    print(case, spp, record["adapter"], record["rmse"], record["within_two"],
                          flush=True)
    if outside and args.require_agreement:
        raise SystemExit("Outside image tolerance: " + ", ".join(outside))


if __name__ == "__main__":
    main()
