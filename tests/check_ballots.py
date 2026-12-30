"""Protocol logic only. Temporary colour chips are not human votes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/"studio"), str(root/"benchmarks/next")]
from export import png
from materials import FILES, LIGHTS, PRODUCTS, REVIEWERS, prepare, tally


def blocked(function, *args):
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError("bad input accepted")


with TemporaryDirectory() as work:
    inputs, output = Path(work)/"in", Path(work)/"out"
    for i in PRODUCTS:
        for j, light in enumerate(LIGHTS):
            folder = inputs/str(i)/light
            folder.mkdir(parents=True)
            for k, name in enumerate(FILES):
                code = min(k, 1) if i == PRODUCTS[0] else k  # indistinguishable candidates
                (folder/(name+".png")).write_bytes(png(1, bytes((i, j, code))))
    prepare(inputs, output)
    keys = json.loads((output/"private.json").read_text())
    files = [output/judge/"votes.json" for judge in REVIEWERS]
    docs = [json.loads(path.read_bytes()) for path in files]

    for path, doc in zip(files, docs):
        html = path.with_name("index.html").read_text(encoding="utf-8")
        assert doc["ballot"] in html and "{{BALLOT}}" not in html
        assert "private.json" not in html and "proposed" not in html
    assert docs[0]["ballot"] != docs[1]["ballot"]

    def record():
        for doc, path in zip(docs, files):
            path.write_text(json.dumps(doc))

    for judge, doc in zip(REVIEWERS, docs):
        doc["reviewer"] = "same"
        assert len(doc["votes"]) == 24
        for answer, row in zip(keys[judge], doc["votes"]):
            assert set(row) == {"slot", "choice"} and row["choice"] is None
            row["choice"] = answer["proposed"]
    record()
    blocked(tally, output)
    docs[1]["reviewer"] = "another"
    record()
    assert tally(output)["preferred"] == 11  # identical candidates never win
    for path, doc in zip(files, reversed(docs)):
        path.write_text(json.dumps(doc))
    blocked(tally, output)
    record()
    a, b = [next(i for i, row in enumerate(keys["two"]) if row["item"] == product)
            for product in PRODUCTS[1:3]]
    second = docs[1]["votes"]
    second[a]["choice"] = None
    record()
    blocked(tally, output)
    second[a]["choice"] = "tie"
    record()
    assert tally(output)["preferred"] == 10 and tally(output)["passed"]
    second[b]["choice"] = "A" if second[b]["choice"] == "B" else "B"
    record()
    assert tally(output)["preferred"] == 9 and not tally(output)["passed"]
    (output/"one"/"01"/"control.png").write_bytes(png(1, bytes([254, 0, 0])))
    blocked(tally, output)
    control = inputs/str(PRODUCTS[0])
    (control/"second"/"photo.png").write_bytes((control/"first"/"photo.png").read_bytes())
    blocked(prepare, inputs, Path(work)/"repeated")
print("PASS material ballot protocol: four choices per product, ties, integrity and missing controls")
