"""Run from the repo root with both revisions built. No third-party Python dependencies."""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
from tempfile import TemporaryDirectory
import time

CASES = {
    'Knot': ('knot', '1', '512', '8'),
    'Knot turn': ('knot', '48', '320', '4'),
    'Amber': ('atelier', 'perfume', '--yaw', '19'),
    'Marine': ('atelier', 'perfume', '--yaw', '-26', '--marine', '1', '--aperture', '.12'),
    'Alloy': ('atelier', 'alloy'),
    'Lens': ('atelier', 'lens'),
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sources(root):
    files = [root/'Makefile', *root.glob('include/prisma/*.hpp'),
             *root.glob('examples/knot/*pp'), *root.glob('benchmarks/atelier/*pp')]
    return {str(f.relative_to(root)): digest(f) for f in sorted(files)}


def take(folder, version, root, case):
    exe, *options = case
    dest = folder/'take'
    binary = root/'build'/exe
    if exe == 'knot':
        # The original example hardcodes four workers.
        cmd = [binary, *options, dest] + ([] if version == 'base' else ['4'])
        frames = int(options[0])
    else:
        cmd = [binary, options[0], dest, *options[1:], '--width', '256', '--spp', '16',
               '--workers', '4', '--obj', '1', '--adaptive', '.12', '--seed', '0']
        frames = 1
    start = time.perf_counter()
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    wall = round((time.perf_counter()-start)*1000, 3)
    data = dict(version=version, wall_ms=wall)
    if exe == 'atelier':
        with (dest/'times.csv').open() as stream:
            row, = csv.DictReader(stream)
            data.update({k: float(v) for k, v in row.items()})
    files = [dest/('knot.obj' if exe == 'knot' else 'model.obj')]
    files.extend(dest/f'frame-{i:03}.ppm' for i in range(frames))
    if len(list(dest.glob('*.ppm'))) != frames:
        raise ValueError('wrong frame count')
    return data, {file.name: digest(file) for file in files}


def compare(roots, case):
    reference = None
    samples = None
    runs = []
    for pair in range(-1, 4):
        for version in list(roots)[::(-1 if pair in (1, 3) else 1)]:
            with TemporaryDirectory() as tmp:
                row, hashes = take(Path(tmp), version, roots[version], case)
            if reference is None:
                reference, samples = hashes, row.get('samples')
            if hashes != reference or row.get('samples') != samples:
                raise ValueError(f'{case}: output or sample count changed in {version}, pair {pair}')
            if pair >= 0:
                runs.append(dict(pair=pair, **row))
    medians = {v: statistics.median(r['wall_ms'] for r in runs if r['version'] == v)
               for v in roots}
    saved = round(100*(1-medians['candidate']/medians['base']), 2)
    return dict(case=case, files_sha256=reference, runs=runs, median_ms=medians, saved_pct=saved)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path, help='Built checkout of f073445')
    parser.add_argument('output', type=Path, help='New JSON file')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('choose a new output file')
    roots = {'base': args.baseline, 'candidate': Path('.')}
    cpu = Path('/proc/cpuinfo')
    model = next((line.split(':',1)[1].strip() for line in cpu.read_text().splitlines()
                  if line.startswith('model name')), '') if cpu.exists() else platform.processor()
    binaries = {v: {name: digest(root/'build'/name) for name in ('knot', 'atelier')}
                for v, root in roots.items()}
    compiler = subprocess.check_output([os.getenv('CXX', 'g++'), '--version'],
                                       text=True).splitlines()[0]
    source_hashes = {v: sources(root) for v, root in roots.items()}
    results = {}
    for name, case in CASES.items():
        result = results[name] = compare(roots, case)
        print(name, result['median_ms'], result['saved_pct'], '% saved', flush=True)
    with args.output.open('x') as out:
        json.dump(dict(cpu=model, arch=platform.machine(), system=platform.system(), workers=4,
                       compiler=compiler, flags=os.getenv('CXXFLAGS', 'Makefile defaults'),
                       source_sha256=source_hashes, binaries_sha256=binaries, results=results),
                  out, indent=2)
        out.write('\n')
