"""Small integration controls for model topology and isolated CLI edits."""
from collections import Counter
import csv
from math import isclose, sqrt
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

program = 'build/atelier'


def inspect(path, expected_faces, border):
    points, normals, edges = [], [], Counter()
    for line in path.read_text().splitlines():
        tag, *parts = line.split()
        if tag == 'v':
            points.append(tuple(map(float, parts)))
        elif tag == 'vn':
            normals.append(tuple(map(float, parts)))
        elif tag == 'f':
            ids = []
            for pair in parts:
                v, n = map(int, pair.split('//'))
                assert 0 < v == n <= len(points)
                ids.append(v)
            assert len(set(ids)) == 3
            edges.update(zip(ids, ids[1:] + ids[:1]))
    assert len(points) == len(normals) and len(edges) == expected_faces*3
    assert all(count == 1 for count in edges.values())
    assert all(isclose(sqrt(sum(c*c for c in n)), 1, abs_tol=1e-5) for n in normals)
    # Only the intentional, single-sheet meniscus ends at the cavity.
    rim = [(a,b) for a,b in edges if (b,a) not in edges]
    assert len(rim) == border
    if rim:
        assert all(isclose(points[a-1][1], 1.835, abs_tol=1e-5) for a,b in rim)
    return [max(axis)-min(axis) for axis in zip(*points)]


def take(scene, name, *args):
    folder = root/name
    run([program, scene, folder, '--width', '80', '--spp', '12', *args], check=True)
    data = (folder/'frame-000.ppm').read_bytes()
    assert data.startswith(b'P6\n80 80\n255\n') and len(set(data[-19200:])) > 32
    with (folder/'times.csv').open() as stream:
        row = next(csv.DictReader(stream))
    return data, int(row['samples'])


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    original, count = take('perfume', 'a')
    size = inspect(root/'a/model.obj', 38112, 96)
    assert all(isclose(a,b,abs_tol=1e-5) for a,b in zip(size, [2.1,2.985,1.12]))
    assert 80*80*8 < count < 80*80*12
    assert take('perfume','one','--workers','1','--obj','0') == (original, count)
    assert not (root/'one/model.obj').exists()
    for key, arg in [('density','0'),('light','35'),('rough','.5'),('marine','1')]:
        edited, _ = take('perfume', key, '--'+key, arg)
        assert edited != original
        assert (root/key/'model.obj').read_bytes() == (root/'a/model.obj').read_bytes()
    _, uniform = take('lens', 'lens', '--adaptive','0')
    assert uniform == 80*80*12
    inspect(root/'lens/model.obj', 48768, 0)
    take('alloy','alloy')
    inspect(root/'alloy/model.obj', 64512, 0)
    for bad in (['--rough','nan'], ['--seed','-1'], ['--spp','513'], ['--light'],
                ['--yaw','-1.5x'], ['--density',''], ['--aperture',' .1'], ['--light','inf']):
        assert run([program, 'perfume', root/'bad', *bad], capture_output=True).returncode != 0
        assert not (root/'bad').exists()
    assert run([program, 'perfume', root/'a'], capture_output=True).returncode != 0
    assert (root/'a/frame-000.ppm').read_bytes() == original
    print('PASS: Atelier topology, dimensions, stable geometry, edits, budgeting and CLI guards')
