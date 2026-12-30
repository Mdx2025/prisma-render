"""Replay bounded, offline edit predictions with the real Studio transports.

Only the observer sees the rubric. Every readback is from the relevant live
document or from the stateless client's local copy after a successful call.
No model string is used as a path, program, shell argument or MCP tool name.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from agents import Client, ROOT, Session, frame, rotated, wire
from model import fields, number, parse, require
from predictions import LIMIT, MODEL, SHA, constraints, prompt
from sessions import duplicate, finish, lookup
from usage import paired, score


def scalar(value, old):
    if isinstance(value, dict):
        fields(value, "", "add mul")
        require(len(value) == 1, "expected one arithmetic operator")
        if "add" in value:
            return number(old) + number(value["add"])
        return number(old) * number(value["mul"])
    if isinstance(old, list):
        require(isinstance(value, list) and len(value) == len(old), "wrong dimension")
        return [scalar(v, o) for v, o in zip(value, old)]
    return number(value)


def changes(scene, values):
    """Permit existing numeric dimensions, hues and material selections only."""
    require(isinstance(values, dict) and 1 <= len(values) <= 32, "invalid edit count")
    out = {}
    for k, v in values.items():
        require(isinstance(k, str) and re.fullmatch(
            r"(parts\.\w+\.(pos|size|height|rot|radius|profile|smooth|material)|materials\.\w+\.(rough|color))"
            r"(\.[0-9]{1,3}){0,2}", k), "unsupported path")
        old = lookup(scene, k)
        if k.endswith(".material"):
            require(isinstance(v, str) and v in scene["materials"], "unknown material")
            out[k] = v
        elif k.endswith(".smooth"):
            require(type(old) is bool and (type(v) is bool or type(v) is int and v in (0, 1)),
                    "expected boolean smoothing flag")
            out[k] = bool(v)
        elif k.endswith(".profile"):
            # A flat fill can have fewer knots than the initial meniscus.
            # Allow every client to replace a whole small numeric profile.
            require(isinstance(v, list) and 2 <= len(v) <= 32, "bad profile size")
            out[k] = []
            for point in v:
                require(isinstance(point, list) and len(point) == 2, "expected radius and height")
                out[k].append([number(a) for a in point])
        else:
            out[k] = scalar(v, old)
    return out


def instruction(item, method, scene, source, stack, worker):
    fields(item, "", "set turn reframe adjust copy finish undo reopen reject show")
    require(type(item.get("show", False)) is bool, "expected view flag")
    keys = item.keys() - {"show"}
    require(len(keys) == 1, "expected one operation")
    op, = keys
    value = item[op]
    if op in ("undo", "reopen"):
        require(value is True, "expected true")
        if op == "reopen":
            return dict(op=op), {}, op
        require(stack, "empty undo stack")
        previous = stack[-1]
        patch = {k: v for k, v in previous.items() if scene[k] != v}
        return dict(op=op), patch, op
    if op == "turn":
        deg = number(value, -360, 360)
        patch = {"camera.eye": rotated(source, deg)}
        return dict(op="edit", set=patch), patch, "change"
    if op == "reframe":
        occupancy = number(value, .1, .95)
        worker.update(scene)
        camera = frame(worker, both_views=True, occupancy=occupancy)["camera"]
        return dict(op="reframe", occupancy=occupancy), {"camera": camera}, "change"
    if op == "adjust":
        require(method == "session", "not a session")
        fields(value, "bottle", "level_mm cap_scale")
        return dict(op="edit", adjust=value), {}, "change"
    if op in ("copy", "finish"):
        if op == "finish":
            fields(value, "part name change")
            fields(value["change"], "", "color rough")
            for k, v in value["change"].items():
                scalar(v, [0]*3 if k == "color" else 0)
        updated = (duplicate if op == "copy" else finish)(scene, value)
        patch = {k: updated[k] for k in updated if updated[k] != scene[k]}
        return dict(op="edit", **{op: value}), patch, "change"
    patch = changes(scene, value)
    if op == "reject":
        require(patch == {"parts.handle.radius": -1}, "not the prescribed rejection control")
    return dict(op="edit", set=patch), patch, "reject" if op == "reject" else "change"


def run(client, worker, source, prediction, row):
    client.open(source)
    require(prediction["reason"] == "stop", "generation truncated")
    reply = parse(prediction["answer"], limit=32768)
    fields(reply, "steps")
    steps = reply["steps"]
    require(isinstance(steps, list) and 1 <= len(steps) <= 6, "bad action count")
    stack, current = [], source
    for item in steps:
        cmd, patch, event = instruction(item, client.method, current, source, stack, worker)
        client.act(cmd, patch, event == "reject")
        if event != "reopen":
            row["max_edit_bytes"] = max(row["max_edit_bytes"], client.size)
        if item.get("show"):
            client.show()
        state = client.snapshot(False)
        if event == "change":
            stack.append(current)
        if event == "undo":
            stack.pop()
        if event == "reopen":
            stack.clear()
        current = state
        row["steps"].append(dict(event=event, scene=current))
    row["outcome"] = "finished"


def observe(key, request, scene, result, worker, index):
    brief = result.get("brief", False)
    require(type(brief) is bool, "bad input selection")
    require(all(result[k] == v for k, v in key.items()) and result["model"] == MODEL
            and result["model_sha256"] == SHA and result["engine"] == "0.3.19"
            and result["seed"] == 3107 + key["trial"] and 0 < result["ms"]
            and 0 < result["output_tokens"] <= LIMIT and result["input_tokens"] > 0
            and result["prompt_sha256"] == sha256(prompt(scene, request, key["method"], brief).encode()).hexdigest(),
            "wrong stimulus, model, budget or trial")
    policy = "fixed client, offline numeric edits only" + (" (editing brief)" if brief else "")
    catalog = result.get("catalog", False)
    require(type(catalog) is bool and (not catalog or brief and "grammar_sha256" in result),
            "catalog requires the same constrained editing brief")
    if "grammar_sha256" in result:
        require(result["grammar_sha256"] == sha256(constraints(key["method"], scene, catalog).encode()).hexdigest(),
                "wrong editing grammar")
        policy += " (constrained syntax)" + (" (scene catalog)" if catalog else "")
    row = dict(key, run="cpu-%03d" % index, model=MODEL, budget=f"one prediction, {LIMIT} output tokens",
               policy=policy, currency="USD", cost_micros=0, image_micros=0,
               input_tokens=result["input_tokens"], output_tokens=result["output_tokens"], cached_tokens=0,
               outcome="failed", calls=0, images=0, max_edit_bytes=0, steps=[], requested_views=[],
               request_bytes=0, reply_bytes=0, loaded_file_bytes=0, image_chars=0, image_file_bytes=0)
    row["truncated"] = result["reason"] == "length"
    row["prompt_sha256"] = result["prompt_sha256"]
    started = perf_counter()
    with TemporaryDirectory() as tmp:
        client = Client(key["method"], Path(tmp), row, None)
        try:
            run(client, worker, scene, result, row)
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError) as error:
            row["rejected"] = type(error).__name__ + ": " + str(error)[:150]
        finally:
            client.close()
    row["views"] = row.pop("requested_views")
    row["elapsed_ms"] = result["ms"] + round((perf_counter()-started)*1000)
    return row


def ledger(rows, totals):
    """Publish observations without prompts, model answers or scene documents."""
    entries = []
    for row in rows:
        identity = [row["task"], row["trial"]]
        method = totals[row["method"]]
        correct = identity not in method["missed"]
        status = ("correct" if correct else
                  "length" if row["truncated"] else
                  "invalid" if row["outcome"] != "finished" else "mismatch")
        entry = {k: row[k] for k in ("task", "trial", "method", "prompt_sha256",
                                    "input_tokens", "output_tokens", "calls", "images",
                                    "max_edit_bytes", "elapsed_ms")}
        entry.update(status=status, protocol_error=identity in method["protocol"])
        entries.append(entry)
    return entries


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("predictions", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    raw = args.predictions.read_bytes()
    results = (parse(line, limit=65536) for line in raw.splitlines())
    with subprocess.Popen([ROOT/"build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        worker = Session(proc)
        with (args.out/"observations.jsonl").open("x") as stream:
            rows = []
            for i, ((key, request, scene), result) in enumerate(paired(results)):
                row = observe(key, request, scene, result, worker, i)
                rows.append(row)
                stream.write(wire(row)+"\n")
        graded = score(rows, worker)
    graded["runs"] = ledger(rows, graded["totals"])
    graded["structured"] = "grammar_sha256" in result
    if result.get("catalog"):
        graded["catalog"] = True
    graded.update(projection="brief" if result.get("brief") else "full",
                  model=MODEL, model_sha256=SHA, predictions_sha256=sha256(raw).hexdigest(),
                  worker_sha256=sha256((ROOT/"build/studio").read_bytes()).hexdigest(),
                  charge="Incremental API fees only: local inference, no service calls or image input.",
                  scope="Single prediction per prompt. Client held the scenes. No conversational tool turns.")
    (args.out/"summary.json").write_text(json.dumps(graded, separators=(",", ":"), allow_nan=False)+"\n")
    for method, s in graded["totals"].items():
        print(method, s["solved"], s["input_tokens"], s["output_tokens"], s["tokens_per_success"])
    print("fraction saved", graded["reduction"], "target", graded["target"])


if __name__ == "__main__":
    main()
