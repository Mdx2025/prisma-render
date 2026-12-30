"""Check topology-aware history with real native worker calls, not synthetic vectors."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_animation import ROOT, Session, scene
from animation import frame_key
from vision import pixels


def check(s, root, *, rejects, parity=None, software=False):
    options = dict(start=0, end=.25, fps=16, shutter=.5, slices=2, temporal=True,
                   width=64, height=36, spp=16, photo=dict(detail=True, denoise=True, bounces=2))
    doc = scene()
    s.update(deepcopy(doc))
    plain = frame_key(s.model, options, ROOT/"build/studio")
    for enabled in (False, True):
        args = dict(options, vertex_history=enabled)
        assert (frame_key(s.model, args, ROOT/"build/studio") != plain) == enabled
    for wrong in ({"temporal": False}, {"shards": 2}, {"resume": True}, {"vertex_history": 1}):
        args = dict(options, vertex_history=True, out=str(root/"invalid"))
        args.update(wrong)
        rejects(lambda: s.animate(args))

    def take(label, active, **extras):
        with redirect_stdout(StringIO()) as output:
            summary = s.animate(dict(options, vertex_history=active, out=str(root/label), **extras))
        frames = [json.loads(line) for line in output.getvalue().splitlines()]
        assert summary["rendered"] == len(frames) == 4
        assert summary.get("vertex_history", False) == active
        assert ("mapped_pixels" in summary) == active
        assert all(not f["reused"] for f in frames)
        return [pixels(Path(f["path"]))[3] for f in frames], summary

    # An unmodified rigid take must be byte identical even when the flag is on.
    rigid, _ = take("control", False)
    tracked, status = take("control-on", True)
    assert rigid == tracked and status["mapped_pixels"] == 0

    sources = [
        dict(shape="cloth", width=152, drop=128, floor=-145, pattern="flag",
             columns=16, rows=12, wind=[0, 0, 2400], pos=[0, 144, 0]),
        dict(shape="membrane", radius=68, floor=-72, resolution=2,
             velocity=[90, 0, 0], pos=[0, 80, 0]),
        dict(shape="ferrofluid", resolution=40, width=160, field=1.5, pos=[0, 80, 0]),
    ]
    doc["materials"]["red"] = dict(color=[.98, .15, .15], metal=.15, rough=.36)
    doc["camera"]["eye"] = [0, 230, 320]
    # An earlier part shifts all the vertex indices in the flattened mesh.
    doc["parts"]["block"]["motion"][0]["pos"][0] = -125
    for source in sources:
        for policy in ("auto", "always"):
            label = source["shape"] + "-" + policy
            doc["parts"]["subject"] = dict(source, material="red")
            info = s.update(deepcopy(dict(doc, instancing=policy)))
            assert info["layout"] == ("flat" if policy == "auto" else "instanced")
            base, _ = take(label+"-rigid", False)
            a, stats = take(label, True, workers=1)
            b, again = take(label+"-repeat", True, workers=3)
            assert a == b and a[0] == base[0], label
            count = stats["mapped_pixels"]
            assert 0 < count == again["mapped_pixels"] <= 3 * 64 * 36, (label, count)
            assert stats["reprojected_pixels"] > 0
            if source["shape"] == "ferrofluid" and policy == "auto":
                assert a != base, "flag did not affect later frames"
                if parity:
                    images, accelerated = take(label+"-gpu", True, device="gpu", resident=True,
                                               allow_software=software)
                    assert accelerated["mapped_pixels"] == count
                    parity(b"".join(a), b"".join(images))
    # Matching vertex counts can't establish correspondence through glass.
    doc["materials"]["red"].update(ior=1.5, metal=0, rough=0)
    s.update(deepcopy(doc))
    glass, stats = take("glass", True)
    assert stats["mapped_pixels"] == 0 and glass == take("glass-off", False)[0]
    assert s.request("photo-history 0") == ["0", "0"]
    print("PASS vertex history, flat and instanced native surfaces, rigid and refractive exclusions")


if __name__ == "__main__":
    from check_rect import rejects

    with TemporaryDirectory() as folder, subprocess.Popen(
        [ROOT / "build/studio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:
        check(Session(worker), Path(folder), rejects=rejects)
