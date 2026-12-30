"""Tiny original renders exercise split and joined quality reports and negative controls."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks/next"
sys.path.insert(0, str(BENCH))
from receipts import brief, capture_indices
from schedule import read_take
from sequence import controls as cpu_blocks, score
from assess import channel_errors, check_holdout, document, fitting, lines, matched_take, original_frames, square_hashes
from cohorts import RESERVED, FOLLOWUP
from budgets import compare_glass
from takes import exclusive_end
from animation import frame_count


def shoot(folder, *modes, start=24, count=2):
    subprocess.run([sys.executable, BENCH / "takes.py", "--out", folder, "--cases", "perfume",
                    "--modes", *modes, "--no-history", "--edge-samples", "32", "--noise", ".16",
                    "--width", "48", "--height", "32", "--frames", str(count), "--workers", "2",
                    "--first", str(start)], check=True)
    return folder / "perfume.json"


def reject(root, data, controls):
    try:
        brief(root, deepcopy(data), controls)
    except ValueError:
        return
    raise AssertionError("accepted an invalid camera, seed, budget or receipt")


def rejected(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("accepted an altered benchmark observation")


assert original_frames() == ["Bloom", "Field", "Lens", "Tide", "Wish"]
study = document("square-pixels")
hosts = [square_hashes(name, lines(name)) for name in ("square-release", "square-alternate")]
assert channel_errors(study, *hosts) == 85
rejected(channel_errors, study, *reversed(hosts))
study["cases"]["Lens"]["absolute_channel_errors"]["0"] += 1
rejected(channel_errors, study, *hosts)
altered = lines("square-release")
jobs = altered[0]["parameters"]["job"]
jobs[0][1] = jobs[-1][1]
rejected(square_hashes, "square-release", altered)
for change in (dict(sha256="0"*64), dict(tag="candidate")):
    altered = lines("square-release")
    next(r for r in altered if r["event"] == "frame" and r["tag"] == "base").update(change)
    rejected(square_hashes, "square-release", altered)


pilot = document("bottles")
assert fitting(pilot) == dict(synthetic=2, photos=2, pilot=True)
for case, replacement in (
    ("Grappa_Tradizione_Nonino_41_deg", dict(boundaries_pass=True)),
    ("Homemade_limoncello", dict(boundary_errors=[0]*4)),
    ("YlangYlangEssentialOil", dict(input_sha256="1"*64)),
    ("flask", dict(shape_pass=False)),
):
    tampered = deepcopy(pilot)
    tampered[case].update(replacement)
    rejected(fitting, tampered)

for case, extra, ids, count in (("holdout", "assisted", RESERVED, 12),
                                ("followup", "followup-side", FOLLOWUP, 11)):
    singles, assisted = document(case), document(extra)
    check_holdout(singles, assisted, ids, count)
    bad = deepcopy(singles)
    bad["results"][0]["iou"]["45"] = 0
    rejected(check_holdout, bad, assisted, ids, count)
    bad = deepcopy(singles)
    bad["material_votes"] = 12
    rejected(check_holdout, bad, assisted, ids, count)
    bad = deepcopy(assisted)
    bad["boxes"][0]["edits"].clear()
    rejected(check_holdout, singles, bad, ids, count)
print("PASS photograph identity, boundaries, editing cohorts and assisted controls")


for first_frame in range(48):
    for count in range(1, 49-first_frame):
        assert frame_count(first_frame/24, exclusive_end(first_frame, count), 24.) == count


for scene in ("field", "perfume"):
    recorded = document("sequence-" + scene)
    summary = matched_take(scene, recorded)
    assert summary["transitions"] == 47 and len(summary["missed_parity"]) == 48 - recorded["parity_frames"]
    for change in (
        lambda r: r["blocks"].pop(),
        lambda r: r["rows"][4]["gpu"].pop("residual_change"),
        lambda r: r["rows"][9]["images"].update(gpu="0"*64),
        lambda r: r["rows"][7]["samples_taken"].update(gpu=0),
        lambda r: r["rows"][8]["fixed"].update(within_two=1.1),
        lambda r: r["rows"][9]["gpu"].update(peak=0),
        lambda r: r["quality"]["fixed"]["edge_mae"].update(p95=0),
        lambda r: r["rows"][5]["parity"].update(passed=not r["rows"][5]["parity"]["passed"]),
    ):
        altered = deepcopy(recorded)
        change(altered)
        try:
            matched_take(scene, altered)
        except ValueError:
            continue
        raise AssertionError("accepted a broken full-take receipt")


assert list(capture_indices(24, 4, 0, 48, False)) == [24, 25, 26, 27]
assert list(capture_indices(24, 4, 24, 4, True)) == [0, 1, 2, 3]
for bad_range in ((24, 4, 0, 48, True), (1, 4, 2, 8, False), (4, 6, 2, 7, False),
                  (0, 0, 0, 48, False), (47, 2, 0, 49, False), (0., 4, 0, 48, False)):
    try:
        capture_indices(*bad_range)
    except ValueError:
        continue
    raise AssertionError("accepted a history gap or incomplete capture")

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    middle = json.loads(shoot(root / "middle", "fixed", start=16, count=4).read_bytes())
    assert [round(ev["time"]*24) for ev in middle["takes"][0]["frames"]] == [16, 17, 18, 19]
    vertex = root/"vertex"
    subprocess.run([sys.executable, BENCH/"takes.py", "--out", vertex, "--cases", "field",
                    "--modes", "reference", "fixed", "vertex", "--width", "48", "--height", "27",
                    "--frames", "3", "--workers", "2", "--spp", "12", "--ref-spp", "16"], check=True)
    data = json.loads((vertex/"field.json").read_bytes())
    tested = brief(vertex, deepcopy(data))["takes"][-1]
    assert tested["mode"] == "vertex" and tested["history"]["mapped_pixels"] > 0
    data["takes"][-1]["spp"] += 2
    reject(vertex, data, None)
    data["takes"][-1]["spp"] -= 2
    data["takes"][-1]["history"]["mapped_pixels"] = 3*48*27
    reject(vertex, data, None)
    # Only inspect real archives. No software adapter or mock time enters
    # this check. Wrong method, scene and unrelated clock must fail.
    archive = BENCH / "results" / "t4-48-field-overlap"
    (root / "evidence.json").write_bytes(archive.with_suffix(".json").read_bytes())
    elapsed = json.loads(archive.with_name(archive.name + "-time.json").read_bytes())
    def read_rejected(scene="field", overlap=True, **changes):
        (root / "elapsed.json").write_text(json.dumps(dict(elapsed, **changes)))
        try:
            read_take(root, scene, overlap)
        except ValueError:
            return
        raise AssertionError("invalid schedule comparison")
    (root / "elapsed.json").write_text(json.dumps(elapsed))
    identity, run = read_take(root, "field", True)
    assert len(identity["hashes"]) == len(run["total_ms"]) == 48
    for budget in ((.15, 32), (.16, 64)):
        try:
            read_take(root, "field", True, *budget)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted different adaptive budgets")
    read_rejected(cold_s=0)
    read_rejected(width=1080)
    read_rejected(scene="perfume")
    read_rejected(overlap=False)
    read_rejected(report_sha256="a" * 64)
    read_rejected(launch_to_last_png=.01)
    read_rejected(at_most_10=0)

    # The two seed pools must reproduce both native shutter outputs at
    # the first budget. The next budget reuses those seeds once each.
    subprocess.run([sys.executable, BENCH / "convergence.py", root / "linear", "--case", "perfume",
                    "--passes", "4", "--no-history", "--noise", ".16", "--edge-samples", "32",
                    "--width", "48", "--height", "32", "--frames", "2", "--workers", "2"], check=True)
    proof = json.loads((root/"linear/convergence.json").read_bytes())
    one, pooled = proof["comparisons"]
    assert one["spp"] == 256 and pooled["spp"] == 1024
    assert len(set(pooled["first_seeds"]+pooled["second_seeds"])) == 8
    assert one["first_pngs"] != pooled["first_pngs"]
    controls = shoot(root / "controls", "reference", "repeat")
    take = shoot(root / "candidate", "fixed", "adaptive")
    joined = shoot(root / "together", "fixed", "adaptive", "reference", "repeat")
    doc = json.loads(take.read_bytes())
    comparison = compare_glass(controls, [take])
    assert [t["mode"] for t in comparison["takes"]] == ["reference", "repeat", "fixed", "adaptive"]
    for inputs in ([], [take, take], [joined]):
        try:
            compare_glass(controls, inputs)
        except ValueError:
            continue
        raise AssertionError("invalid budget comparison accepted")
    split = brief(take.parent, deepcopy(doc), controls)
    assert comparison["takes"][-1]["quality"] == split["takes"][1]["quality"]
    assert comparison["takes"][-1]["within_5_percent"] == split["takes"][1]["within_5_percent"]
    together = brief(joined.parent, json.loads(joined.read_bytes()))
    assert [proof["fixed"]["pngs"], proof["adaptive"]["pngs"], one["first_pngs"], one["second_pngs"]] == [
        r["pngs"] for r in together["takes"]]
    for index, key in ((0, "fixed"), (1, "adaptive"), (3, "repeat")):
        assert one[key] == together["takes"][index]["quality"]
    assert split["takes"][1]["within_5_percent"] == together["takes"][1]["within_5_percent"]
    for a, b in zip(split["takes"], together["takes"]):
        assert a["mode"] == b["mode"] and a["pngs"] == b["pngs"]
        assert a.get("quality") == b.get("quality")
    for k, v in (("width", 64), ("first", 0), ("worker_sha256", "wrong"), ("shutter", .8)):
        reject(take.parent, dict(doc, **{k: v}), controls)
    for k, v in (("spp", 16), ("temporal", True), ("device", "gpu")):
        bad = deepcopy(doc)
        bad["takes"][0][k] = v
        reject(take.parent, bad, controls)
    bad = deepcopy(doc)
    bad["takes"][0]["frames"][1]["sha256"] = "0" * 64
    reject(take.parent, bad, controls)
    # The transition at 25 -> 26 is between two processes. Score that change
    # too, and compare against four frames captured without a restart.
    modes = ("fixed", "adaptive", "reference")
    full = shoot(root / "uncut", *modes, count=4)
    tail = shoot(root / "tail", *modes, start=26)
    settings = dict(case="perfume", first=24, frames=4, width=48, height=32,
                    fps=24, shutter=.42, slices=2, worker=doc["worker_sha256"], noise=.16, edge_samples=32)
    def load(paths, request=settings):
        return cpu_blocks(paths, request)[0]
    rows, scores = score(load([tail, controls, take]), settings)
    assert (rows, scores) == score(load([full]), settings)
    assert [r["frame"] for r in rows] == [24, 25, 26, 27]
    assert all(("residual_change" in r["adaptive"]) == (r["frame"] > 24) for r in rows)
    original = json.loads(full.read_bytes())
    bad = deepcopy(original)
    bad["takes"][1]["frames"][0]["samples_taken"] += 1000
    full.write_text(json.dumps(bad))
    try:
        load([full])
    except ValueError:
        pass
    else:
        raise AssertionError("accepted a changed adaptive sample count")
    full.write_text(json.dumps(original))
    for base in original["takes"][:2]:
        measured = dict(scores[base["mode"]])
        measured.pop("within_5_percent", None)
        measured["peak_rmse_frame"] -= 24
        assert measured == base["quality"]
    for files, req in (([tail, take], settings), ([tail, full], settings),
                       ([joined, tail], dict(settings, noise=.13)),
                       ([full], dict(settings, worker="wrong")), ([tail], settings)):
        try:
            load(files, req)
        except ValueError:
            continue
        raise AssertionError("accepted overlapping, incomplete or mismatched sequence")
    print("PASS 4 frames: uncut = disjoint, including the middle transition")
    ref = json.loads(controls.read_bytes())
    ref["takes"][1]["seed"] = 229
    controls.write_text(json.dumps(ref))
    reject(take.parent, doc, controls)
    print("PASS independent seeds, same-frame scoring, split controls, receipt integrity")
