"""Verify measured RGB buffers and write a lossless sampling comparison."""
import argparse
import json
from pathlib import Path
import struct
import zlib

from measure import crop, digest, metrics, pixels


def chunk(name, data):
    return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name+data))


def proof(folder, output):
    report = json.loads((folder/'stills.json').read_text())
    width = report['width']
    scan = bytearray()
    for name, scene in report['scenes'].items():
        def load(take):
            return pixels(folder/name/take/'frame-000.ppm', width)
        ref = load('reference')
        if digest(ref) != scene['reference_rgb_sha256']:
            raise ValueError('reference has changed')
        fixed, fast = load('0-uniform'), load('0-adaptive')
        for key, data in [('uniform', fixed), ('adaptive', fast)]:
            entry = scene['quality'][key]
            if (digest(data) != entry['rgb_sha256'] or metrics(data,ref) != entry['full']
                    or metrics(crop(data,width),crop(ref,width)) != entry['center']):
                raise ValueError(f'{name} {key}: results disagree with RGB values')
        if metrics(fixed, fast) != scene['adaptive_vs_uniform']:
            raise ValueError(f'{name}: invalid difference')
        delta = bytes(min(255, abs(a-b)*16) for a,b in zip(fixed,fast))
        for i in range(0,len(ref),width*3):
            scan.append(0)
            for data in (ref, fixed, fast, delta):
                scan.extend(data[i:i+width*3])
    dimensions = struct.pack('>2I5B', width*4, width*len(report['scenes']), 8, 2, 0, 0, 0)
    with output.open('xb') as dest:
        dest.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR',dimensions) + chunk(b'sRGB',b'\0')
                   + chunk(b'IDAT', zlib.compress(scan)) + chunk(b'IEND', b''))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    proof(args.folder, args.output)
