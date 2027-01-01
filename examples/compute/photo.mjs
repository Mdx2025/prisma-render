// Native Dawn runner for the Studio Photoreal packet. Stdout is JSON, newline,
// then little-endian float32 RGB sums and luminance-squared sum for each pixel.
import { readFileSync } from 'node:fs';
import { Adaptive, Exposure } from './adaptive.mjs';
import { once } from 'node:events';
import { elapsed, isSoftware } from './kernel.mjs';

const backend = { darwin: 'metal', win32: 'd3d12' }[process.platform] ?? 'vulkan';

async function main() {
  const args = process.argv.slice(2);
  const probe = args[0] === '--probe';
  // Dynamic import lets the probe distinguish a missing native runtime from
  // an installed runtime that cannot discover a device.
  let api;
  try { api = await import('webgpu'); }
  catch (error) {
    if (probe) {
      console.log(JSON.stringify({ reason: `webgpu unavailable: ${error.code ?? error.message}` }));
      return;
    }
    throw error;
  }
  const gpu = api.create(['backend=' + backend]);
  const adapter = await gpu.requestAdapter({ powerPreference: 'high-performance' });
  const reason = `No ${backend} WebGPU adapter`;
  if (!adapter) {
    if (probe) { console.log(JSON.stringify({ reason })); return; }
    throw Error(reason);
  }
  const fallback = isSoftware(adapter.info);
  const meta = { backend, adapter: adapter.info.description ?? '', fallback,
    storage_limit_bytes: adapter.limits.maxStorageBufferBindingSize,
    buffer_limit_bytes: adapter.limits.maxBufferSize };
  if (probe) { console.log(JSON.stringify(meta)); return; }
  if (fallback && !args.includes('--allow-software')) {
    throw Error('Software adapter: use --allow-software for validation only');
  }
  const [width, spp] = args.slice(0, 2).map(Number);
  const flag = args.indexOf('--height');
  const height = flag < 0 ? width : Number(args[flag+1]);
  if (!Number.isInteger(height) || height < 1 || height > 8192 ||
      !Number.isInteger(width) || width < 1 || width > 8192 ||
      !Number.isInteger(spp) || spp < 1 || spp > 256) throw Error('Invalid Photoreal GPU budget');
  const streaming = args.includes('--stream');
  const slices = streaming ? Number(args[args.indexOf('--stream')+1]) : 1;
  if (!Number.isInteger(slices) || slices < 1 || spp % slices) throw Error('Invalid shutter slices');
  const limit = Math.min(adapter.limits.maxStorageBufferBindingSize, adapter.limits.maxBufferSize);
  const pageKiB = Number(process.env.PRISMA_WEBGPU_PAGE_KIB ?? 65536);
  if (!Number.isInteger(pageKiB) || pageKiB < 1 || pageKiB > 65536)
    throw Error('PRISMA_WEBGPU_PAGE_KIB must be an integer from 1 to 65536');
  const pixels = width * height;
  const batchSize = Number(process.env.PRISMA_WEBGPU_BATCH ?? 16);
  if (!Number.isInteger(batchSize) || batchSize < 1 || batchSize > 64)
    throw Error('PRISMA_WEBGPU_BATCH must be an integer from 1 to 64');
  // Some software drivers fail after a long series of submissions. Diagnostic
  // band jobs keep global pixel indices (and hence sampling) in a fresh device.
  let firstPixel = 0, endPixel = pixels;
  const band = args.indexOf('--band');
  if (band >= 0) {
    firstPixel = Number(args[band+1]);
    endPixel = Number(args[band+2]);
    if (!streaming || !args.includes('--pages') || slices !== 1 || !fallback ||
        !Number.isInteger(firstPixel) || !Number.isInteger(endPixel) ||
        firstPixel < 0 || firstPixel >= endPixel || endPixel > pixels)
      throw Error('Invalid software validation band');
  }
  const profile = !fallback && args.includes('--profile');
  const timestamps = profile && adapter.features.has('timestamp-query');
  const device = await adapter.requestDevice({
    requiredFeatures: timestamps ? ['timestamp-query'] : [], requiredLimits: {
    maxStorageBufferBindingSize: limit, maxBufferSize: limit,
  } });
  let failure;
  device.addEventListener('uncapturederror', e => { failure = e.error; });
  let loss;
  device.lost.then(info => {
    if (info.reason !== 'destroyed' && !failure) {
      loss = failure = Error(info.message || 'Device lost');
    }
  });
  try {
    const { GPUBufferUsage: usage, GPUMapMode } = api.globals;
    const { queue } = device;
    const clock = timestamps ? new PassClock(device, usage, GPUMapMode) : null;
    let uploadMs = 0, recordMs = 0, waitMs = 0, readMs = 0, uploadBytes = 0, copyBytes = 0;
    device.pushErrorScope('validation');
    const code = readFileSync(new URL('photo.wgsl', import.meta.url), 'utf8');
    if (args.includes('--resident')) {
      if (!streaming || band >= 0)
        throw Error('Resident resolution needs a full take');
      const { runResident } = await import('./resident.mjs');
      return await runResident({ device, usage, mode: GPUMapMode, profile, meta, code, width, height,
        batchSize, spp, slices, clock, stream: packets(true,limit), limit, write, uploadScene,
        check: () => { if (failure) throw failure; } });
    }
    const module = device.createShaderModule({ code });
    const messages = (await module.getCompilationInfo()).messages.filter(m => m.type === 'error');
    if (messages.length) throw Error(messages.map(m => `${m.lineNum}:${m.linePos}: ${m.message}`).join('\n'));
    const pipeline = await device.createComputePipelineAsync({
      layout: 'auto', compute: { module, entryPoint: 'main' },
    });
    // Commands submitted together must not share a mutable uniform: otherwise
    // every dispatch observes the last pixel range in the batch.
    const pitch = Math.max(64, device.limits.minUniformBufferOffsetAlignment);
    const params = device.createBuffer({ size: batchSize*pitch, usage: usage.UNIFORM | usage.COPY_DST });
    const slots = new Uint32Array(params.size/4);
    let scene, sums, readback, groups, rowBytes, pagePixels, scratch, previous, exposure;
    let slice = 0, compute = 0, submissions = 0, waits = 0, dispatches = 0;
    for await (const bytes of packets(streaming, limit)) {
      // A previous still completed and no work has started on this one.
      // Never advise replay after submission or for a validation error.
      if (previous && loss && failure === loss && slices === 1 && args.includes('--live-reuse')) {
        await write(JSON.stringify({ error: 'device_lost_before_submit' }) + '\n');
        return;
      }
      if (bytes.readUInt32LE(8) > 48 && bytes.length < 208) throw Error('Incomplete PGP1 options');
      const guided = bytes.readUInt32LE(8) > 48 && (bytes.readUInt32LE(192) & 2);
      const stride = guided ? 48 : 16;
      if (!sums) {
        rowBytes = stride;
        // One bounded storage binding, even for 8K. For multi-page shutters,
        // keep accumulated pages on the host between poses, not all in VRAM.
        pagePixels = Math.min(endPixel-firstPixel, Math.floor(Math.min(limit,pageKiB*1024)/stride));
        if (!pagePixels) throw Error('Insufficient storage for Photoreal');
        const size = pagePixels*stride;
        sums = device.createBuffer({ size, usage: usage.STORAGE | usage.COPY_SRC | usage.COPY_DST });
        readback = device.createBuffer({ size, usage: usage.COPY_DST | usage.MAP_READ });
        if (slices > 1 && pagePixels < pixels) scratch = Buffer.allocUnsafe(pixels*stride);
      }
      if (rowBytes !== stride) throw Error('Changed denoiser guides in sequence');
      if (!slice) {
        compute = submissions = waits = dispatches = 0;
        uploadMs = recordMs = waitMs = readMs = uploadBytes = copyBytes = 0;
      }
      const start = performance.now();
      if (!scene || scene.size !== bytes.length) {
        scene?.destroy();
        scene = device.createBuffer({ size: bytes.length, usage: usage.STORAGE | usage.COPY_DST });
        groups = Array.from({ length: batchSize }, (_, i) => device.createBindGroup({
          layout: pipeline.getBindGroupLayout(0),
          entries: [{ binding: 0, resource: { buffer: scene } },
                    { binding: 1, resource: { buffer: params, offset: i*pitch, size: 36 } },
                    { binding: 2, resource: { buffer: sums } }],
        }));
        previous = null;
      }
      // The small camera header always travels. On a changing pose retain
      // byte-identical blocks of geometry, tables, materials and textures.
      const upload = uploadScene(queue, scene, bytes, previous);
      uploadBytes += upload;
      if (profile) uploadMs += performance.now() - start;
      if (streaming) previous = bytes;
      const uniform = new Uint32Array([width,0,0,0,0,0,slices,Math.ceil(Math.log2(spp)),height]);
      const last = slice+1 === slices;
      let encoder, pending = 0;
      function flush() {
        if (!pending) return;
        queue.writeBuffer(params, 0, slots.buffer, 0, pending*pitch);
        queue.submit([encoder.finish()]);
        submissions++;
        pending = 0;
      }
      const adaptive = bytes.readUInt32LE(8) > 48 && (bytes.readUInt32LE(192) & 65536)
        ? new Adaptive(width, spp, stride, bytes, height, slices) : null;
      if (!slice) exposure = adaptive && slices > 1 ? new Exposure(pixels, stride) : null;
      if (slices > 1 && !!exposure !== !!adaptive) throw Error('Changed shutter sampling mode');
      // With a single uniform exposure, each page is final as soon as it
      // comes back. Stage it in Python instead of allocating a second 3 GiB
      // frame here. Only a successful footer commits the staged readback.
      if (band >= 0 && adaptive) throw Error('Adaptive sampling needs all neighbouring pixels');
      const direct = band >= 0 || streaming && args.includes('--pages') && slices === 1 && !adaptive && pixels > pagePixels;
      const output = (last || adaptive) && !direct ? (scratch ?? Buffer.allocUnsafe(pixels*stride)) : scratch;
      const info = { ...meta, pages: Math.ceil((endPixel-firstPixel)/pagePixels),
        ...(band >= 0 ? { first_pixel: firstPixel, end_pixel: endPixel } : {}), page_bytes: pagePixels*stride,
        scene_bytes: scene.size, reused_scene: Boolean(previous) && upload === 192, scene_upload_bytes: upload };
      if (direct) await write(JSON.stringify({ ...info, readback_bytes: (endPixel-firstPixel)*stride,
        staged_pages: true }) + '\n');
      let begin = slice, until = adaptive ? Math.min(16*slices,spp) : spp;
      for (;;) {
        for (let page = firstPixel; page < endPixel; page += pagePixels) {
          const stop = Math.min(page+pagePixels,endPixel);
          uniform[5] = page;
          if (begin > slice && adaptive) queue.writeBuffer(sums,0,output.subarray(page*stride,stop*stride));
          else if (!adaptive && scratch && slice) queue.writeBuffer(sums,0,scratch.subarray(page*stride,stop*stride));
          let recording = profile && performance.now();
          for (let base = page; base < stop; base += 16384) {
            const end = Math.min(base+16384,stop);
            uniform[3] = base;
            uniform[4] = end;
            for (let first = begin; first < until; first += 4*slices) {
              uniform[1] = first;
              uniform[2] = Math.min(first+4*slices,until);
              if (!pending) encoder = device.createCommandEncoder();
              slots.set(uniform, pending*pitch/4);
              const pass = encoder.beginComputePass(clock?.stamp());
              pass.setPipeline(pipeline);
              pass.setBindGroup(0, groups[pending]);
              pass.dispatchWorkgroups(Math.ceil((end-base)/64));
              pass.end();
              dispatches++;
              if (++pending === batchSize) {
                flush();
                // Bound queued work, especially on software devices with watchdogs.
                const wait = submissions % (fallback ? 1 : 4) === 0;
                const resolve = clock && clock.remaining() < 2*batchSize;
                if (wait || resolve) {
                  const tick = profile && performance.now();
                  if (profile) recordMs += tick - recording;
                  if (resolve) await clock.drain();
                  else await queue.onSubmittedWorkDone();
                  if (profile) {
                    recording = performance.now();
                    waitMs += recording - tick;
                  }
                  waits++;
                }
                if (failure) throw failure;
              }
            }
          }
          flush();
          if (profile) recordMs += performance.now() - recording;
          if (clock && clock.remaining() < 2*batchSize) await clock.drain();
          if (output || direct) {
            const beginCopy = profile && performance.now();
            const length = (stop-page)*stride;
            const encoder = device.createCommandEncoder();
            encoder.copyBufferToBuffer(sums, 0, readback, 0, length);
            queue.submit([encoder.finish()]);
            await readback.mapAsync(GPUMapMode.READ,0,length);
            copyBytes += length;
            const data = new Uint8Array(readback.getMappedRange(0,length));
            if (direct) {
              const copy = Buffer.from(data);
              readback.unmap();
              if (profile) readMs += performance.now() - beginCopy;
              await write(copy);
            } else {
              output.set(data,page*stride);
              readback.unmap();
              if (profile) readMs += performance.now() - beginCopy;
            }
          }
        }
        if (!adaptive || until === spp || !adaptive.extend(output,until/slices)) break;
        begin = until+slice;
        until = Math.min(2*until,spp);
      }
      let counts = adaptive?.finish(output,spp/slices);
      if (exposure) counts = exposure.add(output, adaptive, slices, last);
      const taken = exposure?.samples ?? adaptive?.samples;
      if (!last) {
        await queue.onSubmittedWorkDone();
        waits++;
      }
      const queueStats = { compute_submissions: submissions, compute_dispatches: dispatches,
                           queue_waits: waits, batch_size: batchSize };
      if (clock && last) await clock.drain();
      if (profile && last) {
        const ms = t => Math.round(t*1000)/1000;
        queueStats.gpu_profile = {
          upload_host_ms: ms(uploadMs), record_submit_host_ms: ms(recordMs),
          periodic_wait_host_ms: ms(waitMs), copy_and_wait_host_ms: ms(readMs),
          compute_pass_gpu_ms: clock ? clock.finish() : null,
          upload_scene_bytes: uploadBytes, gpu_to_host_bytes: copyBytes,
        };
      }
      const error = await device.popErrorScope();
      if (failure || error) throw failure || error;
      // Never charge an inter-slice wait for the next CPU pose to the GPU.
      compute += elapsed(start);
      const compute_readback_ms = fallback || !last ? null : Math.round(compute*1000)/1000;
      if (direct) {
        await write(JSON.stringify({ complete: true, ...queueStats, compute_readback_ms }) + '\n');
      } else {
        await write(JSON.stringify({ ...info, ...queueStats, readback_bytes: last ? output.length+(counts?.length ?? 0) : 0,
          ...(adaptive && last ? { samples_taken: taken, mean_spp: taken/pixels } : {}),
          compute_readback_ms }) + '\n');
      }
      if (last && !direct) {
        const chunk = 16 << 20;
        for (let at = 0; at < output.length; at += chunk)
          await write(output.subarray(at,at+chunk));
        if (counts) await write(counts);
      }
      slice = (slice+1)%slices;
      if (streaming) device.pushErrorScope('validation');
    }
    if (slice) throw Error('Incomplete shutter');
  } finally {
    device.destroy();
  }
}

// Optional pass timestamps: measure shader work separately from the host
// waits it overlaps. Query resolution is bounded and off in benchmark runs.
class PassClock {
  constructor(device, usage, mode) {
    this.device = device;
    this.mode = mode;
    this.count = 2048;
    this.cursor = 0;
    this.ns = 0n;
    this.queries = device.createQuerySet({ type: 'timestamp', count: this.count });
    this.result = device.createBuffer({ size: 8*this.count, usage: usage.QUERY_RESOLVE | usage.COPY_SRC });
    this.copy = device.createBuffer({ size: 8*this.count, usage: usage.MAP_READ | usage.COPY_DST });
  }
  remaining() { return this.count - this.cursor; }
  stamp() {
    return { timestampWrites: { querySet: this.queries, beginningOfPassWriteIndex: this.cursor++,
                                endOfPassWriteIndex: this.cursor++ } };
  }
  async drain() {
    if (!this.cursor) return;
    const encoder = this.device.createCommandEncoder();
    encoder.resolveQuerySet(this.queries, 0, this.cursor, this.result, 0);
    encoder.copyBufferToBuffer(this.result, 0, this.copy, 0, 8*this.cursor);
    this.device.queue.submit([encoder.finish()]);
    await this.copy.mapAsync(this.mode.READ, 0, 8*this.cursor);
    const values = new BigUint64Array(this.copy.getMappedRange(0,8*this.cursor));
    for (let i = 0; i < values.length; i += 2) {
      if (values[i+1] < values[i]) this.invalid = true;
      else this.ns += values[i+1] - values[i];
    }
    this.copy.unmap();
    this.cursor = 0;
  }
  finish() {
    const value = this.invalid || !this.ns ? null : Number(this.ns/1000n)/1000;
    this.ns = 0n;
    this.invalid = false;
    return value;
  }
}

// Limit the number of driver calls even for alternating dirty/clean blocks.
// Adjacent changes share one write. Equality is exact, never a lossy checksum.
function uploadScene(queue, scene, bytes, previous) {
  if (!previous) {
    queue.writeBuffer(scene, 0, bytes);
    return bytes.length;
  }
  const block = Math.max(16384, Math.ceil(bytes.length/(4*128))*4);
  let from = 0, written = 0;
  for (let i = 192; i < bytes.length; i += block) {
    if (!previous.subarray(i,i+block).equals(bytes.subarray(i,i+block))) {
      if (from < 0) from = i;
    } else if (from >= 0) {
      queue.writeBuffer(scene, from, bytes.subarray(from,i));
      written += i-from;
      from = -1;
    }
  }
  if (from >= 0) {
    queue.writeBuffer(scene, from, bytes.subarray(from));
    written += bytes.length-from;
  }
  return written;
}

async function write(data) {
  if (!process.stdout.write(data)) await once(process.stdout,'drain');
}

// PGP1 carries its own word count. Never concatenate the whole animation.
async function* packets(streaming, limit) {
  let packet = Buffer.alloc(8), used = 0, count = 0;
  for await (const chunk of process.stdin) {
    let pos = 0;
    while (pos < chunk.length) {
      const n = Math.min(packet.length-used,chunk.length-pos);
      chunk.copy(packet,used,pos,pos+n);
      used += n;
      pos += n;
      if (used !== packet.length) continue;
      if (used === 8) {
        const length = 4*packet.readUInt32LE(4);
        if (packet.readUInt32LE(0) !== 0x31504750 || length < 192 || length > limit)
          throw Error('Invalid PGP1 packet or storage exceeds adapter limits');
        const body = Buffer.allocUnsafe(length);
        packet.copy(body);
        packet = body;
      } else {
        if (++count > 1 && !streaming) throw Error('Unexpected extra PGP1 packet');
        yield packet;
        packet = Buffer.alloc(8);
        used = 0;
      }
    }
  }
  if (used || !count) throw Error('Incomplete PGP1 packet');
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
