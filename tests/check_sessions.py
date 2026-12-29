"""Exercise the MCP transport, not just the in-memory document table."""

from base64 import b64decode, b64encode
import struct
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from export import png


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
        if op in ("edit", "reframe", "undo", "redo") and not bad:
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

    # Bright background, blue liquid and an independently specified dark lid.
    def pixel(x, y):
        if 12 <= y < 32 and 48 <= x < 80:
            return bytes((20, 30, 40))
        if 32 <= y < 116 and abs(x - 63.5) < (14 if y < 43 else 26):
            return bytes((150, 180, 204) if y < 68 else (26, 59, 200))
        return b"\xff\xff\xff"

    raw = png(128, b"".join(pixel(x, y) for y in range(128) for x in range(128)))
    params = dict(name="prisma_fit", arguments=dict(mode="bottle", png=b64encode(raw).decode()))
    result, _ = exchange("tools/call", params)
    assert not result.get("isError"), result
    created, proof = [json.loads(c["text"]) for c in result["content"]]
    assert proof["selected"]["mode"] == "bottle" and proof["assumed"]["height_mm"] == 150
    first = tool("open", reference=params["arguments"])
    assert first.pop("fit") == proof
    assert tool("snapshot", first)["scene"] == created
    tool("close", first)
    return tool, created


def local_files(bottle):
    """Only the local transport can be asked to write a recipe or geometry."""
    with TemporaryDirectory() as temp:
        root = Path(temp)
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


def main():
    def launch():
        return subprocess.Popen([sys.executable, ROOT / "studio/cli.py", "mcp", "--sessions"],
                                text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    with launch() as p:
        tool, bottle = client(p)
        a = tool("open", subject="perfume")
        b = tool("open", scene=bottle)
        assert a != b
        start = tool("snapshot", a)["scene"]
        short = tool("edit", a, adjust=dict(bottle="flacon", cap_scale=.8))
        assert short["revision"] == 1
        assert "stale" in tool("undo", a, bad=True)["error"]
        tool("edit", short, set={"parts.flacon_cap.height": -20}, bad=True)
        tool("edit", short, set={"parts.flacon_cap.shape": "boolean"}, bad=True)
        tool("edit", short, adjust=dict(level_mm=1000, bottle="flacon"), bad=True)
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
        tool, _ = client(p)
        tool("snapshot", raised, bad=True)
        reopened = tool("open", scene=snapshot)
        assert tool("snapshot", reopened)["scene"] == snapshot
    local_files(bottle)
    print("PASS sessions: fit, isolation, revision, undo/redo, opt-in images, 2 KiB and reopen")


if __name__ == "__main__":
    main()
