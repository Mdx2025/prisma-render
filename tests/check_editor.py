"""End-to-end check for the interactive Studio editor (editor/server.py).

Starts the real bridge on 127.0.0.1:0 against build/studio and drives the JSON
API the browser uses: state, pick, transform and OpenPBR edits, time, undo/redo,
Photoreal in the same worker, glTF import, path rejection and clean shutdown.
Python stdlib only.
"""

import base64
import json
import os
import signal
import subprocess
import sys
import urllib.error
import urllib.request
import zlib
from pathlib import Path

from check_scenes import bottle_front, glowing, quad

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "editor" / "server.py"
BINARY = ROOT / "build" / "studio"
PASSED = []


def check(condition, label, detail=""):
    if not condition:
        raise AssertionError(f"FAIL {label} {detail}".strip())
    PASSED.append(label)
    print(f"ok   {label}" + (f"  ({detail})" if detail else ""), flush=True)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    if sys.platform == "darwin":
        state = subprocess.run(["ps", "-p", str(pid), "-o", "state="],
                               capture_output=True, text=True).stdout.strip()
        return bool(state) and not state.startswith("Z")
    try:
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except OSError:
        return False


class Client:
    def __init__(self, base):
        self.base = base

    def call(self, method, path, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                raw = res.read()
                ctype = res.headers.get("Content-Type", "")
                return res.status, (json.loads(raw) if ctype.startswith("application/json") else raw)
        except urllib.error.HTTPError as err:
            raw = err.read() or b"{}"
            try:
                return err.code, json.loads(raw)
            except ValueError:
                return err.code, {"error": raw[:200].decode("utf-8", "replace")}

    def upload(self, name, body):
        return self.binary("/api/scene/upload?name=" + name, body)

    def binary(self, path, body):
        req = urllib.request.Request(self.base + path, data=body, method="POST")
        req.add_header("Content-Type", "application/octet-stream")
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"{}")

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, body if body is not None else {}, **kw)


def pixels(data):
    """(x, y) -> RGB of the unfiltered PNG the server writes."""
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    at, packed = 8, b""
    while at < len(data):
        size = int.from_bytes(data[at : at + 4], "big")
        if data[at + 4 : at + 8] == b"IDAT":
            packed += data[at + 8 : at + 8 + size]
        at += 12 + size
    raw = zlib.decompress(packed)
    assert len(raw) == height * (3 * width + 1)
    assert all(raw[y * (3 * width + 1)] == 0 for y in range(height)), "filtered PNG"
    return lambda x, y: tuple(raw[y * (3 * width + 1) + 1 + 3 * x :][:3])


def start():
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), "--port", "0"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    # readline blocks until the server prints; it returns "" if the server dies.
    while True:
        line = proc.stdout.readline()
        if line.startswith("LISTENING "):
            return proc, line.split()[1]
        if not line:
            proc.wait(timeout=10)
            raise AssertionError("server did not start: " + proc.stderr.read())


def stop(proc, sig):
    proc.send_signal(sig)
    try:
        out, err = proc.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise AssertionError("server did not exit after " + sig.name)
    check("Traceback (most recent call last)" not in err, "no unhandled bridge errors", err[-400:] if "Traceback" in err else "")
    return proc.returncode, out


def check_bottle(api, pid):
    def state():
        return api.get("/api/state")[1]

    def scene():
        return api.post("/api/export", {"format": "json"})[1]

    start = state()
    v = start["version"]
    endpoint = "/api/scene/bottle?height_mm=150&version="
    photo = bottle_front()
    for path, body, expected in ((endpoint+str(v), b"bad file", 400),
                                 (endpoint+str(v-1), photo, 409),
                                 (endpoint.replace("150", "nan")+str(v), photo, 400)):
        status, _ = api.binary(path, body)
        old = state()
        check(status == expected and old["version"] == v and old["scene"] == start["scene"],
              "reject invalid or stale bottle fit atomically")
    for query in ("&cap=32", "&cap=32&fill=12", "&cap=32&fill=68&fill=61", "&cap=32&fill=nan",
                  "&threshold=6", "&cap=32&fill=68&threshold=0", "&cap=32&fill=68&threshold=256"):
        check(api.binary(endpoint + str(v) + query, photo)[0] == 400 and state()["version"] == v,
              "reject ambiguous guide rows without touching the scene")
    code, info = api.binary(endpoint+str(v), photo)
    loaded = state()
    check(code == 200 and info["worker_pid"] == pid and loaded["undo"]["count"] == 0,
          "fit a photograph into the active worker", info.get("error", ""))
    original = loaded["bottle"]
    check(original["source"]["assumed"]["height_mm"] == 150
          and original["source"]["observed"]["top"] == 12, "separate image evidence from assumptions")
    before = scene()
    edit = dict(target="bottle", version=loaded["version"], cap_scale=.8)
    code, _ = api.post("/api/edit", edit)
    scaled = scene()
    now = state()
    check(code == 200 and abs(original["cap_mm"]*.8 - now["bottle"]["cap_mm"]) < 1e-6
          and abs(original["bottom_mm"] - now["bottle"]["bottom_mm"]) < 1e-6
          and before["parts"]["bottle_shell"] == scaled["parts"]["bottle_shell"]
          and before["parts"]["bottle_fill"] == scaled["parts"]["bottle_fill"], "seat the shorter cap")
    check(api.post("/api/edit", edit)[0] == 409, "do not apply the same cap edit twice")
    level = dict(target="bottle", version=now["version"], level_mm=500)
    check(api.post("/api/edit", level)[0] == 400 and scene() == scaled, "an overflow keeps every part")
    check(api.binary(endpoint+str(now["version"]), photo[:-4])[0] == 400 and state()["undo"]["count"] == 1,
          "an invalid photo preserves pending undo")
    level["level_mm"] = original["level_mm"] + 5
    code, _ = api.post("/api/edit", level)
    raised = scene()
    check(code == 200 and state()["bottle"]["level_mm"] == level["level_mm"]
          and raised["parts"]["bottle_cap"] == scaled["parts"]["bottle_cap"], "change only the liquid")
    code, frame = api.post("/api/render/photoreal", dict(width=128, height=72, spp=2))
    check(code == 200 and frame["settings"] == "bottle" and frame["worker_pid"] == pid,
          "photo model has a scale-aware light rig", frame.get("error", ""))
    check(api.post("/api/export", {"format": "glb"})[1][:4] == b"glTF", "save a fitted GLB")
    for op, expected in (("undo", scaled), ("undo", before), ("redo", scaled)):
        check(api.post("/api/"+op)[0] == 200 and scene() == expected, "exact bottle "+op)
    exact = dict(target="bottle", version=state()["version"], cap_mm=18.75)
    check(api.post("/api/edit", exact)[0] == 200 and state()["bottle"]["cap_mm"] == 18.75 and
          abs(state()["bottle"]["bottom_mm"]-original["bottom_mm"]) < 1e-6, "absolute cap height")
    check(api.post("/api/undo")[0] == 200 and scene() == scaled, "undo absolute cap height")
    code, _ = api.upload("refit.json", json.dumps(scaled).encode())
    reopened = state()
    check(code == 200 and reopened["bottle"]["source"] is None
          and reopened["bottle"]["cap_mm"] == now["bottle"]["cap_mm"],
          "reload the geometry without inventing photo evidence")
    version = reopened["version"]
    code, _ = api.binary(endpoint + str(version) + "&cap=32&fill=68&threshold=6", photo)
    fitted = state()["bottle"]["source"]
    check(code == 200 and fitted["selected"]["assisted"] and fitted["edge_threshold"] == 6
          and fitted["supplied"] == {"cap_end": 32, "liquid_line": 68}
          and "cap_end" not in fitted["observed"] and "liquid_line" not in fitted["observed"],
          "manually placed edges are not camera observations")


def main():
    if not BINARY.is_file():
        raise SystemExit("build/studio missing: run make build/studio first")

    # 1. Host policy: anything but loopback is refused before binding.
    bad = subprocess.run(
        [sys.executable, str(SERVER), "--host", "0.0.0.0", "--port", "0"],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    check(bad.returncode != 0 and "LISTENING" not in bad.stdout and "refusing" in bad.stderr,
          "rejects --host 0.0.0.0", f"exit {bad.returncode}")

    proc, url = start()
    pid = None
    try:
        check(url.startswith("http://127.0.0.1:") and not url.endswith(":0"), "listens on 127.0.0.1 with --port 0", url)
        api = Client(url)

        # 2. State of the default dial scene.
        status, st = api.get("/api/state")
        pid = st["worker_pid"]
        check(status == 200 and st["scene"]["id"] == "examples/studio/dial.json", "state loads dial.json")
        check(alive(pid) and st["worker"]["alive"], "persistent worker is alive", f"pid {pid}")
        check(st["parts"]["grip"]["parent"] == "rotor" and len(st["objects"]) == 174,
              "scene tree has hierarchy and 174 objects")
        check(all(len(o["aabb"]) == 6 for o in st["objects"]), "every object has an AABB")
        brass0 = dict(st["materials"]["brass"])
        check({"base_color", "metalness", "specular_roughness", "specular_ior", "coat_weight", "sheen_weight",
               "thin_film_thickness_nm", "transmission_weight", "emission_luminance"} <= set(brass0),
              "OpenPBR material records")
        check(st["undo"]["count"] == 0 and st["redo"]["count"] == 0 and st["time"] == 0, "fresh undo/redo and time")
        check({"mode", "native_ms", "update_ms"} <= set(st["bvh"]) and st["stats"]["triangles"] > 0,
              "telemetry has bvh mode, native_ms, update_ms, triangles",
              f"{st['bvh']['mode']} {st['stats']['triangles']} tris")
        builds0 = st["bvh"]["counts"]["build"]

        # 3. Static assets and the shared WebGPU runtime modules.
        for path in ("/", "/editor/app.js", "/editor/styles.css", "/runtime/webgpu/scene_pack.mjs",
                     "/runtime/webgpu/pbr_raster.wgsl", "/runtime/webgpu/pathtrace.wgsl"):
            code, _ = api.get(path)
            check(code == 200, "serves " + path)
        for path in ("/runtime/webgpu/daemon.mjs", "/editor/server.py"):
            code, _ = api.get(path)
            check(code == 404, "does not serve " + path)
        code, _ = api.get("/api/state", headers={"Host": "attacker.example"})
        check(code == 403, "rejects foreign Host header")

        # 4. Picking through the scene camera centre ray.
        cam = dict(st["camera"], aspect=1.0)
        code, pick = api.post("/api/pick", {"u": 0.5, "v": 0.5, "camera": cam, "instance_id": 0})
        check(code == 200 and pick["hit"] and pick["triangles_tested"] > 0, "pick hits geometry",
              f"{pick.get('object')} at {pick.get('distance_mm')} mm")
        check(pick["worker_pid"] == pid and "mrt_agrees" in pick, "pick reports worker and id-buffer agreement")
        code, miss = api.post("/api/pick", {"u": 0.01, "v": 0.01, "camera": cam})
        check(code == 200 and not miss["hit"], "pick in an empty corner misses")

        # 5. Transform edits on the live worker: same pid, refit or reuse, never rebuild.
        pointer0 = list(st["parts"]["pointer"]["pos"])
        code, ed = api.post("/api/edit", {"target": "part", "name": "pointer", "transform": {"pos": [0, 30, 10]}})
        check(code == 200 and ed["worker_pid"] == pid and ed["bvh"] in ("refit", "reuse"),
              "translate edit keeps worker and refits", ed.get("bvh"))
        code, ed2 = api.post("/api/edit", {"target": "part", "name": "grip", "transform": {"rot": [0, 15, 0]}})
        check(code == 200 and ed2["bvh"] in ("refit", "reuse"), "rotate edit refits", ed2.get("bvh"))
        code, live = api.post("/api/edit", {"target": "part", "name": "body", "transform": {"pos": [0, 14, 0]},
                                            "transient": True})
        check(code == 200 and live.get("transient") and live["undo"] == 2,
              "transient drag update adds no undo step")
        code, done = api.post("/api/edit", {"target": "part", "name": "body", "transform": {"pos": [0, 15, 0]}})
        check(code == 200 and done["undo"] == 3, "drag commit adds one undo step")
        code, sc = api.post("/api/edit", {"target": "part", "name": "collar", "transform": {"scale": [1.1, 1, 1.1]}})
        check(code == 200 and sc["worker_pid"] == pid and sc["bvh"] in ("refit", "reuse"), "scale edit refits", sc.get("bvh"))

        # 6. OpenPBR edit: CPU-mapped and GPU-only fields.
        code, me = api.post("/api/edit", {"target": "material", "name": "brass",
                                          "openpbr": {"specular_roughness": 0.41, "sheen_weight": 0.25}})
        check(code == 200 and me["bvh"] == "reuse" and me["worker_pid"] == pid
              and me["cpu_applied"] == ["specular_roughness"] and me["gpu_only"] == ["sheen_weight"],
              "OpenPBR edit reuses the BVH")
        _, st2 = api.get("/api/state")
        check(st2["materials"]["brass"]["specular_roughness"] == 0.41 and st2["materials"]["brass"]["sheen_weight"] == 0.25,
              "OpenPBR values read back")
        code, _ = api.post("/api/edit", {"target": "material", "name": "brass", "openpbr": {"metalness": 7}})
        _, st3 = api.get("/api/state")
        check(code == 400 and st3["undo"]["count"] == 5 and st3["materials"]["brass"] == st2["materials"]["brass"],
              "invalid edit answers 400 and rolls back")

        # 7. Time on the live worker.
        code, tm = api.post("/api/time", {"time": 1.5})
        check(code == 200 and tm["worker_pid"] == pid and tm["bvh"] in ("reuse", "refit") and tm["time"] == 1.5,
              "time update without rebuild", tm.get("bvh"))

        # 8. Undo/redo restore exact values on the same worker.
        code, u1 = api.post("/api/undo")
        _, s_u1 = api.get("/api/state")
        check(code == 200 and s_u1["materials"]["brass"] == brass0 and u1["worker_pid"] == pid,
              "undo restores exact OpenPBR values", u1.get("bvh"))
        for _ in range(4):
            api.post("/api/undo")
        _, s_u = api.get("/api/state")
        check(s_u["parts"]["pointer"]["pos"] == pointer0 and s_u["undo"]["count"] == 0 and s_u["redo"]["count"] == 5,
              "undo restores exact transform", str(s_u["parts"]["pointer"]["pos"]))
        code, _ = api.post("/api/undo")
        check(code == 409, "undo past the start answers 409")
        code, r1 = api.post("/api/redo")
        _, s_r = api.get("/api/state")
        check(code == 200 and s_r["parts"]["pointer"]["pos"] == [0.0, 30.0, 10.0] and r1["worker_pid"] == pid
              and r1["bvh"] in ("refit", "reuse"), "redo restores exact transform", r1.get("bvh"))
        for _ in range(4):
            api.post("/api/redo")
        _, s_r5 = api.get("/api/state")
        check(s_r5["materials"]["brass"]["specular_roughness"] == 0.41 and s_r5["redo"]["count"] == 0,
              "redo replays the OpenPBR edit")
        code, _ = api.post("/api/redo")
        check(code == 409, "redo past the end answers 409")
        check(s_r5["time"] == 1.5, "timeline position survives undo/redo")

        # 9. Keyframes on the timeline.
        code, _ = api.post("/api/edit", {"target": "keyframe", "name": "pointer", "time": 2.0})
        _, s_k = api.get("/api/state")
        check(code == 200 and 2.0 in s_k["parts"]["pointer"]["keys"], "keyframe added at 2.0 s",
              str(s_k["parts"]["pointer"]["keys"]))

        # 10. Photoreal and Fast preview in the same worker, no rebuild.
        _, before = api.get("/api/state")
        code, ph = api.post("/api/render/photoreal", {"width": 128, "spp": 2, "camera": cam})
        png = base64.b64decode(ph["png_base64"]) if code == 200 else b""
        _, after = api.get("/api/state")
        check(code == 200 and png[:4] == b"\x89PNG", "Photoreal returns a valid PNG",
              f"{len(png)} bytes, {ph.get('render_ms')} ms, {ph.get('error', 'no error')}")
        check(ph["worker_pid"] == pid and ph["scene_rebuilt"] is False
              and after["bvh"]["counts"] == before["bvh"]["counts"], "Photoreal reuses the live worker scene",
              f"bvh {ph.get('bvh')}")
        check(ph["device"] == ph["requested_device"] == "cpu", "Photoreal defaults to CPU")
        code, auto = api.post("/api/render/photoreal", dict(width=128, spp=2, camera=cam, device="auto"))
        check(code == 200 and auto["device"] == "cpu" and auto["device_fallback"]
              and auto["png_base64"] == ph["png_base64"], "Auto preserves the camera and CPU pixels")
        code, bad = api.post("/api/render/photoreal", dict(device="invalid"))
        check(code == 400 and "device" in bad["error"], "reject unknown render device")
        code, pv = api.post("/api/render/preview", {"width": 96, "spp": 2, "camera": cam})
        check(code == 200 and base64.b64decode(pv["png_base64"])[:4] == b"\x89PNG" and pv["worker_pid"] == pid,
              "Fast preview frame from the live worker", f"{pv.get('render_ms')} ms")
        # A browser can leave a preview while the worker is sending it.
        # The next request must use the same worker, not a restarted session.
        with urllib.request.urlopen(urllib.request.Request(
            url + "/api/render/preview", data=b'{"width":640,"height":360,"spp":1}',
            headers={"Content-Type": "application/json"}), timeout=120) as preview:
            check(preview.status == 200 and len(preview.read(32)) == 32, "cancel a partial preview")
        code, resumed = api.get("/api/state")
        check(code == 200 and resumed["worker_pid"] == pid, "worker survives client cancellation")
        # Old width-only clients expect a square with extra horizontal coverage.
        wide = dict(cam, aspect=16/9)
        code, cover = api.post("/api/render/preview", dict(width=96, camera=wide))
        check(code == 200 and cover["height"] == 96 and cover["fov_rendered"] > cam["fov"],
              "legacy square preview still covers the viewport")
        for mode in ("preview", "photoreal"):
            route = "/api/render/" + mode
            for w, h in ((128, 72), (79, 113)):
                code, image = api.post(route, dict(width=w, height=h, camera=dict(cam, aspect=w/h), spp=2))
                raw = base64.b64decode(image["png_base64"]) if code == 200 else b""
                check(code == 200 and image["worker_pid"] == pid and not image["scene_rebuilt"]
                      and (image["width"], image["height"]) == (w, h)
                      and abs(image["fov_rendered"]-cam["fov"]) < .00001
                      and raw[16:24] == w.to_bytes(4, "big")+h.to_bytes(4, "big")
                      and len(pixels(raw)(w-1, h-1)) == 3, f"native {mode} {w} x {h} with vertical FOV")
            for w, h in ((64, True), (96, 0), (1920, 1081), (1921, 64)):
                code, rejection = api.post(route, dict(width=w, height=h))
                check(code == 400, f"reject invalid {mode} gate {w} x {h}")
        check(after["bvh"]["counts"]["build"] == builds0, "no full rebuild since load", str(after["bvh"]["counts"]))
        code, saved = api.post("/api/export", {"format": "json", "camera": cam, "version": after["version"]})
        check(code == 200 and "aspect" not in saved["camera"] and saved["camera"]["eye"] == cam["eye"]
              and any(k["time"] == 2 for k in saved["parts"]["pointer"]["motion"]),
              "scene export includes the viewport camera and keyed edits")
        code, _ = api.post("/api/export", {"format": "glb", "path": "ignored.glb"})
        check(code == 400, "downloads never accept output paths")
        code, _ = api.post("/api/export", {"format": "json", "version": -1})
        check(code == 409, "stale export refuses to capture a different pose")

        # 11. glTF import into the same worker.
        code, gl = api.post("/api/scene/load", {"path": "tests/fixtures/gltf/Box.glb"})
        _, sg = api.get("/api/state")
        check(code == 200 and gl["worker_pid"] == pid and sg["scene"]["kind"] == "import" and len(sg["objects"]) >= 1,
              "loads tests/fixtures/gltf/Box.glb", sg["scene"]["id"])
        part = next(iter(sg["parts"]))
        code, ge = api.post("/api/edit", {"target": "part", "name": part, "transform": {"pos": [120, 0, 0]}})
        check(code == 200 and ge["bvh"] in ("refit", "reuse") and ge["worker_pid"] == pid,
              "imported mesh edit refits", ge.get("bvh"))
        code, gp = api.post("/api/pick", {"u": 0.5, "v": 0.5, "camera": dict(sg["camera"], aspect=1.0)})
        check(code == 200 and gp["worker_pid"] == pid, "pick on the imported scene")
        code, _ = api.post("/api/export", {"format": "json"})
        check(code == 409, "no partial studio recipe for imported meshes")

        # A scene far past the old 5 m volume, with a picture on it and a flaw.
        sign = quad(**glowing(), nodes=[{"mesh": 0, "name": "board", "scale": [30, 30, 30]}, {"mesh": 7}])
        sign["scenes"] = [{"nodes": [0, 1]}]
        code, up = api.upload("sign.gltf", json.dumps(sign).encode())
        _, big = api.get("/api/state")
        check(code == 200 and big["stats"]["bounds_mm"][3] == 30000, "streams a 60 m model at its real size",
              str(big["stats"]["bounds_mm"]))
        check(len(big["scene"]["import"]["notes"]) == 1, "names what it left out", big["scene"]["import"]["notes"][0])
        front = {"eye": [0, 0, 120000], "target": [0, 0, 0], "fov": 28, "aspect": 1}
        code, hit = api.post("/api/pick", {"u": 0.25, "v": 0.25, "camera": front, "instance_id": 1})
        check(hit.get("part") == "board" and hit["mrt_agrees"] and abs(hit["point_mm"][2]) < 1,
              "picks with the worker's own ray", hit.get("method"))
        code, ph = api.post("/api/render/photoreal", {"width": 64, "spp": 4, "camera": front})
        rgb = pixels(base64.b64decode(ph["png_base64"])) if code == 200 else None
        check(code == 200 and all(rgb(x, y)[k] == max(rgb(x, y)) > min(rgb(x, y)) + 40
                                  for x, y, k in ((16, 16, 0), (48, 16, 1), (16, 48, 2))),
              "Photoreal shows the texture", ph.get("settings"))
        probe = json.loads(subprocess.check_output([sys.executable, ROOT / "studio/cli.py", "devices"]))
        code, gpu = api.post("/api/render/photoreal", dict(width=64, spp=4, camera=front, device="gpu"))
        if probe["gpu_available"]:
            check(code == 200 and gpu["device"] == gpu["requested_device"] == "gpu"
                  and gpu["backend"] == "photoreal-gpu" and not gpu.get("device_fallback"),
                  "imported board on hardware", gpu.get("error"))
            board = pixels(base64.b64decode(gpu["png_base64"]))
            check(all(board(x, y)[k] == max(board(x, y)) > min(board(x, y)) + 40
                      for x, y, k in ((16, 16, 0), (48, 16, 1), (16, 48, 2))),
                  "GPU Photoreal shows the texture")
        else:
            check(code == 400 and "photoreal failed:" in gpu["error"]
                  and "imported models" not in gpu["error"] and "png_base64" not in gpu,
                  "no silent CPU for forced GPU", gpu.get("error"))
        api.post("/api/edit", {"target": "part", "name": "board", "transform": {"pos": [500, 0, 0]}})
        _, moved = api.get("/api/state")
        api.post("/api/undo")
        _, back = api.get("/api/state")
        check(moved["stats"]["bounds_mm"][3] == 30500 and back["stats"] == big["stats"], "moves and restores the model")
        code, bad = api.upload("broken.glb", b"glTF nothing here")
        _, kept = api.get("/api/state")
        check(code == 400 and kept["stats"] == back["stats"], "an unreadable upload keeps the open scene", bad.get("error"))
        code, _ = api.post("/api/render/preview", {"width": 64})
        check(code == 200, "the kept scene still renders")

        # 12. Path rejection and the espresso scene.
        for bad_path in ("../README.md", "examples/../../etc/passwd", "/etc/passwd"):
            code, err = api.post("/api/scene/load", {"path": bad_path})
            check(code == 400, "rejects " + bad_path, err.get("error"))
        code, _ = api.post("/api/scene/load", {"path": "examples/studio/missing.json"})
        check(code == 404, "missing scene answers 404")
        code, esp = api.post("/api/scene/load", {"path": "benchmarks/espresso/espresso.json"})
        check(code == 200 and esp["worker_pid"] == pid, "loads benchmarks/espresso/espresso.json")
        code, et = api.post("/api/time", {"time": 2.5})
        check(code == 200 and et["bvh"] in ("refit", "reuse"), "animated espresso time refits", et.get("bvh"))

        check_bottle(api, pid)

        # 13. Native studies share a worker. Scrubbing must not keep every
        # historic simulation mesh or serve stale bytes after seeking back.
        code, _ = api.post("/api/scene/load", {"path": "study:../dial"})
        check(code == 400, "study names use the built-in allowlist")
        studies = {s["id"] for s in st["scenes"] if s["kind"] == "study"}
        check(len(studies) == 8, "eight built-in native studies")
        for name in sorted(studies):
            code, info = api.post("/api/scene/load", {"path": name})
            check(code == 200 and info["worker_pid"] == pid, "loads " + name)
            meta = api.get("/api/state")[1]["bottle"]
            check((meta and meta["group"] == "flacon" and meta["source"] is None)
                  if name == "study:perfume" else meta is None, "clear the fit on scene change")
            if name == "study:perfume":
                change = dict(target="bottle", version=api.get("/api/state")[1]["version"])
                check(api.post("/api/edit", dict(change, level_mm=132))[0] == 400,
                      "native stopper blocks the liquid below the glass rim")
                check(api.post("/api/edit", dict(change, level_mm=129))[0] == 200
                      and api.get("/api/state")[1]["bottle"]["level_mm"] == 129,
                      "fill follows the native curved shoulder")
            if name not in ("study:dress", "study:splash"):
                continue
            part = "pour" if name == "study:splash" else "alma_skirt"
            poses = []
            for t in (0, 0.08, 0.16, 0.08):
                api.post("/api/time", {"time": t})
                _, current = api.get("/api/state")
                assert current["time"] == t and current["parts"][part]["animated"]
                assert current["stats"]["cached_meshes"] == 0
                key = next(o["shape"] for o in current["objects"] if o["part"] == part)
                _, packet = api.get("/api/mesh?keys=" + key)
                poses.append(packet["meshes"][key]["positions"])
            check(poses[1] == poses[3] and poses[0] != poses[1] != poses[2],
                  name + " mesh replay and eviction")
            code, payload = api.post("/api/export", {"format": "glb"})
            check(code == 200 and payload[:4] == b"glTF", name + " live model download")
            code, photo = api.post("/api/render/photoreal", {"width": 64, "spp": 2})
            check(code == 200 and photo["settings"] == name, name + " native study lights")
    finally:
        rc, out = stop(proc, signal.SIGTERM)
    # bridge.close() waits for the worker before the server prints STOPPED.
    check("STOPPED" in out and rc == 0, "SIGTERM shuts down cleanly", f"exit {rc}")
    check(pid is not None and not alive(pid), "worker exits with the server (no orphan)", f"pid {pid}")

    proc2, url2 = start()
    _, st = Client(url2).get("/api/state")
    pid2 = st["worker_pid"]
    rc2, out2 = stop(proc2, signal.SIGINT)
    check("STOPPED" in out2 and rc2 == 0 and not alive(pid2), "SIGINT shuts down and reaps the worker", f"pid {pid2}")
    print(f"check_editor: {len(PASSED)} checks passed", flush=True)


if __name__ == "__main__":
    try:
        main()
    except AssertionError as err:
        print(err, flush=True)
        sys.exit(1)
