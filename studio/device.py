"""Studio render device policy, with injectable probe and render operations."""
from dataclasses import dataclass
import json
import os
import tempfile
from pathlib import Path
import shutil
import subprocess


# Conservative initial cutoff (512x512 at 16 spp); not a hardware benchmark.
AUTO_MIN_WORK = 4 * 1024 * 1024
PROBE_SECONDS = 10
RENDER_SECONDS = 300
PHOTO_RUNNER = Path(__file__).resolve().parents[1] / 'examples/compute/photo.mjs'


@dataclass(frozen=True)
class Adapter:
    reason: str = ''
    software: bool = False
    backend: str = ''
    name: str = ''
    storage_limit_bytes: int = 0
    buffer_limit_bytes: int = 0


@dataclass(frozen=True)
class Choice:
    device: str
    reason: str = ''


def probe_adapter():
    node = shutil.which('node')
    if node is None:
        return Adapter('node runtime unavailable')
    try:
        result = subprocess.run([node, PHOTO_RUNNER, '--probe'], capture_output=True,
                                timeout=PROBE_SECONDS)
        if result.returncode:
            return Adapter(process_error(result, 'WebGPU probe'))
        meta = json.loads(result.stdout)
        if isinstance(meta, dict):
            if isinstance(meta.get('reason'), str) and meta['reason']:
                reason = meta['reason']
                if 'ERR_MODULE_NOT_FOUND' in reason:
                    reason = 'WebGPU not installed. Run pnpm --dir examples/compute install --frozen-lockfile --ignore-scripts'
                return Adapter(reason)
            if type(meta.get('fallback')) is bool:
                return Adapter(software=meta['fallback'], backend=meta.get('backend', ''),
                               name=meta.get('adapter', ''),
                               storage_limit_bytes=meta.get('storage_limit_bytes', 0),
                               buffer_limit_bytes=meta.get('buffer_limit_bytes', 0))
        return Adapter('invalid WebGPU probe response')
    except subprocess.TimeoutExpired:
        return Adapter('WebGPU probe timed out')
    except (OSError, ValueError) as error:
        return Adapter(f'WebGPU probe failed: {error}')


def process_error(result, label='WebGPU process'):
    detail = result.stderr.decode(errors='replace').strip()[-1000:]
    return f'{label} exited with status {result.returncode}' + (f': {detail}' if detail else '')


def unsupported_photo(options, extensions, imported=None):
    # Display options run after the readback; the others change the integrator.
    # The packet builder checks imported skins, lights and instancing: the
    # container format alone cannot tell us whether the model is supported.
    supported = {'tonemap', 'glare', 'blue_noise', 'seed', 'energy', 'metal_edge', 'detail', 'oidn', 'sample_clamp',
                 'glass_rough', 'hide_panels', 'noise', 'edge_samples', 'micro_levels', 'caustics', 'abbe', 'dispersion', 'films', 'scattering', 'nested_media', 'sky', 'haze'}
    unknown = sorted(options.keys() & (extensions.keys() | {'sky', 'haze', 'films', 'scattering'}) - supported)
    return 'Photoreal GPU does not support: ' + ', '.join(unknown) if unknown else ''


def select(mode, width, spp, *, unsupported='', allow_software=False, photoreal=False,
           probe=probe_adapter, height=None):
    if mode == 'cpu':
        return Choice('cpu')
    if mode not in ('auto', 'gpu'):
        raise ValueError('device must be auto, cpu or gpu')
    height = width if height is None else height
    limit = 8192 if photoreal else 2048
    reason = unsupported or (f'WebGPU needs width <= {limit}' if width > limit else '')
    if not reason and height > limit:
        reason = f'WebGPU needs height <= {limit}'
    if not reason and spp > 256:
        reason = 'WebGPU needs spp <= 256'
    if not reason and mode == 'auto' and width * height * spp < AUTO_MIN_WORK:
        reason = f'work below GPU threshold ({AUTO_MIN_WORK} pixel-samples)'
    if not reason:
        adapter = probe()
        reason = adapter.reason
        if not reason and adapter.software and (mode == 'auto' or not allow_software):
            reason = ('auto requires a hardware WebGPU adapter' if mode == 'auto'
                      else 'Software adapter: use --allow-software for validation only')
    if reason and mode == 'gpu':
        raise ValueError(reason)
    return Choice('cpu', reason) if reason else Choice('gpu')


def render(mode, choice, cpu, gpu):
    reason = choice.reason
    if choice.device == 'gpu':
        try:
            body, meta = gpu()
        except subprocess.TimeoutExpired as error:
            reason = f'WebGPU render timed out after {error.timeout} seconds'
            if mode != 'auto':
                raise ValueError(reason) from error
        except (OSError, ValueError) as error:
            reason = str(error) or 'WebGPU render failed'
            if mode != 'auto':
                raise ValueError(reason) from error
        else:
            return body, dict(meta, device='gpu')
    body, meta = cpu()
    return body, dict(meta, device='cpu', **({'device_fallback': reason} if reason else {}))


def gate(width, height):
    return [] if width == height else ['rect', height]


def develop(photo, width, spp, linear, camera, extra, body, height=None, slices=1):
    height = width if height is None else height
    size = stride(photo, linear)
    guided = size >= 48
    if len(body) != width * height * size:
        raise ValueError('incomplete Photoreal sums')
    command = 'photo-guides' if guided else 'photo-develop'
    if photo.get('noise'):
        command = 'photo-adapt-guides' if guided else 'photo-adapt'
        if slices > 1:
            command = 'photo-adapt-shutter-guides' if guided else 'photo-adapt-shutter'
            return [*gate(width, height), command, slices, width, spp, int(linear), *camera, *extra]
    return [*gate(width, height), command, width, spp, int(linear), *camera, *extra]


# The staging threshold is deliberately independent of the adapter limit.
STREAM_BYTES = 64 << 20
# A single guided 8192-square frame transfers 3 GiB. Keep software driver
# validation jobs below a GiB each. Physical adapters retain their device.
SOFTWARE_BAND_BYTES = 768 << 20


def video_memory(drm=Path('/sys/class/drm')):
    """Diagnostic snapshots only. Never identify a WebGPU adapter by an ordinal."""
    readings = []
    program = shutil.which('nvidia-smi')
    if program:
        try:
            sample = subprocess.run(
                [program, '--query-gpu=index,memory.total,memory.free', '--format=csv,noheader,nounits'],
                capture_output=True, timeout=3, check=True,
            )
            for line in sample.stdout.splitlines():
                try:
                    index, total, free = (int(v) for v in line.split(b','))
                except ValueError:
                    continue
                if 0 <= index and 0 <= free <= total and total > 0:
                    readings.append(dict(source='nvidia-smi', device=str(index),
                                         total_bytes=total << 20, free_bytes=free << 20))
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        cards = sorted(drm.glob('card[0-9]*'))
    except OSError:
        return readings
    for card in cards:
        if not card.name[4:].isdigit():
            continue
        try:
            total = int((card / 'device/mem_info_vram_total').read_text())
            used = int((card / 'device/mem_info_vram_used').read_text())
        except (ValueError, OSError):
            continue
        if 0 <= used <= total and total > 0:
            readings.append(dict(source='drm', device=card.name, total_bytes=total,
                                 free_bytes=total - used))
    return readings


def available_memory():
    """Best-effort free *host* memory, including a tighter Linux cgroup cap."""
    limits = []
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                limits.append(int(line.split()[1]) * 1024)
        root = Path('/sys/fs/cgroup')
        group = next((v[3:] for v in Path('/proc/self/cgroup').read_text().splitlines()
                      if v.startswith('0::')), '/')
        # A container may expose either its group as root or a parent hierarchy.
        path = root.joinpath(*(x for x in group.split('/') if x not in ('', '..', '.')))
        while path.is_relative_to(root):
            try:
                cap = (path / 'memory.max').read_text().strip()
                if cap != 'max':
                    limits.append(max(0, int(cap) - int((path / 'memory.current').read_text())))
            except (ValueError, OSError):
                pass
            path = path.parent
    except (ValueError, OSError):
        pass
    if not limits:
        try:
            pages = os.sysconf('SC_AVPHYS_PAGES')
            if pages > 0:
                limits.append(pages * os.sysconf('SC_PAGE_SIZE'))
        except (AttributeError, OSError, ValueError):
            pass
    return min(limits) if limits else None


def check_memory(width, photo, linear, gpu, temporal=False, height=None, slices=1):
    """Conservative headroom for a frame, not a promise about driver or scene RAM."""
    height = width if height is None else height
    if max(width, height) <= 2048:
        return
    clean = not linear and photo.get('denoise')
    per_pixel = 64 if linear else 96 if photo.get('oidn') else 72 if clean else 40
    if temporal:
        per_pixel += 208
    if gpu:
        per_pixel += stride(photo, linear) + (9 if photo.get("noise") else 0)
    if slices > 1 and photo.get('noise'):
        per_pixel += 52  # Sum of per-pose means, moments, guides and counts.
    need = width * height * per_pixel + (256 << 20)
    free = available_memory()
    if free is not None and free < need:
        raise ValueError(f'insufficient host memory: frame estimate {need >> 20} MiB, '
                         f'available {free >> 20} MiB')


def stride(photo, linear=False):
    guided = not linear and (photo.get('oidn') or (photo.get('denoise') and photo.get('detail')))
    return (48 if guided else 16) + (4 if photo.get('noise') else 0)


class Readback:
    """Stage large binary replies in a private, immediately disposable file.

    Read the entire GPU reply *before* sending a worker command. If the device
    is lost, auto can still reuse the worker without breaking its framing.
    """
    def __init__(self, source, size):
        self.size = 0
        self.file = tempfile.TemporaryFile()
        try:
            self.append(source, size)
            self.file.seek(0)
        except BaseException:
            self.file.close()
            raise

    def append(self, source, size):
        while size:
            chunk = source.read(min(size, 1 << 20))
            if not chunk:
                raise BrokenPipeError()
            self.file.write(chunk)
            self.size += len(chunk)
            size -= len(chunk)

    def __len__(self):
        return self.size

    def send(self, dest):
        with self.file:
            shutil.copyfileobj(self.file, dest, 1 << 20)


def render_timeout():
    """Watchdog per request/slice, including shader compilation and readback."""
    value = int(os.environ.get("PRISMA_WEBGPU_TIMEOUT_SECONDS", RENDER_SECONDS))
    if not 1 <= value <= 86400:
        raise ValueError("PRISMA_WEBGPU_TIMEOUT_SECONDS must be between 1 and 86400")
    return value


class _IdleDeviceLoss(ValueError):
    """The renderer declined an entire still before any GPU submission."""


class PhotoStream:
    """One Node/Dawn device for a take or compatible stills. No output until a full shutter commits."""

    def __init__(self, width, spp, slices, software, height=None, profile=False, resident=False):
        self.args = ['node', PHOTO_RUNNER, str(width), str(spp), '--stream', str(slices), '--pages']
        if resident:
            self.args.append("--resident")
        if profile:
            self.args.append("--profile")
        self.height = width if height is None else height
        if self.height != width:
            self.args.extend(['--height', str(self.height)])
        if software:
            self.args.append('--allow-software')
        self.errors = tempfile.TemporaryFile()
        self.proc = None
        self.software = software
        self.width, self.spp, self.slices = width, spp, slices

    def push(self, packet, expected):
        pixels = self.width * self.height
        if (self.software and expected > SOFTWARE_BAND_BYTES and self.slices == 1
                and '--resident' not in self.args
                and expected in (16 * pixels, 48 * pixels) and probe_adapter().software):
            return self._bands(packet, expected // pixels)
        return self._push(packet, expected)

    def _bands(self, packet, stride):
        # Single uniform exposure only: no cross-band adaptive decisions.
        # Stage the full image before development, never a partial frame.
        pixels = self.width * self.height
        step = max(1, SOFTWARE_BAND_BYTES // stride)
        frame = Readback(None, 0)
        combined = None
        try:
            for start in range(0, pixels, step):
                end = min(start + step, pixels)
                part = PhotoStream(self.width, self.spp, 1, True, self.height, "--profile" in self.args)
                part.args.extend(['--band', str(start), str(end)])
                try:
                    _, meta = part._push(packet, (end - start) * stride, frame)
                finally:
                    part.close()
                if (not meta.get('fallback') or not meta.get('staged_pages')
                        or (meta.get('first_pixel'), meta.get('end_pixel')) != (start, end)):
                    raise ValueError('incomplete software validation band')
                if combined is None:
                    combined = dict(meta, pages=0, bands=0, scene_upload_bytes=0,
                                    readback_bytes=pixels * stride)
                    del combined['first_pixel'], combined['end_pixel']
                if any(meta[k] != combined[k] for k in ('backend', 'adapter', 'scene_bytes')):
                    raise ValueError('WebGPU adapter changed between bands')
                combined['pages'] += meta['pages']
                combined['bands'] += 1
                combined['scene_upload_bytes'] += meta['scene_upload_bytes']
            frame.file.seek(0)
            return frame, combined
        except BaseException:
            frame.file.close()
            raise

    def _push(self, packet, expected, stage=None):
        from threading import Timer
        if len(packet) < 192 or int.from_bytes(packet[4:8], 'little') * 4 != len(packet):
            raise ValueError('incomplete Photoreal packet')
        live = "--live-reuse" in self.args
        # The process shares this file description. Discard diagnostics of
        # completed frames instead of growing stderr for the whole session.
        if live and self.proc:
            self.errors.seek(0)
            self.errors.truncate()
        if not self.proc:
            self.proc = subprocess.Popen(self.args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=self.errors)
        proc = self.proc
        timer = Timer(render_timeout(), proc.kill)
        timer.start()
        try:
            proc.stdin.write(packet)
            proc.stdin.flush()
            header = proc.stdout.readline(65536)
            if not header:
                raise BrokenPipeError()
            # Require the exact, complete control line. A truncated object or
            # duplicate JSON keys must never authorize a second submission.
            if live and stage is None and header == b'{"error":"device_lost_before_submit"}\n':
                raise _IdleDeviceLoss("device_lost_before_submit")
            meta = json.loads(header)
            if (not isinstance(meta, dict) or type(meta.get('fallback')) is not bool
                    or meta.get('readback_bytes') != expected or (meta['fallback'] and not self.software)):
                raise ValueError('invalid WebGPU stream response')
            if stage is not None:
                stage.append(proc.stdout, expected)
                body = None
            else:
                body = (Readback(proc.stdout, expected) if expected > STREAM_BYTES
                        else proc.stdout.read(expected))
                if len(body) != expected:
                    raise BrokenPipeError()
            if meta.get('staged_pages'):
                try:
                    footer = proc.stdout.readline(65536)
                    if not footer:
                        raise BrokenPipeError()
                    stamp = json.loads(footer)
                    if not isinstance(stamp, dict) or stamp.get('complete') is not True:
                        raise ValueError('uncommitted GPU readback')
                    for k in ('compute_submissions', 'compute_dispatches', 'queue_waits', 'batch_size', 'gpu_profile'):
                        if k in stamp:
                            meta[k] = stamp[k]
                    meta['compute_readback_ms'] = stamp.get('compute_readback_ms')
                except BaseException:
                    if isinstance(body, Readback):
                        body.file.close()
                    raise
            if meta['fallback']:
                meta['compute_readback_ms'] = None
            return body, meta
        except BrokenPipeError as error:
            self.errors.seek(0)
            reason = self.errors.read(2048).decode(errors='replace').strip()
            raise ValueError(reason or 'WebGPU stream interrupted or timed out') from error
        finally:
            timer.cancel()
            timer.join()

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
            except BrokenPipeError:
                pass
            self.proc.stdout.close()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.proc = None
        self.errors.close()


class StillStream:
    """One bounded Photoreal stream, owned by a serial editing session."""

    def __init__(self):
        self.stream = None
        self.key = None
        self.adapter = None

    def probe(self, width, height, spp, size, software):
        # Only a successfully used, still-running instance can attest to
        # its own adapter. Never reuse this result for Auto or a new stream.
        if self.stream is not None:
            proc = self.stream.proc
            if (self.key == (width, height, spp, size, software)
                    and proc is not None and proc.poll() is None and self.adapter is not None):
                return self.adapter
            # Release the old buffers before probing for the new format.
            self.close()
        return probe_adapter()

    def close(self):
        self.key = None
        self.adapter = None
        if self.stream is not None:
            old, self.stream = self.stream, None
            old.close()

    def _open(self, key):
        self.close()
        width, height, spp, _, software = key
        self.stream = PhotoStream(width, spp, 1, software, height)
        self.stream.args.append("--live-reuse")
        self.key = key

    def push(self, packet, size, width, height, spp, software):
        # The shader fixes pixel stride at the first packet. A new guide
        # format, sampling budget or frame shape requires fresh buffers.
        key = (width, height, spp, size, software)
        body = None
        try:
            if self.key != key or self.stream is None:
                self._open(key)
            prior = self.adapter
            restarted = False
            try:
                body, meta = self.stream.push(packet, size)
            except _IdleDeviceLoss:
                if prior is None:
                    raise
                # Only the explicit pre-submit notification is retryable.
                # The original timer is cancelled and the old process closed
                # before creating a single replacement. Keep adapter checks.
                self._open(key)
                body, meta = self.stream.push(packet, size)
                restarted = True
            # Surface malformed replies via the ordinary live error channel.
            # The adapter description can legitimately be an empty string.
            if (not isinstance(meta, dict) or type(meta.get("fallback")) is not bool
                    or (meta["fallback"] and not software)
                    or not isinstance(meta.get("backend"), str) or not meta["backend"]
                    or not isinstance(meta.get("adapter"), str)):
                raise ValueError("invalid live WebGPU adapter metadata")
            current = Adapter(software=meta["fallback"], backend=meta["backend"], name=meta["adapter"])
            if prior is not None and current != prior:
                raise ValueError("WebGPU adapter changed during live render")
            if meta.keys() & {"stream_restarted", "stream_restart_reason", "stream_reused"}:
                raise ValueError("unexpected live WebGPU restart metadata")
            if restarted:
                meta = dict(meta, stream_restarted=True, stream_restart_reason="device_lost_before_submit")
            elif prior is not None and self.stream.proc is not None:
                meta = dict(meta, stream_reused=True)
            self.adapter = current
            return body, meta
        except BaseException:
            # Neither a short read nor a device loss may poison the next edit.
            if isinstance(body, Readback):
                body.file.close()
            self.close()
            raise
