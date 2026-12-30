"""Compare two five-scene paired.py runs after removing the PNG encoding."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

from assess import check, square_hashes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "advance"))
from quality import decode_png


def paired(report, folder):
    host, files = square_hashes(report.name, [json.loads(s) for s in report.read_bytes().splitlines()])
    images = {}
    for case, digest in files.items():
        for tag in ("base", "candidate"):
            data = (folder / f"{case}-{tag}-0.png").read_bytes()
            check(sha256(data).hexdigest() == digest, f"{host}: changed {case} {tag}")
        # Both files have the same digest. Decode once per pair.
        images[case] = decode_png(data, 1080)
    return host, files, images


def compare(left, right):
    hosts, files, images = zip(left, right)
    results = {}
    for case in files[0]:
        a, b = (group[case] for group in images)
        hist = Counter(abs(x-y) for x, y in zip(a, b))
        results[case] = dict(png=[group[case] for group in files],
                             rgb=[sha256(data).hexdigest() for data in (a, b)],
                             absolute_channel_errors={str(k): hist[k] for k in sorted(hist)},
                             rmse=math.sqrt(sum(k*k*n for k, n in hist.items())/len(a)))
    return dict(hosts=hosts, width=1080, height=1080, cases=results)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for side in ("left", "right"):
        parser.add_argument(side + "_report", type=Path)
        parser.add_argument(side + "_directory", type=Path)
    args = parser.parse_args()
    study = compare(paired(args.left_report, args.left_directory),
                    paired(args.right_report, args.right_directory))
    print(json.dumps(study, indent=2, allow_nan=False))
