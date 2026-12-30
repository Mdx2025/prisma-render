"""Exercise the MCP transport, not just the in-memory document table."""

from base64 import b64decode, b64encode
import math
import struct
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from check_scenes import bottle_front
from check_studio import decode


def compact(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def client(p):
    def exchange(method, params, notification=False):
        request = dict(jsonrpc="2.0", method=method, params=params)
        if not notification:
            request["id"] = 1
        data = compact(request)
        print(data, file=p.stdin, flush=True)
        if not notification:
            reply = p.stdout.readline()
            result = json.loads(reply)["result"]
            return result, len(data.encode()) + len(reply.encode())

    exchange("initialize", dict(protocolVersion="2025-06-18", capabilities={}, clientInfo={}))
    exchange("notifications/initialized", {}, True)
    tools = exchange("tools/list", {})[0]["tools"]
    assert any(t["name"] == "prisma_session" for t in tools)

    def tool(op, ref=None, bad=False, **kwargs):
        args = dict(op=op, **(ref or {}), **kwargs)
        result, size = exchange("tools/call", dict(name="prisma_session", arguments=args))
        assert bool(result.get("isError")) == bad, result
        content = result["content"]
        assert all(v["type"] == "text" for v in content) or op in ("preview", "render")
        if op in ("edit", "reframe", "undo", "redo", "parts") and not bad:
            assert size <= 2048
        if op in ("preview", "render") and not bad:
            assert content[-1]["type"] == "image" and content[-1]["data"].startswith("iVBOR")
            if "height" in args:
                w, h = args.get("width", 256), args["height"]
                img = b64decode(content[-1]["data"], validate=True)
                assert struct.unpack("!II", img[16:24]) == (w, h)
                review = json.loads(content[1]["text"])
                for r in (review, review["render"]):
                    assert (r["width"], r["height"]) == (w, h)
                assert review["visible_pixels"] == sum(review["first_hits"].values()) <= w*h
        return json.loads(content[0]["text"])

    raw = bottle_front()
    params = dict(name="prisma_fit", arguments=dict(mode="bottle", png=b64encode(raw).decode()))
    # A malformed depth must fail before it participates in a camera distance.
    # The same MCP worker must accept the next request.
    for options in (dict(mode="carton", depth_ratio="deep"),
                    dict(mode="carton", depth_ratio=True),
                    dict(mode="bottle", studio_contour="yes")):
        value = dict(png=params["arguments"]["png"], **options)
        tool("open", reference=value, bad=True)
    result, _ = exchange("tools/call", params)
    assert not result.get("isError"), result
    created, proof = [json.loads(c["text"]) for c in result["content"]]
    assert proof["selected"]["mode"] == "bottle" and proof["assumed"]["height_mm"] == 150
    for guides in (None, [32], [32, False], [32, 15], [0, 68], [32, 68, 99], [32, 128], [32.0, 68]):
        tool("open", reference=dict(params["arguments"], guides=guides), bad=True)
    tool("open", reference=dict(params["arguments"], mode="lathe", guides=[32, 68]), bad=True)
    assisted = tool("open", reference=dict(params["arguments"], guides=[32, 68]))
    manual = assisted.pop("fit")
    assert manual["selected"]["assisted"] and manual["supplied"] == {"cap_end": 32, "liquid_line": 68}
    assert manual["observed"].keys().isdisjoint(manual["supplied"])
    guided_scene = tool("snapshot", assisted)["scene"]
    top, bottom = (manual["observed"][k] for k in ("top", "bottom"))
    mm = 150 / (bottom + 1 - top)
    assert abs(guided_scene["parts"]["bottle_cap"]["height"] - (32-top)*mm) < 1e-6
    level = max(y for r, y in guided_scene["parts"]["bottle_fill"]["profile"])
    assert abs(level - (bottom+1-68)*mm) < 1e-6
    tool("close", assisted)
    # At 1152 pixels the analysis grid samples every other row.
    scaled = dict(params["arguments"], png=b64encode(bottle_front(9)).decode(), guides=[288, 612])
    large = tool("open", reference=scaled)
    report = large.pop("fit")
    assert report["source_height"] == 1152 and report["observed"]["image_height"] == 576
    assert report["supplied"] == {"cap_end": 288, "liquid_line": 612}
    assert report["sampled"] == {"cap_end": 144, "liquid_line": 306}
    assert abs(report["level_mm"] - level) < .5
    tool("close", large)
    first = tool("open", reference=params["arguments"])
    assert first.pop("fit") == proof
    assert tool("snapshot", first)["scene"] == created
    cap = tool("parts", first, query="CAP")
    assert cap["total"] == 1 and cap["next"] is None and set(cap["parts"]) == {"bottle_cap"}
    detail = tool("brief", first, query="cap")
    assert detail["revision"] == 0 and detail["total"] == 1 and detail["next"] is None
    node = detail["parts"]["bottle_cap"]
    assert node["height"] == created["parts"]["bottle_cap"]["height"]
    assert node["material"] in detail["materials"]
    height = max(point[1] for point in created["parts"]["bottle_fill"]["profile"])
    tool("edit", first, bad=True, adjust={"level_delta_mm": True})
    tool("edit", first, bad=True, adjust={"level_delta_mm": 1000})
    tool("edit", first, bad=True, adjust={"level_mm": 65, "level_delta_mm": 5})
    second = tool("edit", first, adjust={"level_delta_mm": 5})
    tool("brief", first, bad=True)
    raised = tool("snapshot", second)["scene"]
    assert abs(max(p[1] for p in raised["parts"]["bottle_fill"]["profile"]) - height - 5) < 1e-8
    assert tool("snapshot", tool("undo", second))["scene"] == created
    restored = dict(first, revision=2)
    for bad in ({"cap_mm": 0}, {"cap_mm": True}, {"cap_mm": 18, "cap_scale": .8}):
        tool("edit", restored, bad=True, adjust=bad)
    sized = tool("edit", restored, adjust={"cap_mm": 18.5})
    precise = tool("snapshot", sized)["scene"]["parts"]["bottle_cap"]
    assert precise["height"] == 18.5
    saved = created["parts"]["bottle_cap"]
    assert abs(precise["pos"][1] - 9.25 - (saved["pos"][1] - saved["height"] / 2)) < 1e-9
    tool("close", sized)
    return tool, created, guided_scene


def local_files(bottle, guided_scene):
    """Only the local transport can be asked to write a recipe or geometry."""
    with TemporaryDirectory() as temp:
        root = Path(temp)
        src, cli = root / "front.png", ROOT / "prisma"
        src.write_bytes(bottle_front())
        for cmd, flags in (("fit", ["--mode", "bottle"]), ("product", ["--bottle", "--width", "48", "--spp", "2"])):
            path = root / ("guided.json" if cmd == "fit" else "kit")
            request = [cli, cmd, src, *flags, "--guides", "32", "68", "--out", path]
            result = json.loads(subprocess.check_output(request, cwd=root))
            if cmd == "product":
                assert result["fit"]["assisted"] and (path / "model.glb").read_bytes()[:4] == b"glTF"
                result = json.loads((path / "report.json").read_bytes())["fit"]
                path = path / "scene.json"
            assert result["supplied"] == {"cap_end": 32, "liquid_line": 68}
            actual = json.loads(path.read_bytes())
            if cmd == "product":
                # The kit composes a separate perspective hero; it must keep the parts.
                assert actual["camera"]["fov"] == 29
                actual["camera"] = guided_scene["camera"]
                # Grounding makes the implicit origin explicit for the root.
                assert actual["parts"]["bottle"].pop("pos") == [0, 0, 0]
            assert actual == guided_scene, (cmd, [k for k in actual if actual[k] != guided_scene[k]])
        original = root / "original.json"
        original.write_text(compact(bottle))
        with subprocess.Popen([sys.executable, ROOT / "studio/cli.py", "live", original, "--sessions"],
                              cwd=root, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
            def reply():
                status = json.loads(p.stdout.readline())
                assert status.pop("ok"), status
                return status

            first = reply()
            def command(operation, document, **options):
                print(compact(dict(op=operation, **document, **options)), file=p.stdin, flush=True)
                return reply()

            changed = command("edit", first, adjust={"cap_scale": .8})
            # Interleave the documents: saving the worker's last scene is incorrect.
            other = command("open", {}, subject="perfume")
            for op, filename in [("save", "out.json"), ("export", "out.glb"), ("preview", "out.png")]:
                output = command(op, changed, out=filename, **({"width": 48, "height": 35} if op == "preview" else {}))
                blob = (root / filename).read_bytes()
                assert len(blob) == output["bytes"] and output["revision"] == 1
                if op == "save":
                    assert json.loads(blob) == command("snapshot", changed)["scene"] != bottle
                elif op == "export":
                    assert blob[:4] == b"glTF" and int.from_bytes(blob[8:12], "little") == len(blob)
                else:
                    assert blob[1:4] == b"PNG" and struct.unpack("!II", blob[16:24]) == (48, 35)
            assert command("snapshot", command("undo", changed))["scene"] == bottle
            assert command("close", other)["closed"]
        assert p.returncode == 0


def curved_clearance(start, expected):
    """Check actual exported rings, independently of the bottle recipe's control points."""
    for sides in (128, 9):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            original, out, glb = path/"original.json", path/"out.json", path/"out.glb"
            data = json.loads(compact(start))
            data["parts"]["flacon_shell"]["sides"] = sides
            original.write_text(compact(data))
            commands = [{"adjust": {"bottle": "flacon", "level_mm": 129}},
                        {"save": str(out)}, {"export": str(glb)}]
            p = subprocess.run([ROOT/"prisma", "live", original], text=True, capture_output=True, check=True,
                               input="".join(compact(cmd)+"\n" for cmd in commands))
            assert all(json.loads(line)["ok"] for line in p.stdout.splitlines())
            if sides == 128:
                assert json.loads(out.read_text())["parts"]["flacon_fill"] == expected
            doc, read = decode(glb)

            def rings(name, count):
                node = next(n for n in doc["nodes"] if n["name"] == name)
                mesh = doc["meshes"][node["mesh"]]["primitives"][0]
                points = read(mesh["attributes"]["POSITION"])
                # Each lathe band has its own lower and upper ring, then
                # one cap at either end. Extract meridian points in order.
                assert len(points) % (2*count) == 0
                bands = points[:-2*count]
                return [(1000*y, 1000*math.hypot(x, z)) for x, y, z in
                        [*bands[::2*count], bands[-count]]]

            wall = rings("flacon_shell", sides)
            peak = max(y for y, _ in wall)
            rim = max(i for i, (y, _) in enumerate(wall) if y == peak)
            inner = wall[rim:][::-1]
            fill = rings("flacon_fill", 48)
            assert abs(fill[-1][0]-129) < 1e-4 and inner[0][0] < fill[0][0] < fill[-1][0] < inner[-1][0]

            def radius(rows, y):
                return next(a + (b-a)*(y-lo)/(hi-lo) for (lo, a), (hi, b) in zip(rows, rows[1:])
                            if lo <= y <= hi)

            # Piecewise linear separation is minimal at a vertex of one
            # of the two curves. Inscribe a circle in each shell ring.
            gap = min(radius(inner, y)*math.cos(math.pi/sides)-radius(fill, y)
                      for y, _ in inner+fill if fill[0][0] <= y <= fill[-1][0])
            assert gap > .09, (sides, gap)
            print("PASS actual GLB wall gap at 129 mm:", sides, "sides, at least", round(gap, 4), "mm")


def main():
    def launch():
        return subprocess.Popen([sys.executable, ROOT / "studio/cli.py", "mcp", "--sessions"],
                                text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    with launch() as p:
        tool, bottle, guided_scene = client(p)
        a = tool("open", subject="perfume")
        b = tool("open", scene=bottle)
        assert a != b
        start = tool("snapshot", a)["scene"]
        found = {}
        offset = 0
        while offset is not None:
            page = tool("parts", a, offset=offset)
            assert page["total"] == len(start["parts"]) and 0 < len(page["parts"]) <= 6
            assert page["revision"] == 0 and not (found.keys() & page["parts"].keys())
            found.update(page["parts"])
            offset = page["next"]
            assert offset is None or offset == len(found)
        assert list(found) == list(start["parts"])
        cursor = 0
        seen = {}
        while cursor is not None:
            brief = tool("brief", a, offset=cursor)
            assert brief["revision"] == 0 and not (seen.keys() & brief["parts"].keys())
            for key, info in brief["parts"].items():
                original = start["parts"][key]
                assert info == {k: v for k, v in original.items() if k not in brief["omitted"].get(key, [])}
                assert "path" not in info and len(info.get("profile", [])) <= 16
            for key, material in brief["materials"].items():
                assert material.items() <= start["materials"][key].items()
            seen.update(brief["parts"])
            cursor = brief["next"]
        assert list(seen) == list(found)
        tool("brief", a, bad=True, query=True)
        tool("brief", a, bad=True, limit=7)
        for key, item in found.items():
            assert set(item) <= {"shape", "parent", "material"}
            assert item.items() <= start["parts"][key].items()
        assert tool("parts", b, query="no-such-key")["total"] == 0
        for invalid in (dict(query=[]), dict(query="z"*65), dict(limit=True), dict(limit=7),
                        dict(offset=-1), dict(offset=1, query="no-such-key"), dict(paths=[])):
            tool("parts", a, bad=True, **invalid)
        short = tool("edit", a, adjust=dict(bottle="flacon", cap_scale=.8))
        assert short["revision"] == 1
        tool("parts", a, bad=True, offset=1)
        assert tool("parts", short, query="flacon_cap", limit=1)["parts"] == {"flacon_cap": found["flacon_cap"]}
        assert "stale" in tool("undo", a, bad=True)["error"]
        tool("edit", short, set={"parts.flacon_cap.height": -20}, bad=True)
        tool("edit", short, set={"parts.flacon_cap.shape": "boolean"}, bad=True)
        tool("edit", short, adjust=dict(level_mm=1000, bottle="flacon"), bad=True)
        # The neck reaches 135 mm, but the cap starts at 129.75 mm.
        # A failed fill request must not change the revision or the undo stack.
        liquid = start["parts"]["flacon_fill"]["profile"]
        for change in (dict(level_mm=132), dict(level_delta_mm=132-max(p[1] for p in liquid))):
            error = tool("edit", short, adjust=dict(change, bottle="flacon"), bad=True)
            assert "cap" in error["error"]
        assert tool("snapshot", short)["scene"]["parts"]["flacon_fill"]["profile"] == liquid
        high = tool("edit", short, adjust=dict(level_mm=129, bottle="flacon"))
        curved_clearance(start, tool("snapshot", high)["scene"]["parts"]["flacon_fill"])
        short = tool("undo", high)
        tool("get", short, paths=[{}], bad=True)
        tool("get", short, paths=["camera.eye.200"], bad=True)
        cap = tool("get", short, paths=["parts.flacon_cap"])["values"]["parts.flacon_cap"]
        assert abs(cap["pos"][1] - 137.85) < 1e-6 and abs(cap["height"] - 16.2) < 1e-6
        assert tool("snapshot", b)["scene"] == bottle
        assert tool("preview", b, width=48) == b
        assert tool("preview", b, width=64, height=36) == b
        assert tool("render", b, width=36, height=64, spp=2) == b
        for h in (0, True, 31, 513):
            tool("preview", b, width=48, height=h, bad=True)
            tool("reframe", b, width=48, height=h, bad=True)
        portrait = tool("reframe", b, width=64, height=144, occupancy=.66)
        photo = tool("snapshot", portrait)["scene"]
        assert photo["parts"] == bottle["parts"] and photo["camera"] != bottle["camera"]
        assert tool("preview", portrait, width=64, height=144) == portrait
        b = tool("undo", portrait)
        assert tool("snapshot", b)["scene"] == bottle
        for command in ("save", "export", "preview"):
            tool(command, b, out="not-a-file.png", bad=True)
        original = tool("undo", short)
        assert compact(start) == compact(tool("snapshot", original)["scene"])
        shortened = tool("redo", original)
        turned = tool("edit", shortened, adjust=dict(turn=45))
        restored = tool("undo", turned)
        assert tool("get", restored, paths=["camera.eye.0"])["values"]["camera.eye.0"] == 98
        changed = tool("edit", restored, set={"camera.fov": 31})
        tool("redo", changed, bad=True)
        tool("close", changed)
        tool("snapshot", changed, bad=True)
        raised = tool("edit", b, adjust=dict(level_mm=84))
        snapshot = tool("snapshot", raised)["scene"]
        assert snapshot["parts"]["bottle_fill"]["profile"][-1][1] == 84
        reset = tool("undo", raised)
        assert tool("snapshot", reset)["scene"] == bottle
        tool("open", scene=dict(bottle, **{"import": "x.obj"}), bad=True)
        tool("open", subject=[], bad=True)
        dup = tool("edit", reset, copy=dict(source="bottle", target="second", offset=[125, 0, 0]))
        clone = tool("snapshot", dup)["scene"]
        assert clone["parts"]["second"]["pos"] == [125, 0, 0]
        assert clone["parts"]["second_cap"]["parent"] == "second"
        tool("edit", dup, copy=dict(source="bottle", target="second", offset=[1, 1, 1]), bad=True)
        black = tool("edit", dup, finish=dict(part="second_cap", name="ink", change={"color": [0]*3}))
        painted = tool("snapshot", black)["scene"]
        assert painted["parts"]["bottle_cap"] == clone["parts"]["bottle_cap"]
        assert painted["parts"]["second_cap"]["material"] == "ink"
        assert painted["materials"]["ink"]["color"] == [0]*3
        assert tool("snapshot", tool("undo", black))["scene"] == clone
        tool("close", b, bad=True)
    with launch() as p:
        tool, _, _ = client(p)
        tool("snapshot", raised, bad=True)
        reopened = tool("open", scene=snapshot)
        assert tool("snapshot", reopened)["scene"] == snapshot
    local_files(bottle, guided_scene)
    print("PASS sessions: fit, isolation, revision, undo/redo, opt-in images, 2 KiB and reopen")


if __name__ == "__main__":
    main()
