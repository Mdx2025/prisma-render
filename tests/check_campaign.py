"""Portable integration checks: recipe, deterministic replay, physics, editor, agent and report."""

import base64
import gzip
from io import BytesIO
import json
from pathlib import Path
import re
import signal
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from campaign import assets, compile_recipe, quality, workshop
from campaign.recipe import FABRICS, LOOKS, SHOTS
from export import png
from model import read
from vision import pixels

CLI = [sys.executable, str(ROOT / "studio/cli.py")]
EXAMPLES = ROOT / "examples/campaign"
PNG = png(20, bytes([21, 8, 5] * 240), 12)
SOLID = """v -1 0 -1
v  1 0 -1
v  1 0  1
v -1 0  1
v -1 3 -1
v  1 3 -1
v  1 3  1
v -1 3  1
f 1 2 3 4
f 5 8 7 6
f 1 5 6 2
f 2 6 7 3
f 3 7 8 4
f 4 8 5 1
"""


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("accepted an invalid campaign request")


def command(scene, out, *flags, success=True):
    run = subprocess.run(
        [
            *CLI,
            "campaign",
            str(scene),
            "--out",
            str(out),
            "--width",
            "88",
            "--height",
            "121",
            "--samples",
            "2",
            "--refine",
            "1",
            *flags,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert (run.returncode == 0) == success, (run.stdout, run.stderr)
    assert json.loads(run.stdout)["ok"] == success
    if success:
        return read(out / "report.json")


def recipes(tmp):
    (tmp / "logo.png").write_bytes(PNG)
    (tmp / "object.obj").write_text(SOLID)
    assert assets.label(tmp / "logo.png", 1, 128)[:2] == (20, 12)
    for preset in FABRICS:
        compile_recipe(dict(product=dict(type="cylinder"), fabric=dict(material=preset)), tmp)
    for preset in LOOKS:
        compile_recipe(dict(product=dict(type="sphere"), lighting=dict(preset=preset)), tmp)
    bad = [
        dict(type="mesh", mesh="logo.png"),
        dict(type="bottle", mass=0),
        dict(type="box", label="object.obj"),
        dict(type="jar", profile=[[0, 5], [0, 6]]),
        dict(type="box", label=dict(file="logo.png", foil="pink")),
        dict(type="jar", omega=[0, 5, 0]),
    ]
    for item in bad:
        reject(compile_recipe, dict(product=item), tmp)
    reject(
        compile_recipe, dict(product=dict(type="jar"), liquid=dict(motion="physical", radius=0.02)), tmp
    )
    reject(
        compile_recipe,
        dict(product=dict(type="jar"), cinematic=dict(shots=[dict(type="orbital", frames=50)])),
        tmp,
    )
    reject(compile_recipe, dict(product=dict(type="cylinder"), fabric=dict(interaction="typo")), tmp)
    reject(compile_recipe, dict(product=dict(type="sphere"), lighting=dict(preset="x")), tmp)
    (tmp / "hole.obj").write_text(SOLID.split("f 4 8")[0])
    reject(assets.mesh, tmp / "hole.obj", 100)
    if assets.find_library("rsvg-2") and assets.find_library("cairo"):
        _, _, rgba = assets.label(EXAMPLES / "amber.svg", 2, 256)
        assert 0 < sum(rgba[3::4]) < len(rgba) * 255 // 4
        reject(assets.svg, b"<!DOCTYPE svg>", 10, 10)
    else:
        print("SKIP: optional SVG raster test (librsvg and Cairo not installed)")
    print("PASS: editable inputs, optional SVG, PNG, profiles and solid validation")


def edit(tmp):
    # All camera paths; tilted generic solid, not a lathe. One shot per frame.
    data = dict(
        product=dict(
            type="mesh",
            mesh="object.obj",
            height=90,
            material="metal",
            label=dict(file="logo.png", foil="gold", emboss=0.45, varnish=0.3, planar=True),
        ),
        fabric=dict(material="cotton", interaction="free", wind="still", quality=1, passes=2),
        cinematic=dict(shots=list(SHOTS)),
        animation=dict(fps=len(SHOTS), duration=1, shutter=0.75),
    )
    scene = tmp / "table.json"
    scene.write_text(json.dumps(data))
    first = command(scene, tmp / "one", "--workers", "1")
    assert len(first["images"]) == len(SHOTS) and first["metrics"]["inspected_pairs"] == 0
    assert len({v["sha256"] for v in first["images"].values()}) >= 9
    command(scene, tmp / "one", "--frames", "0", success=False)
    command(scene, tmp / "bad", "--frames", str(len(SHOTS)), success=False)
    comparison = command(
        scene,
        tmp / "two",
        "--workers",
        "2",
        "--frames",
        "0,2,6,11",
        "--compare",
        str(tmp / "one/report.json"),
    )
    assert first["states"] == comparison["states"]
    assert comparison["comparison"]["max_drop_delta"] == 0
    assert all(v["same_pixels"] for v in comparison["comparison"]["images"])
    assert len(comparison["comparison"]["images"]) == 4
    assert pixels(tmp / "two/frame-0006.png")[:2] == (88, 121)
    data["product"] = {"type": "box", "material": "matte"}
    data["animation"].update(duration=0.25, fps=12)
    data["cinematic"]["shots"] = ["fixed"]
    scene.write_text(json.dumps(data))
    command(scene, tmp / "three", "--compare", str(tmp / "one/report.json"), success=False)
    assert not (tmp / "three").exists()
    result = command(scene, tmp / "three")
    assert result["metrics"]["inspected_pairs"] == 2
    print("PASS: closed OBJ, box, independent shots, rectangular gate, sparse replay and atomic output")


def transfer(tmp):
    from check_scenes import bottle_front

    # Exercise the real Studio fit; do not carry the source pixels into the film.
    photo = tmp / "front.png"
    photo.write_bytes(bottle_front())
    fitted = tmp / "bottle.json"
    subprocess.run(
        [
            *CLI,
            "fit",
            photo,
            "--mode",
            "bottle",
            "--guides",
            "32",
            "68",
            "--height",
            "150",
            "--out",
            fitted,
        ],
        check=True,
        capture_output=True,
    )
    before = fitted.read_bytes()
    first = command(fitted, tmp / "from-kit", "--from-bottle", "--frames", "0,100")
    edited = tmp / "from-kit/campaign.json"
    data = read(edited)
    assert fitted.read_bytes() == before and data["product"]["height"] == 150
    assert data["product"]["profile"][0][0] == 0 and data["product"]["profile"][-1][0] == 150
    assert "label" not in data["product"]
    fill = read(fitted)["parts"]["bottle_fill"]["profile"]
    assert abs(max(h for r, h in fill) - data["liquid"]["fill"] * data["liquid"]["height"]) < 1e-5
    data["fabric"]["quality"] = 1
    data["fabric"]["angle"] = -83
    edited.write_text(json.dumps(data))
    revised = command(edited, tmp / "edit-kit", "--simulate")
    assert first["input_sha256"] != revised["input_sha256"]
    bad = read(fitted)
    bad["parts"]["bottle_cap"]["pos"][1] += 1
    moved = tmp / "unseated.json"
    moved.write_text(json.dumps(bad))
    command(moved, tmp / "bad-cap", "--from-bottle", "--simulate", success=False)
    assert not (tmp / "bad-cap").exists()
    print("PASS: Studio fit to editable campaign, fill, cap seat, orientation and re-solve")


def amber(tmp):
    # The vector logo does not affect the solver. Keep this test usable without librsvg.
    scene = read(EXAMPLES / "amber.json")
    scene["product"]["label"]["file"] = "logo.png"
    file = tmp / "perfume.json"
    file.write_text(json.dumps(scene))
    take = command(file, tmp / "review", "--frames", "59,189,264,291,346,443", "--inspect")
    standard, light, heavy = take["variants"]
    assert light["descent"] < standard["descent"] < heavy["descent"]
    assert light["bottom"] < standard["bottom"] < heavy["bottom"]
    assert abs(standard["contact"] - 291) <= 2 and abs(standard["bottom"] - 346) <= 3, standard
    assert abs(standard["descent"] - 59.30) < 0.75 and abs(standard["recovery"] - 3.70) < 0.5
    assert all(not v["warnings"] for v in take["variants"]) and len(take["states"]) == 444
    assert take["states"][346]["support"] > 10 and take["states"][346]["strain"] > 0.008
    assert take["states"][264]["camera"] == take["states"][443]["camera"]
    assert take["states"][0]["camera"] != take["states"][117]["camera"]
    html = (tmp / "review/inspector.html").read_text()
    assert "__BINARY__" not in html and "export function attachCamera" in html
    assert "<script src=" not in html and html.count('type="application/octet-stream"') == 3
    model = json.JSONDecoder().raw_decode(html.split("const model = ", 1)[1])[0]
    assert model["tracks"][0]["bottom"] == standard["bottom"]
    for i, track in enumerate(model["tracks"]):
        data = gzip.decompress(base64.b64decode(re.search(f'id="mesh{i}">([^<]+)', html).group(1)))
        cols, rows, vertices, faces = track["shape"]
        size = cols * rows
        offset = (vertices + faces) * 12
        assert size == 8673 and offset + 8 * size * len(track["frames"]) == len(data)
        # Independently decode the signed deltas, including negative contact masks.
        words = [0] * size
        for state in track["frames"]:
            assert offset == state["grid"]
            values = struct.iter_unpack("<hhhH", memoryview(data)[offset : offset + 8 * size])
            words = [(prev + v[3]) % 65536 for prev, v in zip(words, values)]
            assert sum(v >= 32768 for v in words) == state["contacts"]
            offset += size * 8
    print(
        "PASS: Amber 444 states, 8673 nodes, stable gate, three independently decoded tracks",
        [round(t["descent"], 2) for t in (light, standard, heavy)],
    )


def free_landings(tmp):
    # A light jar can graze the hem and then miss support for several frames.
    # Verify the authored sling, not just the solver under its nominal load.
    for name in ("orbit", "wave"):
        scene = read(EXAMPLES / (name + ".json"))
        scene["product"].pop("label", None)
        file = tmp / (name + ".json")
        file.write_text(json.dumps(scene))
        take = command(file, tmp / (name + "-tracks"), "--simulate", "--inspect")
        base, light, heavy = take["variants"]
        assert take["interaction"] == "free"
        assert all(not v["warnings"] for v in take["variants"]), take["variants"]
        assert light["descent"] < base["descent"] < heavy["descent"]
        assert all((s["particles"] > 0) == (name == "wave") for s in take["states"])
    print("PASS: Orbit and Wave keep support after landing at all three masses")


def swatches(tmp):
    target = tmp / "swatches"
    script = ROOT / "benchmarks/campaign/swatches.py"
    args = [sys.executable, str(script), str(target), "--recipes-only"]
    subprocess.run(args, cwd=tmp, check=True)
    assert (target / "orbit.svg").read_bytes() == (EXAMPLES / "orbit.svg").read_bytes()
    assert {p.stem for p in target.glob("*.json")} == set(FABRICS) | set(LOOKS)
    reference = read(EXAMPLES / "orbit.json")
    reference["product"]["label"]["resolution"] = 1024
    for name in (*FABRICS, *LOOKS):
        scene = read(target / (name + ".json"))
        group, key = ("fabric", "material") if name in FABRICS else ("lighting", "preset")
        assert scene[group][key] == name
        scene[group][key] = reference[group][key]
        assert scene == reference
    assert subprocess.run(args, cwd=tmp, capture_output=True).returncode != 0
    print("PASS: independent fabric and light variations, portable artwork and fresh output")


def diagnostics():
    images = {}
    states = []
    for i in range(12):
        images[i] = quality.image_metrics(bytes([250 if i == 5 else 0]) * 16 * 16 * 3, 16, 16)
        states.append(
            dict(
                pose=[0, 80 if i == 7 else i, 0],
                bounds=[-0.05, 0, 1, 1],
                support=i != 4,
                near_depth=(-5 if i == 2 else 50),
                penetration=0.2 if i == 3 else 0,
                peak_strain=0.5 if i == 1 else 0,
                drop=i,
            )
        )
    report = quality.analyse(states, images, [("low_angle", 0, 12)], 0, 60)
    assert {x["code"] for x in report["warnings"]} >= {
        "contact_lost",
        "penetration",
        "overstretch",
        "motion_spike",
        "clipped",
        "image_jump",
        "flicker",
        "camera_crossing",
    }
    assert report["inspected_pairs"] == 11
    print("PASS: contact, intrusion, framing, strain, motion spikes, image jumps and flicker alarms")


def interfaces(tmp):
    from check_editor import Client, start, stop

    options = workshop.catalog()
    for key, entry in options["subjects"].items():
        defaults = entry["defaults"].copy()
        if not entry["label"]:
            for name in ("foil", "print", "emboss", "varnish"):
                defaults.pop(name)
        if defaults["surface"] != "fluted_glass":
            defaults.pop("grooves")
        with TemporaryDirectory() as directory:
            prepared = workshop.prepare(defaults, Path(directory))
            assert prepared["fabric"]["quality"] == workshop.example(key)["fabric"]["quality"]
            # Form defaults must preserve each template's compiled parameters.
            workshop_data = workshop.example(key)
            for scene in (prepared, workshop_data):
                scene["product"].pop("label", None)
            assert compile_recipe(prepared, tmp).spec == compile_recipe(workshop_data, tmp).spec
    reject(workshop.prepare, dict(product="wave", emboss=0.5), tmp)
    reject(workshop.prepare, dict(product="amber", grooves=1.5), tmp)
    reject(workshop.prepare, dict(product="wave", friction=-1), tmp)
    reject(workshop.prepare, dict(product="wave", shutter=True), tmp)
    proc, url = start()
    try:
        client = Client(url)
        pid = client.get("/api/health")[1]["worker_pid"]
        assert client.get("/editor/campaign.html")[0] == 200
        assert client.get("/api/campaign")[1]["ready"]
        assert client.post("/api/campaign/download", {"product": "../../other"})[0] == 400
        assert client.post("/api/campaign/preview", {"product": "wave", "mesh": "x.obj"})[0] == 400
        assert client.post("/api/campaign/preview", {"product": "wave", "png": "?"})[0] == 400
        args = dict(
            product="wave",
            frame=24,
            mass=0.4,
            png=base64.b64encode(PNG).decode(),
            print="direct",
            emboss=-0.4,
            foil="gold",
            varnish=0.6,
            friction=0.12,
        )
        code, blob = client.post("/api/campaign/download", args)
        assert code == 200
        with ZipFile(BytesIO(blob)) as z:
            assert z.read("artwork.png") == PNG
            kit = json.loads(z.read("scene.json"))
            assert kit["product"]["mass"] == 0.4 and kit["fabric"]["friction"] == 0.12
            assert kit["product"]["label"] == dict(
                file="artwork.png", direct=True, emboss=-0.4, foil="gold", varnish=0.6
            )
        assert pid == client.get("/api/health")[1]["worker_pid"]
    finally:
        stop(proc, signal.SIGTERM)
    # Opt in explicitly. The existing MCP tool lists are tested without this flag.
    requests = [
        ("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}}),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        ("tools/call", dict(name="prisma_campaign", arguments=args)),
        ("tools/call", dict(name="prisma_campaign", arguments=dict(product="amber", file="bad"))),
    ]
    lines = []
    for i, (method, params) in enumerate(requests):
        q = dict(jsonrpc="2.0", method=method, params=params)
        if i != 1:
            q["id"] = i
        lines.append(json.dumps(q))
    out = subprocess.run(
        [*CLI, "mcp", "--campaign"],
        input="\n".join(lines) + "\n",
        check=True,
        capture_output=True,
        text=True,
        timeout=150,
    )
    responses = {r["id"]: r["result"] for r in map(json.loads, out.stdout.splitlines())}
    assert any(t["name"] == "prisma_campaign" for t in responses[2]["tools"])
    info, image = responses[3]["content"]
    decoded = json.loads(info["text"])
    assert decoded["state"]["particles"] > 50 and decoded["scene"]["product"]["mass"] == 0.4
    assert pixels(base64.b64decode(image["data"]))[:2] == (decoded["width"], decoded["height"])
    assert responses[4]["isError"]
    print(
        "PASS: Studio bundle, unchanged editor worker, agent preview, physical particles and path isolation"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as work:
        folder = Path(work)
        recipes(folder)
        swatches(folder)
        diagnostics()
        edit(folder)
        interfaces(folder)
        transfer(folder)
        amber(folder)
        free_landings(folder)
