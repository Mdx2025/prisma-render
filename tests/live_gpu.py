"""Compare explicit Photoreal GPU edits with and without a persistent process."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--allow-software", action="store_true")
args = parser.parse_args()
# Change lighting, restore it, then invalidate by guides, shape and sample budget.
edits = [(33, 19, 4, .5, False), (33, 19, 4, 1., False), (33, 19, 4, .5, False),
         (33, 19, 4, .5, True), (19, 33, 4, .5, True), (19, 33, 5, .5, True),
         (33, 19, 4, .5, False)]
with TemporaryDirectory() as tmp:
    outputs = []
    adapters = set()
    for reuse in (False, True):
        requests, paths = [], []
        for i, (w, h, spp, gain, detail) in enumerate(edits):
            path = Path(tmp) / f"{reuse}-{i}.ppm"
            paths.append(path)
            photo = dict(bounces=4, denoise=True, detail=detail, gain=gain,
                         hdri="benchmarks/espresso/photo/studio.hdr")
            requests.append(dict(render=dict(width=w, height=h, spp=spp, out=str(path), photo=photo,
                                             device="gpu", allow_software=args.allow_software)))
        cmd = ["./prisma", "live", "examples/studio/dial.json"]
        if reuse:
            cmd.append("--reuse-gpu")
        data = "".join(json.dumps(r) + "\n" for r in requests)
        result = subprocess.run(cmd, text=True, input=data, stdout=subprocess.PIPE, timeout=600,
                                env=dict(os.environ, PRISMA_WEBGPU_STILLS="0"), check=True)
        rows = list(map(json.loads, result.stdout.splitlines()))
        assert len(rows) == 1 + len(edits) and all(r["ok"] for r in rows), rows
        for i, row in enumerate(rows[1:]):
            assert row["device"] == "gpu" and not row.get("stream_restarted")
            assert row.get("stream_reused", False) == (reuse and i in (1, 2))
            if row["fallback"]:
                assert args.allow_software and row["render_ms"] is None
            adapters.add((row["backend"], row["adapter"], row["fallback"]))
        images = [path.read_bytes() for path in paths]
        assert images[0] == images[2] == images[-1] != images[1]
        outputs.append(images)
    assert outputs[0] == outputs[1] and len(adapters) == 1
print("PASS: seven matching fresh and reused Photoreal stills", adapters.pop())
