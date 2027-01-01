"""Exercise the live Photoreal stream protocol without a worker or GPU."""
from contextlib import closing
from io import BytesIO
import json
import subprocess
import sys
from unittest.mock import Mock, patch

sys.path.insert(0, "studio")
import device

packet = b"PGP1" + (48).to_bytes(4, "little") + bytes(184)
edited = packet[:-1] + b"x"
meta = dict(fallback=False, backend="vulkan", adapter="a", readback_bytes=64)
loss = b'{"error":"device_lost_before_submit"}\n'


def frame(**overrides):
    return json.dumps(dict(meta, **overrides)).encode() + b"\n" + bytes(64)


def process(output):
    proc = Mock(stdout=BytesIO(output))
    proc.proc_input = []
    proc.stdin.write.side_effect = proc.proc_input.append
    proc.poll.return_value = None
    return proc


def exercise(event, replacement=None, warm=True, success=False):
    first = process((frame() if warm else b"") + event)
    second = process(replacement or b"")

    def start(args, **kwargs):
        assert "--live-reuse" in args
        if not first.proc_input:
            return first
        first.wait.assert_called_once()
        assert not second.proc_input
        return second

    with patch.object(subprocess, "Popen", side_effect=start) as spawn, closing(device.StillStream()) as c:
        if warm:
            body, report = c.push(packet, 64, 2, 2, 2, False)
            assert report == meta and len(body) == 64
            if isinstance(body, device.Readback):
                body.file.close()
        try:
            body, reply = c.push(edited, 64, 2, 2, 2, False)
        except ValueError:
            assert not success and c.stream is c.key is c.adapter is None
        else:
            assert success and body == bytes(64)
            assert reply == dict(meta, stream_restarted=True, stream_restart_reason="device_lost_before_submit")
        assert spawn.call_count == 1 + (replacement is not None)
    assert first.proc_input == ([packet] if warm else []) + [edited]
    assert second.proc_input == ([edited] if replacement is not None else [])
    first.wait.assert_called_once()
    if replacement is not None:
        second.wait.assert_called_once()


exercise(loss, warm=False)
exercise(loss, frame(), success=True)
exercise(loss, loss)
for bad in (frame(backend="other"), frame(adapter="other"), frame(fallback=True),
            frame(adapter=None), frame(stream_reused=True), frame(stream_restarted=True), frame(stream_restart_reason="fake"),
            b'{"error":"other","error":"device_lost_before_submit"}\n',
            frame()[:-1], b"", loss.rstrip(), b"invalid\n", b'{"error":"device_lost_before_submit","extra":1}\n'):
    exercise(bad)
    exercise(loss, bad)

# An error in a staged footer must never trigger a retry, even with the same text.
footer = frame(staged_pages=True) + loss
with patch.object(device, "STREAM_BYTES", 16):
    exercise(footer)

# A previous warning longer than the diagnostic limit must not hide the
# cause of the next broken pipe. Simulate writes to the shared stderr file.
child = process(frame())
with patch.object(subprocess, "Popen", return_value=child), closing(device.StillStream()) as cache:
    cache.push(packet, 64, 2, 2, 2, False)
    errors = cache.stream.errors
    errors.write(b"old" * 1200)
    child.stdin.write.side_effect = lambda _: errors.write(b"current failure")
    try:
        cache.push(edited, 64, 2, 2, 2, False)
    except ValueError as error:
        assert str(error) == "current failure" and errors.closed
    else:
        raise AssertionError("interrupted readback was accepted")

with patch.object(device, "PhotoStream") as build, closing(device.StillStream()) as cache:
    staged = device.Readback(BytesIO(bytes(64)), 64)
    build.return_value.push.return_value = staged, dict(meta, adapter=None)
    try:
        cache.push(packet, 64, 2, 2, 2, False)
    except ValueError:
        assert staged.file.closed and cache.stream is None
    else:
        raise AssertionError("invalid staged metadata was accepted")

with patch.object(device, "PhotoStream") as build, closing(device.StillStream()) as cache:
    stream = build.return_value
    stream.proc.poll.return_value = None
    stream.push.return_value = bytes(64), meta
    cache.push(packet, 64, 2, 2, 2, False)
    with patch.object(device, "probe_adapter") as probe:
        assert cache.probe(2, 2, 2, 64, False).name == "a" and not probe.called
        for key in [(1, 4, 2, 64, False), (2, 2, 4, 64, False),
                    (2, 2, 2, 192, False), (2, 2, 2, 64, True), (2, 2, 2, 64, False)]:
            if key == (2, 2, 2, 64, False):
                stream.proc.poll.return_value = 1
            cache.probe(*key)
            assert cache.stream is None
            cache.push(packet, 64, 2, 2, 2, False)
        assert probe.call_count == 5
    stream.push.side_effect = subprocess.TimeoutExpired("node", 1)
    try:
        cache.push(packet, 64, 2, 2, 2, False)
    except subprocess.TimeoutExpired:
        assert cache.stream is None
    else:
        raise AssertionError("timeout was hidden")
    assert build.call_count == stream.close.call_count == 6
print("PASS live stills: one safe pre-submit retry, malformed replies, timeout, adapter and format changes")
