"""Alternate two Studio workers. Abort on any change to a complete CPU image."""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from common import cli, session

SCENES = (
    ("dial", "examples/studio/dial.json", "examples/studio/tabletop.json"),
    ("espresso", "benchmarks/espresso/espresso.json", "benchmarks/espresso/photo/studio.json"),
    ("mill", "examples/studio/mill.json", "examples/studio/tabletop.json"),
)


def measure(clients, folder, name, mode, settings):
    times = [[], []]
    header = b"P6\n1920 1080\n255\n"
    expected = None
    for trial in range(-1, 6):
        for i in ((1, 0) if trial % 2 else (0, 1)):
            path = folder / f"{name}-{mode}-{trial}-{i}.ppm"
            opts = dict(width=1920, height=1080, spp=4, workers=0, device="cpu", out=str(path), **settings)
            start = perf_counter_ns()
            result = clients[i].action({"render": opts})
            times[i].append((perf_counter_ns() - start) / 1e6)
            data = path.read_bytes()
            path.unlink()
            if (result["device"] != "cpu" or result["spp"] != 4 or not data.startswith(header)
                    or len(data) != len(header) + 1920 * 1080 * 3):
                raise RuntimeError(f"incomplete CPU render: {name} {mode} trial {trial}")
            digest = sha256(data).hexdigest()
            if expected is not None and digest != expected:
                raise RuntimeError(f"changed image: {name} {mode} trial {trial}, worker {i}")
            expected = digest
    before, after = (median(values[1:]) for values in times)
    return dict(scene=name, mode=mode, ppm_sha256=expected, reference_ms=times[0],
                candidate_ms=times[1], saving_pct=round(100 * (1 - after / before), 2),
                wins=sum(b < a for a, b in zip(times[0][1:], times[1][1:])))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    workers = (args.reference, args.candidate)
    hashes = [sha256(p.read_bytes()).hexdigest() for p in workers]
    cases = []
    with ExitStack() as stack:
        folder = Path(stack.enter_context(TemporaryDirectory()))
        clients = []
        for worker in workers:
            client = session(worker)
            stack.enter_context(client.worker)
            clients.append(client)
        for name, scene, config in SCENES:
            for client in clients:
                client.update(cli.read(Path(scene)))
            cases.append(measure(clients, folder, name, "fast", dict(depth=1)))
            cases.append(measure(clients, folder, name, "photo", dict(photo=cli.read(Path(config)))))
    print(json.dumps(dict(worker_sha256=hashes, cases=cases)))


if __name__ == "__main__":
    main()
