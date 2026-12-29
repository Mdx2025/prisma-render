"""Offline portability probe. Translate, do not claim a working native GPU backend."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess


SHADER = Path(__file__).resolve().parents[2] / "examples/compute/photo.wgsl"


def inspect_spirv(blob):
    if len(blob) % 4:
        raise ValueError("unaligned SPIR-V")
    words = struct.unpack("<%dI" % (len(blob) // 4), blob)
    if len(words) < 5 or words[0] != 0x07230203:
        raise ValueError("invalid SPIR-V header")
    at, entries = 5, []
    functions, opened = set(), None
    while at < len(words):
        length, opcode = words[at] >> 16, words[at] & 0xffff
        if length == 0 or at + length > len(words):
            raise ValueError("invalid instruction length")
        if opcode == 15:  # OpEntryPoint
            if length < 4:
                raise ValueError("missing entry point")
            entries.append((words[at + 1], words[at + 2]))
        if opcode == 54:  # OpFunction
            if length != 5 or opened is not None:
                raise ValueError("invalid function start")
            opened = words[at + 2]
        elif opcode == 56:  # OpFunctionEnd
            if length != 1 or opened is None:
                raise ValueError("unmatched function end")
            functions.add(opened)
            opened = None
        at += length
    if opened is not None:
        raise ValueError("incomplete function")
    if len(entries) != 1 or entries[0][0] != 5 or entries[0][1] not in functions:  # GLCompute
        raise ValueError("expected a single compute entry")


def translate(tool, out):
    out.mkdir(exist_ok=False, parents=True)
    tool = str(tool.resolve())
    version = subprocess.check_output([tool, "--version"], cwd=out, text=True).strip()
    # Naga WASI 0.1.0 needs explicit floating literals in these builtins.
    # Keep the runtime shader, its fingerprint and measured output untouched.
    source = SHADER.read_bytes()
    wgsl = source.decode("utf-8")
    for old, new in (("max(0,", "max(0.0,"), (",.001,1);", ",.001,1.0);"),
                     ("clamp(d.y,-1,1)", "clamp(d.y,-1.0,1.0)"),
                     (",0,10000);", ",0.0,10000.0);")):
        wgsl = wgsl.replace(old, new)
    (out / "photo.wgsl").write_bytes(wgsl.encode("utf-8"))
    records = {}
    for ext in ("wgsl", "metal", "hlsl", "spv"):
        name = "photo." + ext
        if ext != "wgsl":
            subprocess.run([tool, "--metal-version", "2.4", "photo.wgsl", name],
                           cwd=out, check=True)
        blob = (out / name).read_bytes()
        if ext == "metal" and b"kernel " not in blob:
            raise ValueError("missing Metal kernel")
        if ext == "hlsl" and (b"numthreads" not in blob or b"void main" not in blob):
            raise ValueError("missing HLSL compute entry")
        if ext == "spv":
            inspect_spirv(blob)
        records[ext] = dict(size=len(blob), sha256=sha256(blob).hexdigest())
    return dict(tool="naga-wasi-cli", version=version, executed=False, metal_version="2.4",
                original_sha256=sha256(source).hexdigest(), output=records)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("naga", type=Path, help="path to the optional Naga executable")
    p.add_argument("out", type=Path, help="new folder for intermediate and output files")
    args = p.parse_args()
    print(json.dumps(translate(args.naga, args.out), indent=2))
