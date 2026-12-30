"""Export blinded editing tasks or grade observer receipts. No API calls."""

import argparse
from fractions import Fraction
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from agents import METHODS, ROOT, Session, actions, edit, fixture, same, wire
from model import parse, require

PROMPTS = [
    "Shorten the cap by 20% around its bottom plane.",
    "Raise the fill by 5 mm inside the glass, keeping a 0.2 mm gap and flat liquid surface.",
    "Make only the cap black: color [.005,.005,.005] on a new finish named ink.",
    "Orbit the camera +45 degrees at constant radius.",
    "Shorten the cap by 10% from its base; orbit +45 degrees; undo only the orbit.",
    "Widen the vase mouth by 10%, preserving rim thickness and base.",
    "Lengthen the straight neck upward by 12 mm, preserving the radii and lip.",
    "Make the glaze matte: roughness 0.85.",
    "Reframe for 80% occupancy using Studio's both-views fit.",
    "Show the +90 degree side view; return to the original view and show it.",
    "Increase the box depth by 15% without changing width; keep the lock flush.",
    "Recolour only the lock to [.02,.2,.35].",
    "Duplicate box 100 mm to the right as twin with twin_body and twin_lock.",
    "Move twin 30 mm to the right; undo.",
    "Set box_body width to 86 mm; save the model and reopen it.",
    "Rotate the mug by +90 degrees about Y, including the handle.",
    "Switch only the handle finish to glaze.",
    "Show the camera at -35 and then +35 degrees from the original. Keep the latter.",
    "Submit -1 mm as handle radius and confirm rejection without mutation.",
    "Set accent roughness to .42; reopen the saved document in a fresh process after interruption.",
]


def schedule():
    for task, prompt in enumerate(PROMPTS, 1):
        scene = fixture(task)
        source = sha256(wire(scene).encode()).hexdigest()
        for trial in range(3):
            for j in range(3):
                method = METHODS[(task + trial + j) % 3]
                yield dict(task=task, trial=trial, method=method, source=source), prompt, scene


def paired(rows):
    """Equivalent to zip(..., strict=True) on supported Python 3.9+."""
    absent = object()
    for stimulus, observation in zip_longest(schedule(), rows, fillvalue=absent):
        require(stimulus is not absent and observation is not absent, "incomplete or oversized batch")
        yield stimulus, observation


def checkpoints(task, scene, worker):
    expected = []
    for cmd, patch, invalid in actions(task, scene, worker):
        if patch and not invalid:
            scene = edit(scene, patch)
        event = "reject" if invalid else "change"
        if cmd["op"] in ("undo", "reopen"):
            event = cmd["op"]
        expected.append(dict(event=event, scene=scene))
    return expected


def preview_fingerprints(worker, steps):
    # Render from the frozen answers, never from untrusted trial documents.
    with TemporaryDirectory() as tmp:
        digests = []
        for i, step in enumerate(steps):
            out = Path(tmp) / f"expected{i}.png"
            worker.update(step["scene"])
            worker.action(dict(preview=dict(width=32, spp=2, workers=2, out=str(out))))
            digests.append(sha256(out.read_bytes()).hexdigest())
        require(len(set(digests)) == 2, "camera controls must differ")
        return digests


def verified(row, expected):
    if row["outcome"] != "finished" or not row["calls"]:
        return False
    steps = row["steps"]
    if len(steps) != len(expected):
        return False
    for actual, wanted in zip(steps, expected):
        if not isinstance(actual, dict) or not same(wanted, actual):
            return False
    views = row["views"]
    need = 2 if row["task"] in (10, 18) else 0
    return (len(views) == need and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                                       for v in views) and len(set(views)) == need
            and row["images"] >= need)


COUNTS = ("input_tokens", "cached_tokens", "output_tokens", "cost_micros", "image_micros",
          "images", "calls", "elapsed_ms", "max_edit_bytes")


def score(rows, worker):
    """Count failed attempts in costs; never infer zero usage for missing records."""
    ids = set()
    spec = None
    targets, previews = {}, {}
    totals = {name: dict(**dict.fromkeys(COUNTS, 0), solved=0, missed=[], protocol=[]) for name in METHODS}
    for (key, _, scene), row in paired(rows):
        require(isinstance(row, dict) and all(type(row[k]) is type(v) and row[k] == v for k, v in key.items()),
                "unexpected task, scene, repetition or client order")
        require(isinstance(row["run"], str) and row["run"].strip() and row["run"] not in ids,
                "missing or repeated run identifier")
        ids.add(row["run"])
        config = [row[k] for k in ("model", "policy", "budget", "currency")]
        require(all(isinstance(v, str) and v.strip() for v in config) and spec in (None, config),
                "model, permissions, budget and currency must match")
        spec = config
        require(all(type(row[k]) is int and row[k] >= 0 for k in COUNTS)
                and row["cached_tokens"] <= row["input_tokens"]
                and row["image_micros"] <= row["cost_micros"]
                and row["input_tokens"] > 0 and row["elapsed_ms"] > 0,
                "expected measured nonnegative counters, including billed failures")
        require(row["outcome"] in ("finished", "failed", "timeout")
                and isinstance(row["steps"], list) and isinstance(row["views"], list), "bad run receipt")
        client, i = row["method"], row["task"]
        target = totals[client]
        for k in COUNTS:
            if k == "max_edit_bytes":
                target[k] = max(target[k], row[k])
            else:
                target[k] += row[k]
        if i not in targets:
            targets[i] = checkpoints(i, scene, worker)
            previews[i] = preview_fingerprints(worker, targets[i]) if i in (10, 18) else []
        success = verified(row, targets[i]) and row["views"] == previews[i]
        if success:
            target["solved"] += 1
        else:
            target["missed"].append([i, row["trial"]])
        unexpected = row["images"] != len(row["views"]) or row["images"] > len(previews[i])
        if client == "session" and (unexpected or row["max_edit_bytes"] > 2048
                                    or (success and not row["max_edit_bytes"])):
            target["protocol"].append([i, row["trial"]])
    rates = {}
    for name, stats in totals.items():
        if stats["solved"]:
            rates[name] = Fraction(stats["input_tokens"] + stats["output_tokens"], stats["solved"])
        stats["tokens_per_success"] = float(rates[name]) if name in rates else None
    report = dict(attempts=len(ids), totals=totals, best=[], reduction=None, target=False)
    if "session" not in rates or not any(m in rates for m in ("mcp", "live")):
        return report
    best = min(rates[m] for m in ("mcp", "live") if m in rates)
    winners = [m for m in ("mcp", "live") if rates.get(m) == best]
    gain = 1 - rates["session"]/best
    candidate = totals["session"]
    passed = (gain >= Fraction(2, 5) and not candidate["protocol"]
              and all(candidate["solved"] >= totals[m]["solved"]
                      and candidate["cost_micros"] <= totals[m]["cost_micros"] for m in winners))
    return dict(report, best=winners, reduction=float(gain), target=passed)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_mutually_exclusive_group(required=True)
    cmd.add_argument("--prepare", type=Path)
    cmd.add_argument("--score", type=Path)
    args = p.parse_args()
    if args.prepare:
        with args.prepare.open("x") as output:
            for key, prompt, scene in schedule():
                print(wire(dict(key, prompt=prompt, scene=scene)), file=output)
        return
    with args.score.open("rb") as receipts, subprocess.Popen(
            [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        result = score((parse(line) for line in receipts), Session(proc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
