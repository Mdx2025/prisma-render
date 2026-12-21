"""Paired CPU experiment; no Python packages or external assets required."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import time

PROGRAM = 'build/atelier'
CASES = {
    'perfume': ('perfume', '--yaw', '19'),
    'marine': ('perfume', '--marine', '1', '--yaw', '-26', '--aperture', '.12'),
    'alloy': ('alloy',),
    'lens': ('lens',),
}
MODES = {'uniform': '0', 'adaptive': '.12'}
REFERENCE_SEED = 1835017


def pixels(path, width):
    header, size, peak, data = path.read_bytes().split(b'\n', 3)
    if (header, size, peak, len(data)) != (b'P6', f'{width} {width}'.encode(), b'255', 3*width**2):
        raise ValueError(f'bad PPM: {path}')
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def metrics(a, b):
    if not a or len(a) != len(b):
        raise ValueError('unmatched buffers')
    delta = [abs(u-v) for u, v in zip(a, b)]
    mse = sum(x*x for x in delta) / len(delta)
    return dict(mae=round(statistics.mean(delta), 5), worst=max(delta),
                p99=sorted(delta)[math.ceil(.99 * len(delta))-1],
                psnr_db=round(10*math.log10(255**2 / mse), 3) if mse else None)


def crop(data, width):
    # Central half of the image, fixed before measuring, includes the front label.
    return b''.join(data[(y*width + width//4)*3:(y*width + 3*width//4)*3]
                    for y in range(width//4, 3*width//4))


def render(path, args, width, spp, mode, frames=1, seed=0, workers=4, obj=0):
    scene, *options = args
    cmd = [PROGRAM, scene, str(path), *options, '--width', str(width), '--spp', str(spp),
           '--adaptive', MODES[mode], '--frames', str(frames), '--seed', str(seed),
           '--workers', str(workers), '--obj', str(obj)]
    start = time.perf_counter()
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    elapsed = (time.perf_counter()-start)*1000
    with (path/'times.csv').open() as stream:
        rows = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
    if len(rows) != frames or len(list(path.glob('*.ppm'))) != frames:
        raise ValueError(f'wrong frame count: {path}')
    for i, row in enumerate(rows):
        count = row['samples']
        if row['frame'] != i or not (width**2*min(8, spp) <= count <= width**2*spp):
            raise ValueError(f'bad frame or budget: {row}')
        if mode == 'uniform' and count != width**2*spp:
            raise ValueError('incorrect uniform sample count')
    return rows, round(elapsed, 3)


def environment():
    cpu = Path('/proc/cpuinfo')
    model = next((line.split(':', 1)[1].strip() for line in cpu.read_text().splitlines()
                  if line.startswith('model name')), '') if cpu.exists() else platform.processor()
    sources = [*Path('include/prisma').glob('*.hpp'), *Path('benchmarks/atelier').glob('*pp'),
               Path('benchmarks/atelier/measure.py'), Path('Makefile')]
    return dict(cpu=model, system=platform.system(), arch=platform.machine(), workers=4,
                compiler=subprocess.check_output([os.getenv('CXX', 'g++'), '--version'],
                                                 text=True).splitlines()[0],
                flags=os.getenv('CXXFLAGS', 'Makefile defaults'),
                source_sha256={str(p): digest(p.read_bytes()) for p in sorted(sources)})


def compare(root, width=256, pairs=4, spp=32, reference=192):
    report = dict(environment=environment(), width=width, pairs=pairs, spp=spp,
                  reference_spp=reference, reference_seed=REFERENCE_SEED, modes=MODES,
                  scenes={})
    for name, args in CASES.items():
        folder = root/name
        folder.mkdir()
        render(folder/'reference', args, width, reference, 'uniform', seed=REFERENCE_SEED)
        target = pixels(folder/'reference/frame-000.ppm', width)
        runs, quality, images = [], {}, {}
        for mode in MODES:
            render(folder/f'warm-{mode}', args, width, spp, mode)
        for i in range(pairs):
            for mode in list(MODES)[::(-1 if i % 2 else 1)]:
                path = folder/f'{i}-{mode}'
                rows, elapsed = render(path, args, width, spp, mode)
                data = pixels(path/'frame-000.ppm', width)
                if images.setdefault(mode, data) != data:
                    raise ValueError(f'non-repeatable {name}/{mode}')
                runs.append(dict(pair=i, mode=mode, wall_ms=elapsed, **rows[0]))
        for mode, data in images.items():
            quality[mode] = dict(rgb_sha256=digest(data), full=metrics(data, target),
                                 center=metrics(crop(data, width), crop(target, width)))
        report['scenes'][name] = dict(options=args, runs=runs, quality=quality,
                                      reference_rgb_sha256=digest(target),
                                      adaptive_vs_uniform=metrics(images['uniform'], images['adaptive']))
        print(name, quality, flush=True)
    (root/'stills.json').write_text(json.dumps(report, indent=2)+'\n')


def spin(root, width=480, spp=24, count=96):
    args = CASES['perfume']
    folder = root/'turn'
    rows, elapsed = render(folder, args, width, spp, 'adaptive', frames=count, obj=1)
    render(root/'closure', ('perfume', '--yaw', '-341'), width, spp, 'adaptive', workers=1)
    previous = first = None
    hashes, errors = set(), {}
    with (root/'turn.ppm').open('wb') as raw:
        for i, row in enumerate(rows):
            frame = folder/f'frame-{i:03}.ppm'
            data = pixels(frame, width)
            raw.write(frame.read_bytes())
            key = digest(data)
            if key in hashes:
                raise ValueError(f'repeated frame: {i}')
            hashes.add(key)
            row['rgb_sha256'] = key
            if i == 0:
                first = data
                if first != pixels(root/'closure/frame-000.ppm', width):
                    raise ValueError('360 degree return or worker mismatch')
            else:
                rows[i-1]['next_mae'] = metrics(previous, data)['mae']
            previous = data
    rows[-1]['next_mae'] = metrics(previous, first)['mae']
    for i in (0, 24, 48, 72, 95):
        path = root/f'high-{i}'
        yaw = (19 + 360*i/count + 180) % 360 - 180
        render(path, ('perfume', '--yaw', str(yaw)), width, 128, 'uniform', seed=REFERENCE_SEED)
        errors[i] = metrics(pixels(folder/f'frame-{i:03}.ppm', width),
                            pixels(path/'frame-000.ppm', width))
    report = dict(environment=environment(), width=width, spp=spp, frames=count,
                  options=args, adaptive=MODES['adaptive'], wall_ms=elapsed,
                  reference_spp=128, reference_seed=REFERENCE_SEED,
                  full_turn_control='identical RGB, one worker at yaw -341 vs four at 19',
                  reference_errors=errors, timeline=rows)
    (root/'spin.json').write_text(json.dumps(report, indent=2)+'\n')
    print(count, 'unique frames; seam and neighbors:', [rows[i]['next_mae'] for i in (-2,-1,0)])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', choices=['compare', 'spin'])
    parser.add_argument('output', type=Path)
    options = parser.parse_args()
    options.output.mkdir(parents=True)
    (compare if options.experiment == 'compare' else spin)(options.output)
