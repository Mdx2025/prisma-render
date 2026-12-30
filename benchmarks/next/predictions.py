"""One-shot CPU text inference on Studio edit prompts. No agent or tool access.

This optional control measures what a real model reads and emits when a
client owns state. It is NOT the cost of an autonomous agent's conversation.
Predict first. Only the separate evaluator may run the bounded edit language.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from agents import wire
from usage import schedule
from sessions import editing_brief

MODEL = "Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:q4_k_m"
SHA = "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046"
LIMIT = 240
BASE = """Translate one editing request to JSON {"steps":[...]} only. Use one step per change.
A step is ONE of:
{"set":{"parts.NAME.pos.0":VALUE,"materials.NAME.rough":VALUE}} for existing dotted paths. Array indices start at 0. Use actual numbers or {"add":NUMBER} or {"mul":NUMBER} relative to each old number.
{"turn":DEGREES} to orbit from the original camera. {"reframe":FRACTION} to fit.
{"finish":{"part":"PART","name":"NEW","change":{"color":[R,G,B]}}} to clone a finish.
{"copy":{"source":"PART","target":"NEW","offset":[X,Y,Z]}} to copy a group.
{"undo":true} to undo one change. {"reopen":true} to save then restart.
{"reject":{"parts.NAME.radius":-1}} for an intentional invalid value.
Add "show":true inside any step only if the user asks to see that view.
Use only paths and names in the input. XYZ axes, mm. Y is up. Profiles are [radius,Y] pairs.
"""
BOTTLE = """Also available: {"adjust":{"bottle":"GROUP","cap_scale":FACTOR}} keeps the cap seated;
{"adjust":{"bottle":"GROUP","level_mm":Y}} sets the absolute fill height inside the glass.
"""


def prompt(source, request, method, brief=False):
    # No identifiers, solutions, calls, outputs or other trial examples.
    bottle = any(k.endswith("_cap") for k in source["parts"])
    policy = BASE + (BOTTLE if method == "session" and bottle else "")
    if brief:
        # The same projection is available to every client. No prompt keywords,
        # target indices, selection by task, examples or expected values.
        source = editing_brief(source, {})
        policy += "Partial index: preserve omitted properties and other pages.\n"
    return (f"<|im_start|>system\n{policy}<|im_end|>\n"
            f"<|im_start|>user\n{wire(source)}\n{request}<|im_end|>\n<|im_start|>assistant\n")


def constraints(method, source, catalog=False):
    """Constrain only the syntax and tool availability in the frozen prompt."""
    base = Path(__file__).with_name("edits.gbnf").read_text(encoding="utf-8")
    if method == "session" and any(k.endswith("_cap") for k in source["parts"]):
        base = base.replace("copy | control", "copy | control | adjust")
    if catalog:
        from catalog import restrict

        return restrict(base, editing_brief(source, {}))
    return base


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("weights", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--brief", action="store_true", help="use the first page of editing context in all three arms")
    p.add_argument("--structured", action="store_true", help="constrain edit syntax rather than JSON only")
    p.add_argument("--catalog", action="store_true", help="restrict paths to the same scene page for every arm")
    p.add_argument("--first", type=int, default=0, help="zero-based starting row for resuming a capture")
    p.add_argument("--end", type=int, default=180, help="stop before this row")
    args = p.parse_args()
    if args.catalog and not (args.structured and args.brief):
        p.error("--catalog requires --structured --brief")
    if not 0 <= args.first < args.end <= 180:
        p.error("expected a nonempty subset of 0..179")
    h = sha256()
    with args.weights.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    if h.hexdigest() != SHA:
        raise ValueError("wrong model file")
    import llama_cpp as lib
    if lib.__version__ != "0.3.19":
        raise ValueError("use llama-cpp-python 0.3.19")
    model = lib.Llama(model_path=str(args.weights), n_gpu_layers=0, n_ctx=8192,
                      n_threads=5, n_threads_batch=5, n_batch=512, verbose=False)
    with args.out.open("x") as f:
        for i, (key, request, source) in enumerate(schedule()):
            if not args.first <= i < args.end:
                continue
            text = prompt(source, request, key["method"], args.brief)
            # Do not let KV or prefix caching give the later arm an advantage.
            model.reset()
            model._ctx.kv_cache_clear()
            rules = (constraints(key["method"], source, args.catalog) if args.structured
                     else lib.llama_grammar.JSON_GBNF)
            grammar = lib.LlamaGrammar.from_string(rules, verbose=False)
            seed = 3107 + key["trial"]
            start = perf_counter()
            result = model(text, max_tokens=LIMIT, seed=seed, temperature=.2, top_p=.9,
                           grammar=grammar, stop=["<|im_end|>"])
            elapsed = round((perf_counter()-start)*1000)
            choice = result["choices"][0]
            row = dict(key, model=MODEL, model_sha256=SHA, seed=seed, engine=lib.__version__,
                       prompt_sha256=sha256(text.encode()).hexdigest(),
                       input_tokens=result["usage"]["prompt_tokens"],
                       output_tokens=result["usage"]["completion_tokens"],
                       ms=elapsed, reason=choice["finish_reason"], answer=choice["text"])
            if args.structured:
                row["grammar_sha256"] = sha256(rules.encode()).hexdigest()
            if args.catalog:
                row["catalog"] = True
            if args.brief:
                row["brief"] = True
            f.write(json.dumps(row, separators=(",", ":"), allow_nan=False)+"\n")
            f.flush()
            print(i+1, row["input_tokens"], row["output_tokens"], elapsed, row["reason"], flush=True)


if __name__ == "__main__":
    main()
