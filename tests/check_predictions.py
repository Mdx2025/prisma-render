"""Interpreter and scoring controls. Synthetic answers, no model dependency."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "benchmarks/next"))
from observe import Session, changes, ledger, observe, wire
from predictions import MODEL, SHA, constraints, prompt
from usage import actions, checkpoints, schedule, verified


def trial(worker, key, request, source, steps):
    digest = sha256(prompt(source, request, key["method"]).encode()).hexdigest()
    row = dict(key, model=MODEL, model_sha256=SHA, engine="0.3.19", seed=3107, ms=10,
               reason="stop", answer=wire(dict(steps=steps)), input_tokens=100, output_tokens=20,
               prompt_sha256=digest)
    return observe(key, request, source, row, worker, 0)


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("expected rejection")


for key, request, source in schedule():
    language = constraints(key["method"], source, True)
    assert request not in language and "assignment ::= (" in language
    if key["task"] <= 5:
        assert "parts.flacon_cap.height" in language and "flacon_dew47" not in language
        assert ("copy | control | adjust" in language) == (key["method"] == "session")
    if key["task"] == 11:
        assert "parts.box_lock.pos.2" in language and "parts.box_lock.pos.3" not in language
        assert "parts.box_lock.color" not in language and "materials.accent.color" in language
        assert "1.15" not in language and "27.95" not in language

with subprocess.Popen([root/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
    worker = Session(proc)
    examples = {
        3: [dict(finish=dict(part="flacon_cap", name="ink", change=dict(color=[.005]*3)))],
        4: [dict(turn=45)],
        8: [{"set": {"materials.glaze.rough": .85}}],
        9: [dict(reframe=.8)],
        10: [dict(turn=90, show=True), dict(undo=True, show=True)],
        11: [{"set": {"parts.box_body.size.2": {"mul": 1.15}, "parts.box_lock.pos.2": 27.95}}],
        13: [dict(copy=dict(source="box", target="twin", offset=[100, 0, 0]))],
        14: [dict(set={"parts.twin.pos.0": 130}), dict(undo=True)],
        15: [{"set": {"parts.box_body.size.0": 86}}, dict(reopen=True)],
        18: [dict(turn=-35, show=True), dict(turn=35, show=True)],
        19: [{"reject": {"parts.handle.radius": -1}}],
    }
    for key, request, source in schedule():
        if key["trial"]:
            continue
        code = key["task"]
        if code == 1:
            brief = prompt(source, request, key["method"], brief=True)
            assert "flacon_cap" in brief and "flacon_dew47" not in brief and request in brief
            assert len(brief) < len(prompt(source, request, key["method"])) // 2
            steps = [dict(adjust=dict(bottle="flacon", cap_scale=.8))]
            row = trial(worker, key, request, source, steps)
            assert verified(row, checkpoints(1, source, worker)) == (key["method"] == "session")
        if code == 5:
            _, patch, _ = next(actions(5, source, worker))
            examples[code] = [dict(set=patch), dict(turn=45), dict(undo=True)]
        if code == 2:
            # The flat fill is a different length from the smooth original.
            _, patch, _ = next(actions(2, source, worker))
            examples[code] = [dict(set={**patch, "parts.flacon_fill.smooth": 0})]
            rejects(changes, source, {"parts.flacon_fill.profile": [[1, 2], "bad"]})
            rejects(changes, source, {"parts.flacon_fill.smooth": "false"})
        if code in examples:
            row = trial(worker, key, request, source, examples[code])
            assert verified(row, checkpoints(code, source, worker)), (key, row.get("rejected"))
        if code == 19 and key["method"] == "session":
            rejects(changes, source, {"import": "bad"})
            rejects(changes, source, {"parts.handle.radius": {"mul": False}})
            rejects(changes, source, {"materials.accent.color": [1, 2]})
            report = ledger([row], {"session": dict(missed=[], protocol=[])})
            assert report[0]["status"] == "correct" and report[0]["calls"] > 0
            assert not (report[0].keys() & {"steps", "answer", "rejected", "prompt"})
            for bad in [dict(save="../../file"), dict(set={"parts": {}}), dict(undo=True),
                        {"reject": {"parts.handle.radius": -2}}]:
                row = trial(worker, key, request, source, [bad])
                assert row["outcome"] == "failed" and not row["steps"]
                bad_report = ledger([row], {"session": dict(missed=[[19, 0]], protocol=[])})
                assert bad_report[0]["status"] == "invalid"

print("PASS offline observer: bounded operations, readback, previews, reopen and rejection")
