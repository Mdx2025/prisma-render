"""Round-trip distinct UV sets and per-slot KHR_texture_transform overrides."""

import json
from pathlib import Path
import struct
import subprocess
import tempfile

from check_assets_gltf import (
    FIXTURES,
    find_khronos_validator_runner,
    gltf_export_ir,
    gltf_import,
    validate_glb_structural,
)


def check_uvs(tmp: Path) -> None:
    # Add a distinct second set to the indexed box. Coincident positions on
    # different faces have different UVs, so a position-based remap would fail.
    box = FIXTURES / "BoxTextured.glb"
    original = gltf_import.load_gltf(box).geometries[0]
    raw = box.read_bytes()
    doc = validate_glb_structural(raw, box.name)
    offset = 28 + struct.unpack_from("<I", raw, 12)[0]
    data = raw[offset:]
    uv1 = [(i / 32, 1 - i / 32) for i in range(len(original.positions))]
    extra = b"".join(struct.pack("<ff", *uv) for uv in uv1)
    (tmp / "mesh.bin").write_bytes(data + extra)
    doc["buffers"] = [dict(uri="mesh.bin", byteLength=len(data) + len(extra))]
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    attrs["TEXCOORD_1"] = len(doc["accessors"])
    doc["accessors"].append(
        dict(bufferView=len(doc["bufferViews"]), componentType=5126, count=len(uv1), type="VEC2")
    )
    doc["bufferViews"].append(dict(buffer=0, byteOffset=len(data), byteLength=len(extra), target=34962))

    ext = "KHR_texture_transform"
    doc["extensionsUsed"] = [ext]
    doc["extensionsRequired"] = [ext]
    mat = doc["materials"][0]
    mat["emissiveFactor"] = [1, 1, 1]
    base = mat["pbrMetallicRoughness"]["baseColorTexture"]
    mat["occlusionTexture"] = {"index": base["index"], "texCoord": 1, "strength": 0.25}
    emission = mat["emissiveTexture"] = {"index": base["index"]}
    source = tmp / "source.gltf"
    exported = tmp / "output.glb"
    runner = find_khronos_validator_runner()
    # Same image and transform. Each pair differs in only one UV selection.
    for flat, fallback, override in [(False, 0, 0), (True, 1, 1)]:
        base.update(texCoord=1, extensions={ext: {"rotation": 0.25, "texCoord": 0}})
        emission.update(texCoord=fallback, extensions={ext: {"rotation": 0.25, "texCoord": override}})
        source.write_text(json.dumps(doc))
        scene = gltf_import.load_gltf(source, flat_normals=flat)
        result = gltf_export_ir.export_scene_glb(scene)
        exported.write_bytes(result)
        out = validate_glb_structural(result, exported.name)
        assert out["extensionsRequired"] == [ext]
        m = out["materials"][0]
        assert m["occlusionTexture"]["texCoord"] == 1
        assert m["occlusionTexture"]["strength"] == 0.25
        for slot, expected in [
            (m["pbrMetallicRoughness"]["baseColorTexture"], base),
            (m["emissiveTexture"], emission),
        ]:
            assert slot.get("texCoord", 0) == expected["texCoord"]
            assert slot["extensions"][ext]["texCoord"] == expected["extensions"][ext]["texCoord"]
            assert slot["extensions"][ext]["rotation"] == 0.25
        mesh = gltf_import.load_gltf(exported).geometries[0]
        order = original.indices if flat else range(len(original.positions))
        assert mesh.uvs == [original.uvs[i] for i in order]
        assert mesh.extra_uvs == [[uv1[i] for i in order]]
        if runner:
            subprocess.run([*runner, str(exported)], check=True)

    doc["extensionsUsed"].append("TEST_unknown")
    source.write_text(json.dumps(doc))
    assert any("TEST_unknown" in w for w in gltf_import.load_gltf(source).warnings)
    doc["extensionsRequired"] = [ext, "TEST_unknown"]
    source.write_text(json.dumps(doc))
    scene = gltf_import.load_gltf(source)
    assert "unsupported required extension: TEST_unknown" in scene.warnings
    out = validate_glb_structural(gltf_export_ir.export_scene_glb(scene), "warned.glb")
    assert "TEST_unknown" not in out["extensionsUsed"] + out["extensionsRequired"]

    # Quantized accessors are decoded, so the output needs no extension.
    doc["extensionsUsed"].append("KHR_mesh_quantization")
    doc["extensionsRequired"] = [ext, "KHR_mesh_quantization"]
    source.write_text(json.dumps(doc))
    scene = gltf_import.load_gltf(source)
    assert not any("quantization" in w for w in scene.warnings)
    out = validate_glb_structural(gltf_export_ir.export_scene_glb(scene), "quantized.glb")
    assert out["extensionsRequired"] == [ext]

    doc["extensionsUsed"].append("KHR_draco_mesh_compression")
    for required in [[ext, "KHR_draco_mesh_compression"], [ext, ext], ["TEST_missing"], [False]]:
        doc["extensionsRequired"] = required
        source.write_text(json.dumps(doc))
        try:
            gltf_import.load_gltf(source)
        except gltf_import.GltfError:
            continue
        raise AssertionError(f"accepted invalid extensionsRequired {required!r}")
    doc["extensionsRequired"] = [ext]

    for invalid in (None, -1, True, 1.5, 16):
        base["extensions"][ext]["texCoord"] = invalid
        source.write_text(json.dumps(doc))
        try:
            gltf_import.load_gltf(source)
        except gltf_import.GltfError as exc:
            assert "texcoord" in str(exc).lower()
        else:
            raise AssertionError(f"accepted invalid texCoord {invalid!r}")

    # A texture that names a set the mesh lacks still converts, with a warning.
    base["extensions"][ext]["texCoord"] = 2
    source.write_text(json.dumps(doc))
    for flat in (False, True):
        scene = gltf_import.load_gltf(source, flat_normals=flat)
        assert any("has no TEXCOORD_2" in w for w in scene.warnings)
        assert set(scene.geometries[0].extra_uvs[1]) == {(0.0, 0.0)}
        result = gltf_export_ir.export_scene_glb(scene)
        exported.write_bytes(result)
        validate_glb_structural(result, exported.name)
        if runner:
            subprocess.run([*runner, str(exported)], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check_uvs(Path(tmp))
    print("PASS secondary UVs, texture coordinate overrides and flat-normal seams")
