"""Seeded live edits vs. independent cold workers. Run from the repository root."""

from pathlib import Path
import json
import random
import subprocess
import tempfile

s = Path("benchmarks/espresso/espresso.json")
src = json.loads(s.read_text())
expected = json.loads(s.read_text())
rng = random.Random(7615)
with tempfile.TemporaryDirectory() as d, subprocess.Popen(
    ["./prisma", "live", s], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE
) as live:
    d = Path(d)

    def request(doc=None, valid=True):
        if doc is not None:
            live.stdin.write(json.dumps(doc) + "\n")
            live.stdin.flush()
        r = json.loads(live.stdout.readline())
        assert r["ok"] == valid, r
        return r

    def snap(i, t):
        g = d / f"{i}.glb"
        cg = d / f"{i}-new.glb"
        f = d / f"{i}.json"
        img = d / f"{i}.ppm"
        cold = d / f"{i}-new.ppm"
        request({"save": str(f)})
        assert json.loads(f.read_text()) == expected, ("scene drift", i)
        request({"export": str(g)})
        request({"preview": dict(width=84, spp=2, workers=2, out=str(img))})

        def take(cmd, out, *flags):
            report = json.loads(
                subprocess.check_output(
                    ["./prisma", cmd, f, "--time", str(t), "--out", out, *flags]
                )
            )
            assert report["ok"]

        take("preview", cold, "--width", "84", "--spp", "2", "--workers", "1")
        take("export", cg)
        assert cg.read_bytes() == g.read_bytes(), ("mesh", i)
        a = img.read_bytes()
        b = cold.read_bytes()
        assert a == b, (
            "RGB",
            i,
            sum(x != y for x, y in zip(a, b)),
            max(abs(x - y) for x, y in zip(a, b)),
        )
        return g, img

    request()
    baseline = snap(0, 0)
    counts = dict(reuse=0, refit=0, build=0)
    for i in range(1, 121):
        option = rng.randrange(5)
        if option == 0:
            edit = {
                "parts.tray.rows": rng.randint(4, 7),
                "parts.tray.columns": rng.randint(9, 13),
            }
        elif option == 1:
            edit = {"parts.boiler.radius": rng.uniform(49, 53)}
        elif option == 2:
            edit = {
                "parts.handle.profile.4.0": rng.uniform(11, 13),
                "parts.steam.pos.0": rng.uniform(62, 64),
            }
        elif option == 3:
            edit = {"materials.chrome.rough": rng.uniform(0.08, 0.3)}
        else:
            edit = {
                "parts.boiler.material": rng.choice(["chrome", "enamel", "steel"]),
                "camera.eye.1": rng.uniform(340, 370),
            }
        if i % 4 == 1:
            t = rng.random() * 4
        # Change the reference independently, without calling the Studio parser.
        for key, value in edit.items():
            cursor = expected
            path = key.split(".")
            for segment in path[:-1]:
                cursor = cursor[int(segment) if segment.isdecimal() else segment]
            cursor[int(path[-1]) if path[-1].isdecimal() else path[-1]] = value
        status = request({"set": edit, "time": t})
        counts[status["bvh"]] += 1
        # Reject an invalid edit *in the worker*, after the other values validate.
        request(
            {"set": {"camera.eye.1": 400, "parts.tray.radius": 9}, "time": 1}, False
        )
        if i % 5 == 0:
            snap(i, t)
    request(
        {
            "set": {
                "parts": src["parts"],
                "materials": src["materials"],
                "camera": src["camera"],
            },
            "time": 0,
        }
    )
    expected = src
    restored = snap(121, 0)
    assert all(a.read_bytes() == b.read_bytes() for a, b in zip(restored, baseline))
    assert all(counts.values())
    live.stdin.close()
    assert live.wait() == 0
    print(
        "PASS: 120 edits + 120 rollbacks; 24 independent cold pose GLB + PPM pairs; exact recovery",
        counts,
    )
