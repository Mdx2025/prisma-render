"""Read the two uncompressed float RGB controls and apply a shared display curve."""

import json
import math
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "studio"))
from export import png


def read_exr(path):
    data = path.read_bytes()
    magic, version = struct.unpack_from("<II", data)
    assert magic == 20000630 and version in (
        2,
        2 | 0x400,
    )  # Blender sets the long-name flag.
    offset = 8
    attrs = {}
    while data[offset]:
        key, kind = data[offset:].split(b"\0", 2)[:2]
        offset += len(key) + len(kind) + 2
        (n,) = struct.unpack_from("<I", data, offset)
        offset += 4
        attrs[key] = data[offset : offset + n]
        offset += n
    assert attrs[b"compression"] == b"\0"
    x0, y0, x1, y1 = struct.unpack("<4i", attrs[b"dataWindow"])
    size = x1 + 1
    assert x0 == y0 == 0 and x1 == y1 and size in (384, 1024)
    channels = attrs[b"channels"]
    assert [channels[i : i + 2] for i in (0, 18, 36)] == [b"B\0", b"G\0", b"R\0"]
    table = struct.unpack_from(f"<{size}Q", data, offset + 1)
    for y, start in enumerate(table):
        assert struct.unpack_from("<ii", data, start) == (y, size * 12)
        b, g, r = [
            struct.unpack_from(f"<{size}f", data, start + 8 + c * 4 * size)
            for c in range(3)
        ]
        for pixel in zip(r, g, b):
            assert all(map(math.isfinite, pixel))
            yield pixel


def film(x):
    x = max(0, x)
    a = min(1, (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14))
    return int(
        0.5 + 255 * (12.92 * a if a < 0.0031308 else 1.055 * a ** (1 / 2.4) - 0.055)
    )


def display(path):
    image = read_exr(path)
    rgb = bytes(film(v) for p in image for v in p)
    target = path.with_suffix(".display.png")
    with target.open("xb") as out:
        out.write(png(math.isqrt(len(rgb) // 3), rgb))
    return rgb


def bounds(size):
    return [round(size * f) for f in (0.2, 0.1, 0.8, 0.9)]


def metrics(ref, image):
    # One framing mask, chosen before examining the reference: the
    # device spans most of the central 60% of this square image.
    size = math.isqrt(len(ref) // 3)
    assert size in (384, 1024) and len(image) == len(ref) == size * size * 3
    error = bytes(abs(a - b) for a, b in zip(ref, image))
    x0, y0, x1, y1 = bounds(size)
    crop = sum(
        sum(error[(y * size + x0) * 3 : (y * size + x1) * 3]) for y in range(y0, y1)
    )
    return dict(
        display_rgb_mae_255=sum(error) / len(error),
        crop_mae_255=crop / ((x1 - x0) * (y1 - y0) * 3),
        rmse_255=math.sqrt(sum(x * x for x in error) / len(error)),
    )


if __name__ == "__main__":
    ref = display(Path(sys.argv[1]))
    for name in sys.argv[2:]:
        print(json.dumps(dict(image=name, **metrics(ref, display(Path(name))))))
