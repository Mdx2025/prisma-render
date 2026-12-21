"""Run short CLI edits from the repository root, optionally count command tokens."""
import argparse
import csv
import json
from pathlib import Path
import shlex
import statistics
import subprocess
import time

from measure import digest, pixels

commands = Path(__file__).with_name('iterations.txt').read_text().splitlines()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--tokens', action='store_true', help='count strings only, requires tiktoken')
parser.add_argument('--out', type=Path, default=Path('out/edits'))
args = parser.parse_args()
if args.tokens:
    import tiktoken
    enc = tiktoken.get_encoding('o200k_base')
    counts = [len(enc.encode(line)) for line in commands]
    print('o200k_base tokens per command:', counts, 'median:', statistics.median(counts))
else:
    args.out.mkdir(parents=True)
    results = []
    for line in commands:
        argv = shlex.split(line)
        if argv[0] != './build/atelier':
            raise ValueError('expected the local Atelier executable')
        folder = args.out / Path(argv[2]).name
        argv[2] = str(folder)
        # Pin the original four-worker workload even on larger hosts.
        argv.extend(['--workers', '4'])
        start = time.perf_counter()
        subprocess.run(argv, check=True)
        wall = round(1000 * (time.perf_counter() - start), 3)
        with (folder/'times.csv').open() as f:
            row = next(csv.DictReader(f))
        data = pixels(folder/'frame-000.ppm', 256)
        if (folder/'model.obj').exists() or float(row['obj_ms']) != 0:
            raise ValueError('unwanted export')
        results.append(dict(command=shlex.join(argv), wall_ms=wall,
                            render_ms=float(row['render_ms']), rgb_sha256=digest(data)))
    if len({r['rgb_sha256'] for r in results}) != len(results):
        raise ValueError('unexpected repeated image')
    print('Median wall time (ms):', statistics.median(r['wall_ms'] for r in results))
    (args.out/'edits.json').write_text(json.dumps(results, indent=2)+'\n')
