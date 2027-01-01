"""Input artwork and optional OBJ collider. No outgoing requests or external renderer."""

import ctypes as c
from ctypes.util import find_library
from pathlib import Path
from collections import Counter
import sys

from model import require


def svg(data, width, height):
    """Render straight from memory, with no base URL for external resources."""
    require(
        len(data) <= 16 << 20 and b"<!DOCTYPE" not in data.upper(),
        "expected a self-contained SVG under 16 MiB without a DTD",
    )
    lib = find_library("rsvg-2")
    cairo = find_library("cairo")
    if not lib or not cairo:
        raise ValueError("SVG labels need librsvg 2.46+ and Cairo; PNG needs neither")
    r, g = c.CDLL(lib), c.CDLL(cairo)
    ptr, num = c.c_void_p, c.c_int

    def bind(module, name, result, *args):
        func = getattr(module, name, None)
        require(func is not None, "install librsvg 2.46+ and Cairo for SVG labels")
        func.argtypes, func.restype = args, result
        return func

    open_svg = bind(r, "rsvg_handle_new_from_data", ptr, c.c_char_p, c.c_size_t, ptr)
    release = bind(r, "g_object_unref", None, ptr)
    render = bind(r, "rsvg_handle_render_document", num, ptr, ptr, ptr, ptr)
    surface = bind(g, "cairo_image_surface_create_for_data", ptr, ptr, num, num, num, num)
    create = bind(g, "cairo_create", ptr, ptr)
    flush = bind(g, "cairo_surface_flush", None, ptr)
    destroy = bind(g, "cairo_destroy", None, ptr)
    close = bind(g, "cairo_surface_destroy", None, ptr)
    rgba = bytearray(width * height * 4)
    doc = open_svg(data, len(data), None)
    require(doc, "cannot read SVG")
    image = surface((c.c_ubyte * len(rgba)).from_buffer(rgba), 0, width, height, width * 4)
    ctx = create(image)
    try:
        viewport = (c.c_double * 4)(0, 0, width, height)
        require(render(doc, ctx, viewport, None), "cannot draw SVG")
        flush(image)
    finally:
        destroy(ctx)
        close(image)
        release(doc)
    # Cairo ARGB32 is premultiplied, in native byte order.
    if sys.byteorder == "little":
        rgba[0::4], rgba[2::4] = rgba[2::4], rgba[0::4]
    else:
        rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = (rgba[1::4], rgba[2::4], rgba[3::4], rgba[0::4])
    for i, a in enumerate(rgba[3::4]):
        if 0 < a < 255:
            for j in range(4 * i, 4 * i + 3):
                rgba[j] = min(255, (rgba[j] * 255 + a // 2) // a)
    return width, height, rgba


def label(path, aspect, resolution):
    if not path:
        return 0, 0, b""
    path = Path(path)
    if path.suffix.lower() == ".svg":
        width = max(1, round(resolution * min(1, aspect)))
        height = max(1, round(resolution * min(1, 1 / aspect)))
        with path.open("rb") as stream:
            return svg(stream.read((16 << 20) + 1), width, height)
    from vision import pixels

    require(path.suffix.lower() == ".png", "expected .svg or .png artwork")
    w, h, channels, raw, _ = pixels(path)
    require(max(w, h) <= 4096, "maximum label dimension is 4096")
    if channels == 4:
        return w, h, raw
    rgba = bytearray(b"\xff" * (4 * w * h))
    for i in range(3):
        rgba[i::4] = raw[i::3]
    return w, h, rgba


def mesh(path, height):
    from obj_import import load_obj

    require(path.suffix.lower() == ".obj", "expected a closed .obj")
    vertices, faces = [], []
    for geo in load_obj(path).geometries:
        offset = len(vertices)
        vertices.extend(geo.positions)
        idx = geo.indices
        faces.extend(
            (offset + idx[i], offset + idx[i + 1], offset + idx[i + 2]) for i in range(0, len(idx), 3)
        )
    require(faces, "empty OBJ")
    # OBJ indices can be split along normal, UV or material seams. Compare
    # geometric edges rather than rejecting watertight models with seams.
    edges = Counter()
    for a, b, c0 in faces:
        for i, j in ((a, b), (b, c0), (c0, a)):
            v, w = tuple(vertices[i]), tuple(vertices[j])
            require(v != w, "degenerate OBJ face")
            edges[tuple(sorted((v, w)))] += 1
    require(all(n == 2 for n in edges.values()), "expected a closed manifold OBJ")
    xs, ys, zs = zip(*vertices)
    center = ((min(xs) + max(xs)) / 2, min(ys), (min(zs) + max(zs)) / 2)
    require(max(ys) > min(ys), "flat OBJ; expected +Y up")
    scale = height / (max(ys) - min(ys))
    vertices = [tuple((v - c0) * scale for v, c0 in zip(p, center)) for p in vertices]
    return vertices, faces
