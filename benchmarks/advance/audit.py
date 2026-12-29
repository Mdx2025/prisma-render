"""Recompute summaries from the recorded evidence; never infer hardware timings."""

import json
from hashlib import sha256
from math import isclose, isfinite
from pathlib import Path
from statistics import median

DATA = Path(__file__).with_name("results")
ORIGINAL = {"Lens", "Wish", "Bloom", "Tide", "Field"}
NEUTRAL = {"clock", "field", "bubble", "chocolate", "dew", "forest", "wish", "portrait"}


def records(name):
    path = DATA / name
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text().splitlines()]
    return json.loads(path.read_bytes())


def grouped(rows, cases):
    assert {r["case"] for r in rows} == cases
    for name in sorted(cases):
        yield name, [r for r in rows if r["case"] == name]


def paired(label, width, workers, trials, expected=None):
    rows = records(label + ".jsonl")
    settings = rows.pop(0)["parameters"]
    assert settings["width"] == width and settings["workers"] == workers
    assert settings["runs"] == trials and settings["spp"] == (32 if width == 224 else 192)
    cold = settings["warmup"]
    assert cold == (1 if width == 224 else 0)
    savings = {}
    for name, group in grouped(rows, ORIGINAL):
        frames = [r for r in group if r["event"] == "frame"]
        summary, = [r for r in group if r["event"] == "median"]
        assert summary["identical"] and len({r["sha256"] for r in frames}) == 1
        if expected:
            assert frames[0]["sha256"] == expected[name]
        for i in range(-cold, trials):
            tags = [r["tag"] for r in frames if r["trial"] == i]
            assert tags == (["candidate", "base"] if i % 2 else ["base", "candidate"])
        times = {}
        for tag in ("base", "candidate"):
            values = [r["render_ms"] for r in frames if r["tag"] == tag and r["trial"] >= 0]
            assert len(values) == trials and all(isfinite(t) and t > 0 for t in values)
            times[tag] = median(values)
            assert times[tag] == summary[tag]
        assert isclose(times["base"] / times["candidate"], summary["speedup"])
        savings[name] = round(100 * (1 - times["candidate"] / times["base"]), 2)
    return {"pairs": len(savings) * trials, "time_reduction_pct": savings}


def processors():
    baseline = {r["case"]: r for r in records("host-variation.json")}
    assert set(baseline) == ORIGINAL
    for name, pair in grouped(records("quality.jsonl")[1:], ORIGINAL):
        fixed, adaptive = pair
        assert fixed["tag"] == "fixed" and adaptive["tag"] == "adaptive"
        assert fixed["sha256"] == fixed["previous"]["sha256"] == baseline[name]["milan"]
        assert all(r["width"] == 1080 and r["spp"] == 192 and r["device"] == "cpu" for r in pair)
        assert isclose(adaptive["speedup"], fixed["render_ms"] / adaptive["render_ms"])
    for name, group in grouped(records("threads.jsonl"), ORIGINAL):
        fixed = [r for r in group if r["mode"] == "fixed"]
        assert sorted(r["workers"] for r in fixed) == [4, 16]
        assert all(r["width"] == 1080 and r["spp"] == 192 for r in fixed)
        assert {r["sha256"] for r in fixed} == {baseline[name]["epyc"]}
    return {
        label: paired(label, width, workers, trials, {k: v[key] for k, v in baseline.items()}
                      if key else None)
        for label, width, workers, trials, key in (
            ("paired-png", 224, 4, 6, None),
            ("paired-exr", 224, 4, 4, None),
            ("paired-1080", 1080, 4, 2, "milan"),
            ("pgo-1080", 1080, 16, 4, "epyc"),
        )
    }


def neutral():
    results, shapes = {}, {}
    for width, spp, count in ((192, 16, 3), (512, 32, 5)):
        info = records(f"neutral-{width}.json")
        assert info["options"] == dict(width=width, spp=spp, repeat=count, threads=4,
                                        reference=128, bounces=4)
        assert info["reference_seed"] == 229
        winners = {}
        for name, group in grouped(info["results"], NEUTRAL):
            r, = group
            identity = (r["sha256"], r["camera"], r["pose"], r["triangles"])
            assert shapes.setdefault(name, identity) == identity
            a, b = r["prisma_ms"], r["cycles_ms"]
            assert len(a) == len(b) == count and all(isfinite(t) and t > 0 for t in a + b)
            assert 0 <= r["mask_iou"] <= 1
            winners[name] = ("tie" if median(a) == median(b) else
                             "prisma" if median(a) < median(b) else "cycles")
        results[width] = winners
    return results


def software():
    report = {}
    for group, count in (("software", 10), ("software-wish", 3), ("study-images", 13),
                         ("shutter-single", 24), ("shutter-temporal", 24), ("detail", 6)):
        rows = records(group + ".jsonl")
        assert len(rows) == count
        assert len({(r["case"], r["spp"], r.get("frame")) for r in rows}) == count
        for r in rows:
            assert r["software"] and r["adapter"].startswith("SwiftShader")
            assert 0 <= r["rmse"] <= 255 and 0 <= r["within_two"] <= 1
            assert (r["rmse"] <= 1 and r["within_two"] >= .995) == r["within_profile_image_limits"]
            assert (r["max_error"] == 0) == r["identical"]
        report[group] = dict(tested=count, passed=sum(r["within_profile_image_limits"] for r in rows),
                             worst_rmse=max(r["rmse"] for r in rows))
    for r in records("large-images.json"):
        assert r["fallback"] and r["spp"] == 1 and r["guided"]
        assert r["channels"] == 3 * r["width"] ** 2
        assert r["readback_bytes"] == r["channels"] * 16
        assert 0 <= r["outside_two"] < r["channels"] * .003
    return report


def hardware():
    info = records("t4.json")
    assert info["shader_sha256"] != info["prior_shader_sha256"]
    expected = {("field", 192, 24), ("field", 512, 32), ("clock", 96, 12),
                ("wish", 256, 24), ("bubble", 64, 8)}
    assert len(info["runs"]) == len(info["prior"]) == len(expected)
    keys = {}
    identities = set()
    for records_key in ("prior", "runs"):
        routes = {}
        for r in info[records_key]:
            p = r["profile"]
            case = (r["case"], p["width"], p["spp"])
            identities.add((p["adapter"], r["worker_sha256"], r["host"], r["logical_cpus"]))
            assert p["software"] is False and p["backend"] == "vulkan"
            assert p["adapter"].startswith("NVIDIA")
            assert len(p["cpu_ms"]) == len(p["gpu_ms"]) == (5 if case[0] == "bubble" else 3)
            assert all(0 < x < 1e12 for x in p["cpu_ms"] + p["gpu_ms"])
            cpu, gpu = median(p["cpu_ms"]), median(p["gpu_ms"])
            assert isclose(cpu / gpu, r["median_ratio"])
            count = 6 if case[0] == "clock" else 1
            assert len(r["differences"]) == count
            assert r["temporal"] is (count == 6)
            if count == 6:
                assert p["pilot_frames"] == list(range(count))
            # The replay is verified against each calibration frame, so the
            # worst RGB statistics must agree with the profile.
            assert isclose(p["rmse"], max(e["rmse"] for e in r["differences"]))
            assert isclose(p["within_two"], min(e["within_two"] for e in r["differences"]))
            accurate = p["rmse"] <= 1 and p["within_two"] >= .995
            route = "gpu" if accurate and gpu <= .9 * cpu else "cpu"
            assert p["recommendation"] == route
            assert (p["reason"] == "") is (route == "gpu")
            for tag in ("cpu", "gpu"):
                replay = r["replay"][tag]
                assert replay["requested"] == ("auto" if tag == route else tag)
                assert len(replay["sha256"]) == count
                assert 0 < replay["render_ms"] <= replay["process_ms"]
            identity = (r["inputs"], r["triangles"], r["pose"], p["sha256"]["cpu"],
                        r["replay"]["cpu"]["sha256"])
            assert keys.setdefault(case, identity) == identity
            routes[case] = route
        assert set(routes) == expected
    assert len(identities) == 1
    return {f"{case}-{width}": tag for (case, width, _), tag in routes.items()}


def repeated_hardware():
    data = records("repeat-t4.json")
    earlier = records("t4.json")
    proof = data["numerical"]
    root = DATA.parents[2]
    assert proof["shader_sha256"] == earlier["shader_sha256"]
    assert proof["test_sha256"] == sha256((root / "tests/trajectory.mjs").read_bytes()).hexdigest()
    assert proof["output"] == "PASS 390 WebGPU trajectory boundary inputs"
    assert not proof["adapter"]["fallback"] and "T4" in proof["hardware"]
    assert proof["adapter"]["backend"] == "vulkan"
    adapter = proof["adapter"]["adapter"]
    different_worker = data["runs"][0]["worker_sha256"]
    assert different_worker != earlier["runs"][0]["worker_sha256"]
    assert len(data["runs"]) == 2 and {r["case"] for r in data["runs"]} == {"field", "wish"}
    for r in data["runs"]:
        p = r["profile"]
        assert not p["software"] and p["adapter"] == adapter and p["backend"] == "vulkan"
        prev, = [prior for prior in earlier["runs"] if prior["case"] == r["case"]
                 and prior["profile"]["width"] == p["width"]]
        assert prev["inputs"] == r["inputs"] and prev["profile"]["spp"] == p["spp"]
        assert r["worker_sha256"] == different_worker
        assert (r["pose"], r["triangles"]) == (prev["pose"], prev["triangles"])
        assert p["sha256"] == prev["profile"]["sha256"]
        for device in ("cpu", "gpu"):
            assert r["replay"][device]["sha256"] == prev["replay"][device]["sha256"]
            assert 0 < r["replay"][device]["render_ms"] <= r["replay"][device]["process_ms"]
        assert len(p["cpu_ms"]) == len(p["gpu_ms"]) == 3
        assert isclose(median(p["cpu_ms"]) / median(p["gpu_ms"]), r["median_ratio"])
        assert isclose(p["rmse"], r["differences"][0]["rmse"])
        assert isclose(p["within_two"], r["differences"][0]["within_two"])
        assert all(v > 0 for v in p["cpu_ms"] + p["gpu_ms"])
        eligible = p["rmse"] <= 1 and p["within_two"] >= .995 and median(p["gpu_ms"]) <= .9 * median(p["cpu_ms"])
        assert p["recommendation"] == ("gpu" if eligible else "cpu")
        assert r["replay"][p["recommendation"]]["requested"] == "auto"
    controls = {row["case"]: row for row in records("full-t4.json")["shots"]}
    assert set(data["album"]) == set(controls)
    for name, shot in data["album"].items():
        assert shot["build"] == {"worker_sha256": different_worker, "shader_sha256": proof["shader_sha256"]}
        result = shot["result"]
        assert result["device"] == "gpu" and result["requested_device"] == "gpu"
        assert result["adapter"] == adapter and result["fallback"] is False
        assert result["width"] == 1080 and result["spp"] == 192
        assert result["ok"] and shot["status"] == 0
        assert 0 < result["render_ms"] <= result["total_ms"] <= shot["process_ms"]
    same = sum(s["sha256"] == controls[n]["sha256"] for n, s in data["album"].items())
    assert same == len(controls)
    return {"trajectory_boundary_inputs": 390, "matched_t4_repeats": same}


def replay_proofs():
    t4 = records("t4.json")
    routing = records("routing-t4.json")
    full = records("full-t4.json")
    shader = DATA.parents[2] / "examples/compute/photo.wgsl"
    assert sha256(shader.read_bytes()).hexdigest() == routing["shader_sha256"] == t4["shader_sha256"]
    probe = records("translation.json")
    assert probe["original_sha256"] == t4["shader_sha256"] and probe["executed"] is False
    assert set(probe["output"]) == {"wgsl", "metal", "hlsl", "spv"}
    assert all(x["size"] > 0 and len(x["sha256"]) == 64 for x in probe["output"].values())
    assert full["session"]["shader_sha256"] == t4["shader_sha256"]
    assert full["session"]["worker_sha256"] == t4["runs"][0]["worker_sha256"]
    observed = t4["runs"][0]["profile"]["adapter"]
    for row in routing["large"]:
        width = row["width"]
        assert width in (4096, 8192) and row["channels"] == 3 * width**2
        assert 0 <= row["outside_two"] / row["channels"] < .003
        assert 0 <= row["rmse"] <= 1 and 0 <= row["peak"] <= 255
        for device in ("gpu", "cpu"):
            report = row[device]["result"]
            assert report["device"] == device and report["ok"]
            assert report["width"] == width and report["spp"] == report["bounces"] == 1
        gpu = row["gpu"]["result"]
        assert gpu["adapter"] == observed and gpu["fallback"] is False and gpu["staged_pages"]
        assert gpu["readback_bytes"] == width**2 * 48 and 0 < gpu["page_bytes"] <= (64 << 20)
        assert gpu["pages"] == (gpu["readback_bytes"] + gpu["page_bytes"] - 1) // gpu["page_bytes"]
    assert sorted(x["width"] for x in routing["large"]) == [4096, 8192]
    for width, tag in [(64, "cpu"), (512, "gpu")]:
        row = routing["automatic"][f"noProfile{width}"]
        opts, = [r for r in t4["runs"] if r["profile"]["width"] == width]
        assert row["result"]["requested_device"] == "auto" and row["result"]["device"] == tag
        assert row["sha256"] == opts["replay"][tag]["sha256"][0]
    farm = routing["flow"]
    assert len(farm["report"]["frames"]) == 8
    assert all(a["result"]["ok"] and a["status"] == 0 for a in farm["measurements"].values())
    for i, f in enumerate(farm["report"]["frames"]):
        tag = ("cpu", "gpu")[i % 2]
        assert (f["index"], f["device"], f["matched"]) == (i, tag, True)
        assert f["sha256"] == f["sha256_by_lane"][tag] == f["sha256_by_lane"]["hybrid"]
        assert 0 <= f["rmse"] <= 1 and .995 <= f["within_two"] <= 1
    reference = {r["case"]: r["milan"] for r in records("host-variation.json")}
    for name, group in grouped(full["shots"], ORIGINAL):
        row, = group
        gpu = row["result"]
        assert gpu["device"] == "gpu" and gpu["adapter"] == observed and not gpu["fallback"]
        assert gpu["width"] == 1080 and gpu["spp"] == 192
        assert 0 < gpu["render_ms"] <= gpu["total_ms"] <= row["process_ms"]
        assert row["cpu_sha256"] == reference[name]
        d = row["difference"]
        assert 0 <= d["rmse"] <= 1 and .995 <= d["within_two"] <= 1
        assert not d["identical"] and row["cpu_sha256"] != row["sha256"]
    return dict(originals=len(reference), partitioned_frames=8, large_images=2)


def filters():
    f = records("filters.json")
    assert f["reference_seed"] == 229 and f["reference_spp"] == 256
    assert f["width"] == 384 and f["edges"] == 68988 and f["threshold"] == 16
    assert len(f["results"]) == 8
    for count in (16, 48):
        items = {r["label"]: r for r in f["results"] if r["spp"] == count}
        assert set(items) == {"raw", "spatial", "detail", "oidn"}
        for row in items.values():
            assert row["seed"] != f["reference_seed"] and row["render_ms"] > 0
            assert 0 <= row["edge_mae"] <= 255 and 0 <= row["rmse"] <= 255
            assert 0 <= row["edge_ratio"] <= 255 / f["threshold"]
        oidn = items["oidn"]
        assert oidn["repeated_sha256"] == [oidn["sha256"]] * 2
        assert oidn["rmse"] < items["detail"]["rmse"]
        assert oidn["edge_ratio"] < items["detail"]["edge_ratio"]
    return {"edges": f["edges"], "settings": len(f["results"])}


def take_quality():
    info = records("take-1080.json")
    frames = info["frames"]
    assert len(frames) == 48 and info["width"] == 1080 and info["fps"] == 24
    assert all(type(r["frame"]) is int and r["frame"] == i for i, r in enumerate(frames))
    assert info["case"] == "field" and info["workers"] == 16
    assert info["temporal"] and info["slices"] == 2 and info["shutter"] == .42
    assert all(0 <= r["rmse"] <= r["max_error"] <= 255 and 0 <= r["within_two"] <= 1 for r in frames)
    for label, spp in (("reference", 192), ("candidate", 48)):
        assert info[label]["spp"] == spp
        times = [r[label + "_ms"] for r in frames]
        assert min(times) > 0 and median(times) == info[label]["render_median_ms"]
        assert isclose(sum(times), info[label]["render_ms"], abs_tol=.048)
        assert max(times) == info[label]["render_max_ms"]
        assert len({r[label + "_sha256"] for r in frames}) == len(frames)
    assert median(r["rmse"] for r in frames) == info["median_rmse"]
    assert median(r["within_two"] for r in frames) == info["median_within_two"]
    assert frames[0]["delta_rmse"] is None
    assert all(0 <= r["delta_rmse"] <= 510 for r in frames[1:])
    assert median(r["delta_rmse"] for r in frames[1:]) == info["median_delta_rmse"]
    worst = info["worst_frame"]
    assert type(worst) is int and 0 <= worst < len(frames)
    assert max(r["rmse"] for r in frames) == info["worst_rmse"] == frames[worst]["rmse"]
    return {"frames_per_budget": len(frames), "median_rmse": info["median_rmse"]}


def motion():
    info = records("filaments.json")
    low, high = info["isolated"]
    assert low["seed"] != high["seed"] and low["spp"] < high["spp"]
    error = abs(low["energy"] / high["energy"] - 1)
    assert isclose(info["relative_error"], error) and error < .03
    for r in records("coherence.json"):
        assert r["seed"] != r["reference_seed"] and r["spp"] < r["reference"]
        for tag in ("single", "history"):
            for key in ("rmse", "residual_delta"):
                row = r[tag]
                assert len(row[key]) == r["frames"] - (key == "residual_delta")
                assert median(row[key]) == row["median_" + key] and max(row[key]) == row["worst_" + key]
    return dict(frames=info["frames"], hairs=info["hairs"], relative_error=error)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run without Python -O: this check uses assertions")
    print(json.dumps(dict(cpu=processors(), neutral=neutral(), software=software(),
                          hardware=hardware(), hardware_replay=replay_proofs(),
                          repeated=repeated_hardware(),
                          filaments=motion(), filters=filters(), take=take_quality()), indent=2, allow_nan=False))
