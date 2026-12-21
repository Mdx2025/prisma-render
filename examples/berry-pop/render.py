"""Write RGB frames from the Prisma CPU renderer into sRGB PNG containers."""

import argparse
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import zlib


def chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))


def encode(ppm):
    with ppm.open('rb') as src:
        if src.readline() != b'P6\n':
            raise ValueError('Expected a binary RGB frame')
        width, height = map(int, src.readline().split())
        if src.readline() != b'255\n' or width < 1 or height < 1:
            raise ValueError('Invalid RGB header')
        data = src.read()
    if len(data) != width * height * 3:
        raise ValueError('Incomplete RGB frame')
    stride = 3 * width
    scan = b''.join(b'\x00' + data[i:i + stride] for i in range(0, len(data), stride))
    png = (b'\x89PNG\r\n\x1a\n' +
           chunk(b'IHDR', struct.pack('>2I5B', width, height, 8, 2, 0, 0, 0)) +
           chunk(b'sRGB', b'\0') + chunk(b'IDAT', zlib.compress(scan, 4)) + chunk(b'IEND', b''))
    ppm.with_suffix('.png').write_bytes(png)
    ppm.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('frames', nargs='+', type=int, choices=(0, 1), help='0: raspberry, 1: strawberry')
    p.add_argument('--width', type=int, default=1280, help='Square output, multiple of 16')
    p.add_argument('--spp', type=int, default=8, help='Camera samples per pixel')
    p.add_argument('--threads', type=int, help='CPU workers (default: automatic)')
    p.add_argument('--macro', action='store_true', help='Use a tighter crop')
    p.add_argument('--out', type=Path, default=Path('out'))
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    program = Path('build/berry-pop').resolve()
    # Place the working set beside the target. The final rename is atomic even
    # for a long batch, so the observer never gets a partially written PNG.
    with TemporaryDirectory(dir=args.out) as temp:
        for frame in args.frames:
            stem = f'F{frame:03}' + ('-macro' if args.macro else '')
            path = Path(temp) / (stem + '.ppm')
            workers = 'auto' if args.threads is None else str(args.threads)
            cmd = [program, str(frame), str(args.width), str(args.spp), workers, path]
            if args.macro:
                cmd.append('--macro')
            subprocess.run(cmd, check=True)
            encode(path)
            path.with_suffix('.png').replace(args.out / (stem + '.png'))


if __name__ == '__main__':
    main()
