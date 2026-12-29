"""Synthetic grading checks. No model usage, prices or accuracy are being measured."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "benchmarks/next"))
from usage import Session, checkpoints, preview_fingerprints, schedule, score


with subprocess.Popen([root / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
    worker = Session(proc)
    rows, images = [], {}
    for index, (key, _, scene) in enumerate(schedule()):
        interactive = key["task"] in (10, 18)
        if interactive and key["task"] not in images:
            images[key["task"]] = preview_fingerprints(worker, checkpoints(key["task"], scene, worker))
        charge = 60 if key["method"] == "session" else 100
        rows.append(dict(key, model="mock", policy="fixed", budget="same", currency="units",
                         run=str(index), outcome="finished", input_tokens=charge-2, output_tokens=2,
                         cached_tokens=5, cost_micros=100, image_micros=0, elapsed_ms=1, calls=5,
                         max_edit_bytes=120, images=2 if interactive else 0,
                         views=images.get(key["task"], []),
                         steps=checkpoints(key["task"], scene, worker)))

    def change(task, method="session", **values):
        data = deepcopy(rows)
        victim = next(row for row in data if row["method"] == method and row["task"] == task)
        victim.update(values)
        return data, victim

    def reject(bad):
        try:
            score(bad, worker)
        except ValueError:
            return
        raise AssertionError("accepted malformed receipt")

    good = score(rows, worker)
    assert good["target"] and good["attempts"] == 180 and good["reduction"] == .4
    assert good["best"] == ["mcp", "live"]
    missed = score(change(19, outcome="timeout")[0], worker)
    assert missed["totals"]["session"]["tokens_per_success"] == 3600/59
    assert missed["totals"]["session"]["solved"] == 59 and not missed["target"]
    neither = score([dict(row, outcome="failed") for row in rows], worker)
    assert neither["reduction"] is None and not neither["target"]
    assert score(change(1, method="live", input_tokens=99)[0], worker)["best"] == ["mcp"]
    assert not score(change(1, method="mcp", cost_micros=99)[0], worker)["target"]
    assert not score(change(4, max_edit_bytes=2049)[0], worker)["target"]
    assert not score(change(4, images=1)[0], worker)["target"]
    assert not score(change(10, views=["f"*64]*2)[0], worker)["target"]
    assert not score(change(10, views=images[10][::-1])[0], worker)["target"]
    assert not score(change(18, views=["a"*64, "b"*64])[0], worker)["target"]
    extra = score(change(1, outcome="failed", images=1, views=["c"*64])[0], worker)
    assert extra["totals"]["session"]["protocol"] == [[1, 0]]
    for task in (5, 14, 19, 20):
        bad, sent = change(task)
        sent["steps"].pop(0)
        assert not score(bad, worker)["target"]
    bad, sent = change(2)
    sent["steps"][0]["scene"]["parts"]["flacon_fill"]["smooth"] = 0
    assert not score(bad, worker)["target"]
    reject(rows[1:])
    reject(rows[:-1])
    reject(rows + rows[:1])
    for error in [dict(run="0"), dict(budget="extra"), dict(model="other"),
                  dict(cached_tokens=70), dict(cost_micros=-1), dict(input_tokens=True)]:
        reject(change(1, **error)[0])
print("PASS observer scoring, isolated changes, failed runs, ties, costs and incomplete batches")
