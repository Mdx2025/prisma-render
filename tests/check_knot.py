"""Exercise the OBJ and frame sequence produced by the knot example."""
from collections import Counter
from math import dist, isfinite
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory


def check_mesh(path):
    vertices, normals, edges = [], [], Counter()
    for line in path.read_text().splitlines():
        kind, *fields = line.split()
        if kind in ('v', 'vn'):
            xyz = tuple(map(float, fields))
            assert len(xyz) == 3 and all(map(isfinite, xyz))
            if kind == 'vn':
                assert abs(dist(xyz, (0, 0, 0)) - 1) < 1e-5
            (vertices if kind == 'v' else normals).append(xyz)
        else:
            assert kind == 'f' and len(fields) == 3
            face = []
            for field in fields:
                vertex, normal = map(int, field.split('//'))
                assert 1 <= vertex == normal <= len(vertices)
                face.append(vertex)
            assert len(set(face)) == 3
            edges.update(zip(face, face[1:] + face[:1]))
    assert len(vertices) == len(normals) == 256 * 48
    assert len(edges) == 3 * 24576
    # Every directed edge has exactly one opposite, including both wrap seams.
    assert all(count == edges[b, a] == 1 for (a, b), count in edges.items())


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    for count in (1, 8):
        out = root / str(count)
        run(['build/knot', str(count), '64', '2', out], check=True)
        check_mesh(out / 'knot.obj')
        frames = sorted(out.glob('*.ppm'))
        assert len(frames) == count
        pixels = set()
        for i, frame in enumerate(frames):
            assert frame.name == f'frame-{i:03}.ppm'
            header, size, peak, data = frame.read_bytes().split(b'\n', 3)
            assert (header, size, peak) == (b'P6', b'64 64', b'255')
            assert len(data) == 64 * 64 * 3 and data != data[:3] * (64 * 64)
            pixels.add(data)
        assert len(pixels) == count
    run(['build/knot', '1', '64', '2', root/'solo', '1'], check=True)
    assert (root/'solo/frame-000.ppm').read_bytes() == (root/'1/frame-000.ppm').read_bytes()
    for workers in ('0', '129', '4x'):
        assert run(['build/knot', '1', '64', '2', root/'bad', workers], capture_output=True).returncode
        assert not (root/'bad').exists()
    for invalid in ('0', '361', '2x'):
        assert run(['build/knot', invalid, '64', '2', root / 'bad']).returncode != 0
        assert not (root / 'bad').exists()
    assert run(['build/knot', '1', '64', '2', root / '8']).returncode != 0
    for name in ('knot.obj', 'frame-000.ppm'):
        assert (root / '1' / name).read_bytes() == (root / '8' / name).read_bytes()
    print('PASS: closed mesh, distinct poses, repeatable first frame and input checks')
