"""Validate WebGPU output, or time matched command-line runs on real hardware."""
import argparse
from hashlib import sha256
import json
from math import log10
from pathlib import Path
import platform
from statistics import median
from subprocess import run
from tempfile import TemporaryDirectory
import time

PROGRAM = ['node', 'examples/compute/render.mjs']
CASES = {
    'Knot': ('knot', []),
    'Amber': ('perfume', ['--yaw', '19']),
    'Marine': ('perfume', ['--yaw', '-26', '--marine', '1', '--aperture', '.12']),
    'Alloy': ('alloy', []),
    'Lens': ('lens', []),
}


def compare(cpu, gpu, width, glass):
    def pixels(file):
        kind, size, peak, data = file.read_bytes().split(b'\n', 3)
        assert (kind, size, peak) == (b'P6', f'{width} {width}'.encode(), b'255')
        assert len(data) == 3 * width * width
        return data

    a, b = pixels(cpu), pixels(gpu)
    delta = [abs(x-y) for x, y in zip(a, b)]
    mse = sum(d*d for d in delta)/len(delta)
    psnr = 10*log10(255**2/mse) if mse else float('inf')
    mae = sum(delta)/len(delta)
    # Repeated refraction near the meniscus and base amplifies float differences.
    minimum, maximum = (38, .5) if glass else (45, .25)
    if psnr < minimum or mae > maximum:
        raise ValueError(f'{cpu.name}: PSNR {psnr}, MAE {mae} outside comparison limits')
    return dict(cpu_sha256=sha256(a).hexdigest(), gpu_sha256=sha256(b).hexdigest(),
                psnr_db=round(psnr, 4) if mse else None, mae=round(mae, 7), peak=max(delta),
                channels_over_2=sum(d > 2 for d in delta))


def pair(name, frames, width, spp, software, reverse, guards, output=None):
    subject, flags = CASES[name]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        cpu, gpu = root/'cpu', root/'gpu'
        options = list(map(str, (frames, width, spp)))
        cmd = [*PROGRAM, subject, *options, gpu, *flags]
        if software:
            cmd.append('--allow-software')
        if subject == 'knot':
            reference = ['build/knot', *options, cpu, '4']
            obj = 'knot.obj'
        else:
            reference = ['build/atelier', subject, cpu, '--width', str(width), '--spp',
                         str(spp), '--frames', str(frames), '--workers', '4', '--adaptive', '0', *flags]
            obj = 'model.obj'
        times = {}
        for key, command in [('cpu', reference), ('gpu', cmd)][::(-1 if reverse else 1)]:
            start = time.perf_counter()
            run(command, check=True)
            times[key] = round(1000*(time.perf_counter()-start), 3)
        assert (cpu/obj).read_bytes() == (gpu/obj).read_bytes()
        report = json.loads((gpu/'timings.json').read_text())
        if report['fallback'] and not software:
            raise RuntimeError('benchmark requires a hardware adapter')
        assert (report['width'], report['spp'], report['frames']) == (width, spp, frames)
        assert [r['frame'] for r in report['timeline']] == list(range(frames))
        files = sorted(cpu.glob('*.ppm'))
        checks = [compare(f, gpu/f.name, width, subject == 'perfume') for f in files]
        assert len({v['gpu_sha256'] for v in checks}) == len(list(gpu.glob('*.ppm'))) == frames
        print(name, [(c['psnr_db'], c['mae'], c['peak']) for c in checks], flush=True)
        if output is not None:
            for label, folder in [('cpu', cpu), ('gpu', gpu)]:
                (output/f'{name}-{label}.ppm').write_bytes((folder/'frame-000.ppm').read_bytes())
            fields = ['subject', 'width', 'spp', 'backend', 'description', 'architecture', 'vendor',
                      'fallback', 'settings']
            return {**{k: report[k] for k in fields if k in report}, **checks[0]}
        if guards:
            if report['fallback']:
                result = run([*PROGRAM, subject, *options, root/'forbidden'], capture_output=True)
                assert result.returncode and b'Software adapter' in result.stderr
                assert not (root/'forbidden').exists()
            assert run(cmd, capture_output=True).returncode != 0
            for scene, count, extra in [('knot','0',[]), ('bad','1',[]), ('lens','1',['--marine','1']),
                                        ('perfume','1',['--yaw','NaN']), ('alloy','1',['--rough','0x1'])]:
                bad = [*PROGRAM, scene, count, '32', '2', root/'bad', *extra]
                if software:
                    bad.append('--allow-software')
                assert run(bad, capture_output=True).returncode != 0
            assert not (root/'bad').exists()
        return dict(wall_ms=times, quality=checks, adapter=report)


def workload(name):
    return (1, 512, 8) if name == 'Knot' else (1, 256, 32)


def evidence(path, software):
    path.mkdir(parents=True)
    results = {name: pair(name, *workload(name), software, False, False, path) for name in CASES}
    (path/'quality.json').write_text(json.dumps(results, indent=2)+'\n')


def benchmark(path):
    if path.exists():
        raise ValueError('choose a new JSON file')
    results = {}
    for name in CASES:
        size = workload(name)
        warm = pair(name, *size, False, False, False)
        rows = [pair(name, *size, False, i % 2 == 1, False) for i in range(4)]
        for row in rows:
            for field in ('description', 'backend', 'vendor', 'architecture'):
                assert row['adapter'][field] == warm['adapter'][field]
        wall = {m: median(row['wall_ms'][m] for row in rows) for m in ('cpu','gpu')}
        results[name] = dict(runs=rows, median_ms=wall, cpu_over_gpu=wall['cpu']/wall['gpu'])
        print(name, 'median wall ms:', wall)
    with path.open('x') as out:
        json.dump(dict(system=platform.system(), arch=platform.machine(), cpu_workers=4,
                       results=results), out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('run without -O to keep validation enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, metavar='NEW_DIRECTORY',
                        help='write five matched PPM pairs and quality.json, without timings')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--allow-software', action='store_true')
    mode.add_argument('--benchmark', type=Path, metavar='NEW_JSON')
    args = parser.parse_args()
    if args.evidence and args.benchmark:
        parser.error('choose either --evidence or --benchmark')
    if args.evidence:
        evidence(args.evidence, args.allow_software)
    elif args.benchmark:
        benchmark(args.benchmark)
    else:
        for name in CASES:
            # Partial workgroups, multiple dispatches, fresh accumulation per frame.
            size = (3, 131, 5) if name == 'Knot' else (1, 128, 12)
            pair(name, *size, args.allow_software, False, name == 'Knot')
        print('PASS: WebGPU poses, multi-pass sampling, CPU comparison and CLI guards')
