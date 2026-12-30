"""Prepare two independent, concealed material ballots or tally all 48 votes.

The operator, not the tool, must verify control photo provenance, reviewers'
independence and identical camera, exposure and geometry. Never include the
private key when giving a reviewer their own directory.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from random import SystemRandom
import struct


# Use the same product identifiers as the first holdout. One complete set
# counts; never rank by the number of individual preferences.
PRODUCTS = (5, 24, 61, 92, 1, 31, 54, 79, 16, 43, 59, 81)
LIGHTS = ("first", "second")
REVIEWERS = ("one", "two")
FILES = ("photo", "existing", "parts")
SLOTS = ("control", "A", "B")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def entry(folder, path):
    raw = (folder / (path + ".png")).read_bytes()
    require(raw[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and len(raw) >= 33
            and raw[24:29] == b"\x08\x02\0\0\0" and raw.endswith(b"IEND\xaeB\x60\x82"),
            "supply non-interlaced RGB8 PNGs")
    size = struct.unpack(">II", raw[16:24])
    require(min(size) > 0, "empty image")
    return raw, size, sha256(raw).hexdigest()


def save(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")


def ballot_id(answers):
    # Binds the returned ballot to its own randomized picture order.
    order = "".join(h for row in answers for h in row["hashes"])
    return sha256(order.encode("ascii")).hexdigest()


def prepare(source, out):
    """Input: PRODUCT/{first,second}/{photo,existing,parts}.png."""
    out.mkdir(parents=True, exist_ok=False)
    rand = SystemRandom()
    pairs = [(i, light) for i in PRODUCTS for light in LIGHTS]
    images = {}
    photos = set()
    for i, light in pairs:
        group = [entry(source / str(i) / light, name) for name in FILES]
        require(len({img[1] for img in group}) == 1, "inconsistent image dimensions")
        require(group[0][2] not in photos and group[0][2] not in {v[2] for v in group[1:]},
                "reused reference or reference used as a candidate")
        photos.add(group[0][2])
        images[i, light] = [v[2] for v in group]

    keys = {}
    for judge in REVIEWERS:
        folder = out / judge
        folder.mkdir()
        rand.shuffle(pairs)
        keys[judge] = []
        slips = []
        for number, (i, light) in enumerate(pairs, 1):
            slot = f"{number:02d}"
            path = folder / slot
            path.mkdir()
            flip = rand.getrandbits(1)
            order = (0, 2, 1) if flip else (0, 1, 2)
            hashes = []
            for name, n in zip(SLOTS, order):
                data, _, digest = entry(source / str(i) / light, FILES[n])
                require(digest == images[i, light][n], "changed input")
                (path / (name + ".png")).write_bytes(data)
                hashes.append(digest)
            keys[judge].append(dict(slot=slot, item=i, light=light, proposed="A" if flip else "B",
                                    identical=hashes[1] == hashes[2], hashes=hashes))
            slips.append(dict(slot=slot, choice=None))
        code = ballot_id(keys[judge])
        template = Path(__file__).with_name("ballot.html").read_text(encoding="utf-8")
        (folder / "index.html").write_text(template.replace("{{BALLOT}}", code), encoding="utf-8")
        save(folder / "votes.json", dict(ballot=code, reviewer=None, votes=slips))
    save(out / "private.json", keys)


def tally(out):
    key = json.loads((out / "private.json").read_bytes())
    people, records = set(), {i: [] for i in PRODUCTS}
    expected = {(i, light) for i in PRODUCTS for light in LIGHTS}
    controls = {}
    for judge in REVIEWERS:
        folder = out / judge
        ballot = json.loads((folder / "votes.json").read_bytes())
        require(ballot.get("ballot") == ballot_id(key[judge]), "ballot belongs to another image order")
        label = ballot["reviewer"]
        require(isinstance(label, str) and label.strip() and label.strip().casefold() not in people,
                "two different reviewer codes required")
        people.add(label.strip().casefold())
        votes, answers = ballot["votes"], key[judge]
        require(len(votes) == len(answers) == len(expected) and
                {(m["item"], m["light"]) for m in answers} == expected, "incomplete vote")
        for number, (row, m) in enumerate(zip(votes, answers), 1):
            slot = f"{number:02d}"
            require(row["slot"] == m["slot"] == slot and row["choice"] in ("A", "B", "tie")
                    and m["proposed"] in ("A", "B"), "invalid or unanswered vote")
            hashes = [entry(folder / slot, name)[2] for name in SLOTS]
            require(hashes == m["hashes"], "ballot images changed")
            item = (m["item"], m["light"])
            ordered = hashes if m["proposed"] == "B" else [hashes[0], hashes[2], hashes[1]]
            require(controls.setdefault(item, ordered) == ordered, "judges saw different candidates")
            win = hashes[1] != hashes[2] and row["choice"] == m["proposed"]
            records[m["item"]].append(win)
    require(len({v[0] for v in controls.values()}) == 24, "duplicate control photo")
    success = {i: len(row) == 4 and all(row) for i, row in records.items()}
    return dict(products=success, preferred=sum(success.values()), target=10,
                passed=sum(success.values()) >= 10)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="verb", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("source", type=Path)
    make.add_argument("out", type=Path)
    count = sub.add_parser("score")
    count.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.verb == "prepare":
        prepare(args.source, args.out)
    else:
        print(json.dumps(tally(args.out), indent=2))
