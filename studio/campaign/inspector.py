"""Package the public Prisma camera controller and technical meshes for offline review."""

from base64 import b64encode
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def page(report, takes):
    directory = ROOT / "viewer"
    model = dict(
        fps=report["fps"],
        height=report["height_mm"],
        cap=report["cap"],
        interaction=report["interaction"],
        tracks=[],
    )
    chunks = []
    for i, (take, binary) in enumerate(takes):
        frames = [
            {
                k: s[k]
                for k in (
                    "frame",
                    "pose",
                    "drop",
                    "strain",
                    "support",
                    "contacts",
                    "particles",
                    "penetration",
                    "quantum",
                    "grid",
                    "reaction",
                )
            }
            for s in take["states"]
            if "grid" in s
        ]
        model["tracks"].append(
            dict(
                mass=take["mass"],
                shape=take["shape"],
                stride=(report["frames"] + 479) // 480,
                frames=frames,
                **take["metrics"],
            )
        )
        data = b64encode(gzip.compress(binary, compresslevel=4, mtime=0)).decode()
        chunks.append(f'<script type="application/octet-stream" id="mesh{i}">{data}</script>')
    html = (directory / "inspector.html").read_text()
    # Share the editor tokens without global toolbar/layout styles.
    css = (ROOT / "editor/styles.css").read_text().split("}", 1)[0] + "}"
    html = html.replace("__THEME__", css).replace("__CAMERA__", (directory / "camera.mjs").read_text())
    html = html.replace("__SCRIPT__", (directory / "inspector.mjs").read_text())
    html = html.replace("__MODEL__", json.dumps(model, allow_nan=False).replace("<", r"\u003c"))
    return html.replace("__BINARY__", "\n".join(chunks)).encode()
