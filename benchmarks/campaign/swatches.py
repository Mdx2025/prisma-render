"""Make an editable Orbit study: change the textile or the light, never both."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples/campaign"
sys.path.insert(0, str(ROOT / "studio"))
from campaign.recipe import FABRICS, LOOKS  # noqa: E402


def sample(recipe, directory):
    with TemporaryDirectory() as temp:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "studio/cli.py"),
                "campaign",
                str(recipe),
                "--out",
                temp,
                "--frames",
                "45",
                "--width",
                "320",
                "--height",
                "452",
                "--samples",
                "4",
                "--refine",
                "2",
            ],
            check=True,
        )
        work = Path(temp)
        report = json.loads((work / "report.json").read_text())
        shutil.copyfile(work / "frame-0045.png", directory / (recipe.stem + ".png"))
        return report


def study(out, recipes_only):
    out.mkdir(parents=True, exist_ok=False)
    scene = json.loads((EXAMPLES / "orbit.json").read_text())
    scene["product"]["label"]["resolution"] = 1024
    shutil.copyfile(EXAMPLES / "orbit.svg", out / "orbit.svg")
    rows = ["# Orbit · swatches", "", "Keep the JSON and [artwork](orbit.svg) together."]
    results = {}
    poses = None
    for section, obj, key, presets in [
        ("Fabric under the technology rig", "fabric", "material", FABRICS),
        ("Light rigs on satin", "lighting", "preset", LOOKS),
    ]:
        rows.extend(["", "## " + section, ""])
        if not recipes_only:
            rows.extend(
                [
                    "| Frame 45 | Recipe | Contact | Lowest frame | Descent | Warnings |",
                    "| --- | --- | ---: | ---: | ---: | --- |",
                ]
            )
        for name in presets:
            variant = deepcopy(scene)
            variant[obj][key] = name
            file = out / (name + ".json")
            file.write_text(json.dumps(variant, indent=2) + "\n")
            recipe = f"[{name}]({file.name})"
            if recipes_only:
                rows.append("- " + recipe)
                continue
            report = sample(file, out)
            if obj == "lighting":
                track = [s["pose"] for s in report["states"]]
                if poses is not None and track != poses:
                    raise ValueError(f"changing the rig changed the trajectory: {name}")
                poses = track
            metrics = report["metrics"]
            results[name] = dict(group=obj, sha256=report["images"]["45"]["sha256"], **metrics)
            warnings = ", ".join(w["code"] for w in metrics["warnings"]) or "None"
            rows.append(
                f"| ![{name}]({name}.png) | {recipe} | {metrics['contact']} | "
                f"{metrics['bottom']} | {metrics['descent']:.2f} mm | {warnings} |"
            )
    if not recipes_only:
        if results["satin"]["sha256"] != results["technology"]["sha256"]:
            raise ValueError("the shared control has different pixels")
        (out / "measurements.json").write_text(json.dumps(results, indent=2) + "\n")
    (out / "README.md").write_text("\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory")
    parser.add_argument("--recipes-only", action="store_true", help="skip renders and measurements")
    args = parser.parse_args()
    try:
        study(args.output, args.recipes_only)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
