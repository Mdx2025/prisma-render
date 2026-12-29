"""Run the 20 edits against real processes with a fixed, non-LLM client.

Measure the tool channel, including startup. Do not interpret this as model
usage, billing or the success rate of an autonomous agent.
"""

import argparse
from base64 import b64decode
from copy import deepcopy
from hashlib import sha256
import json
from math import cos, radians, sin
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))
from author import study
from cli import Session, edit
from create import Scene
from model import read, require
from vision import frame

METHODS = ["mcp", "live", "session"]


def wire(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def fixture(i):
    if i <= 5:
        return study("perfume")
    s = Scene(eye=[72, 92, 302], target=[0, 65, 0])
    s.material("glaze", color=[.05, .39, .42], rough=.24, metal=0)
    s.material("accent", color=[.6, .27, .05], rough=.23, metal=.65)
    if i <= 10:
        s.part("vase", "lathe", "glaze", sides=64,
               profile=[[20, 0], [43, 25], [41, 62], [18, 101], [18, 136], [25, 145],
                        [22, 145], [15, 136], [15, 101], [37, 62], [39, 25], [18, 3]])
    elif i <= 15:
        for k in (["box", "twin"] if i == 14 else ["box"]):
            s.group(k, pos=[0 if k == "box" else 100, 0, 0])
            s.part(k+"_body", "box", "glaze", parent=k, size=[75, 120, 46], pos=[0, 60, 0])
            s.part(k+"_lock", "box", "accent", parent=k, size=[20, 16, 3], pos=[0, 93, 24.5])
    else:
        s.group("mug", rot=[0, 0, 0])
        s.part("body", "lathe", "glaze", parent="mug", sides=64,
               profile=[[40, 0], [45, 108], [41, 108], [36, 6]])
        s.part("handle", "sweep", "accent", parent="mug", radius=5,
               path=[[42, 90, 0], [65, 92, 0], [76, 77, 0], [73, 48, 0], [41, 25, 0]])
    return json.loads(wire(s.data))


def rotated(scene, degrees):
    eye, target = [scene["camera"][k] for k in ("eye", "target")]
    x, y, z = [a-b for a, b in zip(eye, target)]
    a = radians(degrees)
    return [target[0]+x*cos(a)+z*sin(a), eye[1], target[2]+z*cos(a)-x*sin(a)]


def actions(i, source, checker):
    """A client may hold the same initial scene and undo stack in every arm.
    Yield (compact request, equivalent ordinary set patch, expected error)."""
    def change(patch, **cmd):
        return dict(op="edit", **(cmd or {"set": patch})), patch, False

    def turn(angle):
        return change({"camera.eye": rotated(source, angle)}, adjust=dict(turn=angle))

    def back(path, value):
        return dict(op="undo"), {path: value}, False

    if i in (1, 5):
        factor = .8 if i == 1 else .9
        cap = source["parts"]["flacon_cap"]
        patch = {"parts.flacon_cap.height": cap["height"]*factor,
                 "parts.flacon_cap.pos.1": cap["pos"][1]-(1-factor)*cap["height"]/2}
        yield change(patch, adjust=dict(bottle="flacon", cap_scale=factor))
        if i == 5:
            yield turn(45)
            yield back("camera.eye", source["camera"]["eye"])
    elif i == 2:
        # Initial fill is in the straight portion, safely below the shoulder.
        shell = source["parts"]["flacon_shell"]["profile"]
        base = shell[-1][1]+.2
        level = max(p[1] for p in source["parts"]["flacon_fill"]["profile"])+5
        r, y = shell[-1]
        r2, y2 = shell[-2]
        profile = [[r+(r2-r)*(base-y)/(y2-y)-.2, base], [r2-.2, y2], [r2-.2, level]]
        yield change({"parts.flacon_fill.profile": profile, "parts.flacon_fill.smooth": False},
                     adjust=dict(bottle="flacon", level_mm=level))
    elif i == 3:
        material = dict(source["materials"]["gold"], color=[.005]*3)
        yield change({"materials": {**source["materials"], "ink": material}, "parts.flacon_cap.material": "ink"},
                     finish=dict(part="flacon_cap", name="ink", change=dict(color=[.005]*3)))
    elif i == 4:
        yield turn(45)
    elif i == 6:
        yield change({"parts.vase.profile.5.0": 27.5, "parts.vase.profile.6.0": 24.5})
    elif i == 7:
        yield change({f"parts.vase.profile.{j}.1": source["parts"]["vase"]["profile"][j][1]+12
                      for j in (4, 5, 6, 7)})
    elif i == 8:
        yield change({"materials.glaze.rough": .85})
    elif i == 9:
        checker.update(source)
        fitted = frame(checker, both_views=True, occupancy=.8)
        yield dict(op="reframe", occupancy=.8), {"camera": fitted["camera"]}, False
    elif i == 10:
        yield turn(90)
        yield back("camera.eye", source["camera"]["eye"])
    elif i == 11:
        yield change({"parts.box_body.size.2": 46*1.15, "parts.box_lock.pos.2": 46*1.15/2+1.5})
    elif i == 12:
        yield change({"materials.accent.color": [.02, .2, .35]})
    elif i == 13:
        parts = source["parts"]
        new = dict(parts, twin=dict(pos=[100, 0, 0]), twin_body=dict(parts["box_body"], parent="twin"),
                   twin_lock=dict(parts["box_lock"], parent="twin"))
        yield change({"parts": new}, copy=dict(source="box", target="twin", offset=[100, 0, 0]))
    elif i == 14:
        yield change({"parts.twin.pos.0": 130})
        yield back("parts.twin.pos.0", 100)
    elif i in (15, 20):
        yield change({"parts.box_body.size.0": 86} if i == 15 else {"materials.accent.rough": .42})
        yield dict(op="reopen"), {}, False
    elif i == 16:
        yield change({"parts.mug.rot.1": 90})
    elif i == 17:
        yield change({"parts.handle.material": "glaze"})
    elif i == 18:
        yield turn(-35)
        yield change({"camera.eye": rotated(source, 35)})
    elif i == 19:
        cmd, patch, _ = change({"parts.handle.radius": -1})
        yield cmd, patch, True


def same(a, b):
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(same(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if type(a) in (float, int) and type(b) in (float, int):
        return abs(a-b) < 1e-8
    return type(a) is type(b) and a == b


class Client:
    def __init__(self, method, folder, row, enc):
        self.method, self.folder, self.row, self.enc = method, folder, row, enc
        self.p = None
        self.opens = 0
        self.last_image = None

    def close(self):
        if self.p:
            self.p.stdin.close()
            self.p.stdout.close()
            require(self.p.wait(timeout=30) == 0, "tool process failed")
            self.p = None

    def record(self, tag, raw):
        self.row[tag+"_bytes"] += len(raw.encode())
        if self.enc:
            self.row[tag+"_tokens"] += len(self.enc.encode_ordinary(raw))

    def exchange(self, obj=None, *, count=True, notify=False):
        data = wire(obj)+"\n" if obj else ""
        if data:
            self.p.stdin.write(data)
            self.p.stdin.flush()
        reply = "" if notify else self.p.stdout.readline()
        if count:
            self.row["calls"] += 1
            self.record("request", data)
            self.record("reply", reply)
            self.size = len(data.encode())+len(reply.encode())
        return None if notify else json.loads(reply)

    def open(self, scene):
        self.close()
        self.opens += 1
        self.scene = scene
        self.changes = {}
        cmd = [sys.executable, ROOT / "studio/cli.py"]
        if self.method == "mcp":
            cmd += ["mcp"]
        else:
            src = self.folder / f"start{self.opens}.json"
            src.write_text(wire(scene))
            self.row["loaded_file_bytes"] += src.stat().st_size
            if self.enc:
                self.row["loaded_file_tokens"] += len(self.enc.encode_ordinary(wire(scene)))
            cmd += ["live", src]
            if self.method == "session":
                cmd.append("--sessions")
        self.record("request", "prisma "+" ".join(Path(x).name for x in cmd[2:]))
        self.p = subprocess.Popen(cmd, cwd=self.folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        if self.method == "mcp":
            self.exchange(dict(jsonrpc="2.0", id=0, method="initialize", params=dict(
                protocolVersion="2025-06-18", capabilities={}, clientInfo={})))
            self.exchange(dict(jsonrpc="2.0", method="notifications/initialized"), notify=True)
            if self.opens > 1:
                self.preview({}, False)
        else:
            res = self.exchange()
            require(res.pop("ok"), "failed to open")
            self.ref = res

    def preview(self, patch, expect_error, occupancy=None):
        args = dict(width=32)
        reframe = occupancy is not None
        if self.row["task"] <= 5 and not reframe:
            args.update(subject="perfume")
            args["set"] = {**self.changes, **patch}
        else:
            args.update(scene=self.scene)
            if patch:
                args["set"] = patch
        name = "prisma_reframe" if reframe else "prisma_preview"
        if reframe:
            args.pop("set", None)
            args.update(occupancy=occupancy, width=128)
        result = self.exchange(dict(jsonrpc="2.0", id=self.row["calls"], method="tools/call",
                                    params=dict(name=name, arguments=args)))["result"]
        require(bool(result.get("isError")) == expect_error, "unexpected MCP status")
        if not expect_error:
            if reframe:
                self.scene = json.loads(result["content"][0]["text"])
                self.changes["camera"] = self.scene["camera"]
            else:
                self.scene = edit(self.scene, patch) if patch else self.scene
                self.changes.update(patch)
                self.row["images"] += 1
                encoded = result["content"][-1]["data"]
                self.last_image = b64decode(encoded, validate=True)
                self.row["image_chars"] += len(encoded)
                if self.enc:
                    self.row["image_wire_tokens"] += len(self.enc.encode_ordinary(encoded))

    def show(self):
        # Tasks 10 and 18 actually request the resulting images. Reuse the
        # MCP preview already received; both local clients can save a PNG.
        if self.method == "mcp":
            image = self.last_image
        else:
            dest = "view" + str(self.row["calls"]) + ".png"
            request = (dict(op="preview", **self.ref, width=32, out=dest) if self.method == "session"
                       else dict(preview=dict(width=32, spp=2, out=dest)))
            answer = self.exchange(request)
            image = (self.folder/dest).read_bytes()
            require(answer["ok"] and answer["bytes"] == len(image), "failed preview")
            self.row["images"] += 1
            self.row["image_file_bytes"] += len(image)
        require(image and image.startswith(b"\x89PNG"), "missing requested view")
        self.row["requested_views"].append(sha256(image).hexdigest())

    def snapshot(self, count):
        if self.method in ("live", "session"):
            dest = ("save" if count else "audit") + str(self.row["calls"]) + ".json"
            cmd = (dict(op="save", **self.ref, out=dest) if self.method == "session" else {"save": dest})
            require(self.exchange(cmd, count=count)["ok"], "failed to save")
            return read(self.folder/dest)
        return self.scene

    def act(self, cmd, patch, expect_error):
        if cmd["op"] == "reopen":
            self.open(self.snapshot(True))
            return
        if self.method == "mcp":
            self.preview(patch, expect_error, cmd.get("occupancy"))
        elif self.method == "session":
            res = self.exchange(dict(cmd, **self.ref))
            require(res.pop("ok") != expect_error, "unexpected session status")
            if not expect_error:
                self.ref = res
            self.row["max_edit_bytes"] = max(self.size, self.row["max_edit_bytes"])
            require(self.size <= 2048, "edit exceeded budget")
        else:
            res = self.exchange({"set": patch})
            require(res["ok"] != expect_error, "unexpected live status")


def attempt(i, trial, method, checker, enc):
    row = dict(task=i, trial=trial, method=method, calls=0, request_bytes=0, reply_bytes=0,
               max_edit_bytes=0, images=0, image_chars=0, image_file_bytes=0,
               requested_views=[], loaded_file_bytes=0, cached_tokens=None, ok=False)
    if enc:
        row.update(request_tokens=0, reply_tokens=0, loaded_file_tokens=0, image_wire_tokens=0)
    with TemporaryDirectory() as tmp:
        client = Client(method, Path(tmp), row, enc)
        source = fixture(i)
        sequence = list(actions(i, source, checker))
        started = perf_counter()
        try:
            client.open(source)
            state = deepcopy(source)
            for cmd, patch, invalid in sequence:
                client.act(cmd, patch, invalid)
                if i in (10, 18):
                    client.show()
                if not invalid and patch:
                    state = edit(state, patch)
            if i in (10, 18):
                require(len(set(row["requested_views"])) == 2, "same view twice")
            row["client_ms"] = round((perf_counter()-started)*1000, 3)
            actual = client.snapshot(False)  # Grader, never shown to the client.
            require(same(actual, state), "wrong final scene")
            row.update(ok=True, expected=sha256(wire(state).encode()).hexdigest())
        except (ValueError, KeyError, OSError, TimeoutError) as e:
            row["error"] = str(e)
        finally:
            client.close()
        row["elapsed_ms"] = round((perf_counter()-started)*1000, 3)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--tokens", action="store_true", help="also count o200k_base tokens (requires tiktoken)")
    args = p.parse_args()
    require(1 <= args.runs <= 30, "use 1..30 repetitions")
    enc = None
    if args.tokens:
        import tiktoken

        enc = tiktoken.get_encoding("o200k_base")
        print("tiktoken", tiktoken.__version__, enc.name, flush=True)
    with subprocess.Popen([ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        checker = Session(worker)
        rows = []
        with args.out.open("x") as stream:
            for i in range(1, 21):
                for r in range(args.runs):
                    for j in range(3):
                        method = METHODS[(i+r+j) % 3]
                        item = attempt(i, r, method, checker, enc)
                        if not item["ok"]:
                            print(i, method, item["error"], flush=True)
                        rows.append(item)
                        print(wire(item), file=stream, flush=True)
    for task in (10, 18):
        views = {tuple(row["requested_views"]) for row in rows if row["task"] == task and row["ok"]}
        require(len(views) <= 1, "different requested views between clients")
    for method in METHODS:
        group = [a for a in rows if a["method"] == method]
        ok = sum(a["ok"] for a in group)
        print(method, ok, "/", len(group), "max edit bytes", max(a["max_edit_bytes"] for a in group))
        if enc and ok:
            print("tool-channel tokens / success:",
                  sum(a["request_tokens"]+a["reply_tokens"] for a in group)/ok)
    require(all(a["ok"] for a in rows), "at least one action failed")


if __name__ == "__main__":
    main()
