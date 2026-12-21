"""Recompute summary rows from Atelier measurements; Python standard library."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def read(path):
    def reject(value):
        raise ValueError(f'non-finite value: {value}')
    return json.loads(path.read_text(), parse_constant=reject)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def stills(report):
    print('case      fixed ms   auto ms   ratio   wall ms (fixed/auto)  samples saved  PSNR fixed/auto   MAE fixed/auto')
    pairs = report['pairs']
    check(pairs >= 2 and pairs % 2 == 0, 'expected balanced pairs')
    budget = report['spp'] * report['width']**2
    check(set(report['scenes']) == {'perfume','marine','alloy','lens'}, 'missing case')
    for name, case in report['scenes'].items():
        data = case['runs']
        order = [(i, mode) for i in range(pairs)
                 for mode in ('uniform', 'adaptive')[::(-1 if i % 2 else 1)]]
        check([(row['pair'], row['mode']) for row in data] == order, 'missing or unordered take')
        check(len({row['triangles'] for row in data}) == 1, 'triangle count changed')
        for row in data:
            check(0 < row['render_ms'] <= row['wall_ms'] and row['obj_ms'] == 0, 'invalid timing')
            check(8 * report['width']**2 <= row['samples'] <= budget, 'bad budget')
            if row['mode'] == 'uniform':
                check(row['samples'] == budget, 'incomplete uniform take')
        def med(mode, key):
            return median(row[key] for row in data if row['mode'] == mode)
        fixed, auto = (med(m, 'render_ms') for m in ('uniform','adaptive'))
        wall = [med(m, 'wall_ms') for m in ('uniform','adaptive')]
        saved = 1 - med('adaptive','samples') / budget
        a,b = (case['quality'][m]['full'] for m in ('uniform','adaptive'))
        print(f"{name:<9} {fixed:8.1f} {auto:9.1f} {fixed/auto:6.2f}x {wall[0]:10.1f}/{wall[1]:6.1f}"
              f" {saved:16.1%} {a['psnr_db']:8.2f}/{b['psnr_db']:.2f}   {a['mae']:7.3f}/{b['mae']:.3f}")


def motion(report):
    rows = report['timeline']
    check([r['frame'] for r in rows] == list(range(96)), 'incomplete turn')
    check(len({r['rgb_sha256'] for r in rows}) == 96, 'repeated pose')
    check(all(r['model_ms'] == r['bvh_ms'] == r['obj_ms'] == 0 for r in rows[1:]), 'repeated setup')
    check(all(0 < r['render_ms'] and 0 < r['next_mae'] for r in rows), 'invalid frame')
    ordered = sorted(r['render_ms'] for r in rows)
    step = [r['next_mae'] for r in rows]
    print(f"Turn: {report['width']}px, {report['spp']} spp cap, {len(rows)} unique frames")
    print(f"Median {median(ordered):.2f} ms; p95 {ordered[math.ceil(.95*len(rows))-1]:.2f} ms;"
          f" wall {report['wall_ms']/1000:.2f} s")
    print('Adjacent MAE (94→95, 95→0, 0→1):', step[-2:] + step[:1])
    print('Control PSNR:', {k: v['psnr_db'] for k,v in report['reference_errors'].items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path, nargs='*')
    folder = Path(__file__).with_name('results')
    for file in parser.parse_args().reports or [folder/'stills.json', folder/'spin.json']:
        data = read(file)
        (motion if 'timeline' in data else stills)(data)
