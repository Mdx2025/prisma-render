"""Real Studio and client protocols with a simulated WebGPU transport."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, "studio")
import cli
import device


def run(argv, commands, push, env="0"):
    reader = TextIOWrapper(BytesIO(b"".join(json.dumps(row).encode() + b"\n" for row in commands)))
    output = StringIO()
    adapter = device.Adapter(backend="vulkan", name="test")
    with patch.object(device, "PhotoStream") as build, \
            patch.object(device, "probe_adapter", return_value=adapter), \
            patch.object(sys, "stdin", reader), patch.object(sys, "argv", ["prisma", *argv]), \
            patch.dict(os.environ, PRISMA_WEBGPU_STILLS=env), redirect_stdout(output):
        stream = build.return_value
        stream.proc.poll.return_value = None
        stream.push.side_effect = push
        cli.main()
        assert build.call_count == stream.close.call_count
    return [json.loads(line) for line in output.getvalue().splitlines()], build.call_count


scene = "examples/studio/dial.json"
with TemporaryDirectory() as tmp:
    fail = Path(tmp) / "bad.ppm"
    good = Path(tmp) / "ok.ppm"
    commands = [
        {"render": dict(device="gpu", photo={}, width=2, spp=1, out=str(fail))},
        {"render": dict(width=2, spp=1, out=str(good))},
    ]
    rows, count = run(["live", scene], commands, [(bytes(64), dict(fallback=False, backend="vulkan"))], env="1")
    assert count == 1 and [r["ok"] for r in rows] == [True, False, True]
    assert "adapter metadata" in rows[1]["error"] and rows[2]["device"] == "cpu"
    assert not fail.exists() and good.read_bytes().startswith(b"P6\n2 2\n255\n")


def rpc(ident, method, **params):
    return dict(jsonrpc="2.0", id=ident, method=method, params=params)


def sums(packet, size):
    return bytes(size), dict(backend="vulkan", adapter="test", fallback=False)


# Each switch must discard the hot process, even if a take is rejected.
with TemporaryDirectory() as tmp:
    def render(index, **options):
        path = Path(tmp) / f"{index}.ppm"
        return {"render": dict(out=str(path), width=4, spp=1, **options)}

    def gpu(index):
        return render(index, device="gpu", photo={})

    invalid = dict(out=str(Path(tmp) / "invalid"), photo={}, width=4, spp=1, slices=1, start=0, end=0, fps=1)
    commands = [gpu(0), gpu(1), render(2), gpu(3), render(4, device="auto", photo={}),
                gpu(5), {"animate": invalid}, gpu(7)]
    rows, count = run(["live", scene, "--reuse-gpu"], commands, sums)
    assert count == 4 and len(rows) == 9
    assert [r.get("device") for r in rows[1:]] == ["gpu", "gpu", "cpu", "gpu", "cpu", "gpu", None, "gpu"]
    assert not rows[7]["ok"] and "start must be before end" in rows[7]["error"]
    assert [i for i, row in enumerate(rows[1:]) if row.get("stream_reused")] == [1]
    assert len(list(Path(tmp).glob("*.ppm"))) == 7 and not Path(invalid["out"]).exists()


# The server owner, not a tool argument, enables reuse. One loss and one
# replacement across three requests; an ordinary CPU request then releases it.
edits = [
    rpc(1, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={}),
    dict(jsonrpc="2.0", method="notifications/initialized"),
]
for i, mode in enumerate(("gpu", "gpu", "gpu", "cpu"), 2):
    edits.append(rpc(i, "tools/call", name="prisma_render",
                     arguments=dict(subject="berry", width=32, spp=2, device=mode)))
calls = []


def lose_once(packet, size):
    calls.append(packet)
    if len(calls) == 2:
        raise device._IdleDeviceLoss()
    return sums(packet, size)


rows, count = run(["mcp", "--sessions", "--reuse-gpu"], edits, lose_once)
assert count == 2 and len(calls) == 4 and calls[1] == calls[2]
reports = [json.loads(r["result"]["content"][0]["text"])["render"] for r in rows[1:]]
assert [r["device"] for r in reports] == ["gpu", "gpu", "gpu", "cpu"]
assert [r.get("stream_restarted", False) for r in reports] == [False, True, False, False]
assert [r.get("stream_reused", False) for r in reports] == [False, False, True, False]
assert reports[1]["stream_restart_reason"] == "device_lost_before_submit"
print("PASS live JSONL and MCP: failure isolation, explicit reuse, restart report and CPU recovery")
