// Optional, bounded full-frame film. Adaptive prefixes, shutter weights and
// both denoising guides stay on the device until the final float4 readback.
// Keep the paged pipeline as the default and for oversized or cutout scenes.
import { readFileSync } from 'node:fs';
import { elapsed } from './kernel.mjs';

const names = ['integrateFilm', 'estimateFilm', 'classifyFilm', 'compactFilm',
               'mergeFilm', 'filterFilm'];
const ms = t => Math.round(t*1000)/1000;

// PGP1: offsets in 32-bit words; one 8-word Ink and one 16-word texture
// descriptor for every palette entry. No static assumptions about later
// poses: recheck every packet even when its byte size did not change.
function features(bytes, packetFlags) {
  const materials = bytes.readUInt32LE(6*4);
  const textures = bytes.readUInt32LE(7*4);
  const maps = bytes.readUInt32LE(8*4);
  if (materials>textures || maps>bytes.length/4 || (textures-materials)%8 ||
      maps-textures !== 2*(textures-materials))
    throw Error('Invalid resident material table');
  let allowGlass = false, allowTextures = false;
  for (let m=materials, t=textures; m<textures; m+=8,t+=16) {
    if (bytes.readFloatLE(4*(m+5)) > 1) allowGlass = true;
    // Procedural pattern and colour, roughness and normal maps.
    for (let i=t+11;i<=t+14;i++) if (bytes.readUInt32LE(4*i)) allowTextures = true;
  }
  return { packetFlags, allowGlass: +allowGlass, allowTextures: +allowTextures,
           allowEnvironment: +!!bytes.readUInt32LE(15*4) };
}

async function kernels(device, code, constants) {
  const shader = code + '\n' + readFileSync(new URL('resident.wgsl', import.meta.url), 'utf8');
  const module = device.createShaderModule({ code: shader });
  const issues = (await module.getCompilationInfo()).messages.filter(m => m.type === 'error');
  if (issues.length) throw Error(issues.map(m => m.lineNum + ': ' + m.message).join('\n'));
  const bindings = device.createBindGroupLayout({
    entries: Array.from({ length: 8 }, (_, binding) => ({
      binding, visibility: 4, // GPUShaderStage.COMPUTE
      buffer: binding === 1 ? { type: 'uniform', hasDynamicOffset: true } :
        { type: binding === 0 || binding === 5 ? 'read-only-storage' : 'storage' },
    })),
  });
  const layout = device.createPipelineLayout({ bindGroupLayouts: [bindings] });
  const pipes = {};
  for (const entryPoint of names) {
    pipes[entryPoint] = await device.createComputePipelineAsync({
      layout, compute: { module, entryPoint, constants: entryPoint === 'integrateFilm' ? constants : {} },
    });
  }
  return { bindings, pipes };
}

export async function runResident({ device, usage, mode, profile, meta, code, width, height,
  batchSize, spp, slices, clock, stream, limit, write, uploadScene, check }) {
  const { queue } = device;
  const pixels = width*height;
  if (spp < 2 || pixels > 2560*1080 || pixels*48 > limit)
    throw Error('Film does not fit the resident path; use paged WebGPU');
  let bindings, pipes, specialization;
  const storage = size => device.createBuffer({
    size, usage: usage.STORAGE | usage.COPY_SRC | usage.COPY_DST,
  });
  const sums = storage(pixels*48), decisions = storage(pixels*12), poses = storage(pixels*32);
  const ping = storage(pixels*16), pong = storage(pixels*16), todo = storage(pixels*4+8);
  const readback = device.createBuffer({
    size: pong.size+4, usage: usage.COPY_DST | usage.MAP_READ,
  });
  const pitch = Math.max(64, device.limits.minUniformBufferOffsetAlignment);
  // At most 64 groups of 4 samples, 4 adaptive boundaries * 3 kernels,
  // 1 shutter merge and 3 filter stages. A slot is immutable until the
  // entire pose completes; queued submits cannot see later parameters.
  const params = device.createBuffer({ size: 80*pitch, usage: usage.UNIFORM | usage.COPY_DST });
  const slots = new Uint32Array(params.size/4);
  const budget = spp/slices;
  const groups = Math.ceil(pixels/64);
  let slice = 0, scene, previous, pair, compute, stats, adaptive, gpu;
  for await (const bytes of stream) {
    if (bytes.length < 208 || bytes.readUInt32LE(8) <= 48)
      throw Error('Incomplete resident Photoreal packet');
    const flags = bytes.readUInt32LE(192);
    if (!(flags & 2) || (flags & 16))
      throw Error('Resident film needs denoiser guides and no cutouts');
    const signature = features(bytes,flags);
    if (!pipes || (specialization && Object.keys(signature).some(k=>signature[k] !== specialization[k]))) {
      // At most two compilations: specialize the first packet and use the
      // generic path thereafter if a later pose changes feature classes.
      specialization = pipes ? null : signature;
      ({ bindings, pipes } = await kernels(device,code,specialization ?? {}));
      pair = null;
    }
    if (!slice) {
      compute = 0;
      adaptive = Boolean(flags & 65536);
      stats = { compute_submissions: 0, compute_dispatches: 0, queue_waits: 0, batch_size: batchSize };
      gpu = { upload_host_ms: 0, record_submit_host_ms: 0, periodic_wait_host_ms: 0,
              copy_and_wait_host_ms: 0, upload_scene_bytes: 0, gpu_to_host_bytes: 0 };
    }
    if (adaptive !== Boolean(flags & 65536) || (adaptive && bytes.length < 280))
      throw Error('Inconsistent noise options');
    const last = slice+1 === slices;
    const start = performance.now();
    if (!scene || scene.size !== bytes.length) {
      scene?.destroy();
      scene = storage(bytes.length);
      previous = null;
      pair = null;
    }
    if (!pair) {
      pair = [[pong,ping], [ping,pong]].map(([src,dst]) => device.createBindGroup({
        layout: bindings,
        entries: [scene, params, sums, decisions, poses, src, dst, todo].map((buffer,binding) => ({
          binding, resource: binding === 1 ? { buffer, size: 36 } : { buffer },
        })),
      }));
    }
    const upload = uploadScene(queue, scene, bytes, previous);
    previous = bytes;
    gpu.upload_scene_bytes += upload;
    gpu.upload_host_ms += elapsed(start);
    const recordStart = performance.now();
    const encoders = [];
    let encoder, index = 0;
    const dispatch = (name, first, end = 0, srcPing = false, compact = false) => {
      if (index*pitch >= params.size) throw Error('Too many resident dispatches');
      if (index % batchSize === 0) {
        encoder = device.createCommandEncoder();
        encoders.push(encoder);
      }
      if (!index) {
        // A fixed-sample pose accumulates into a fresh sum, not the
        // previous pose's normal/variance or radiance.
        encoder.clearBuffer(sums);
        if (!slice) {
          encoder.clearBuffer(decisions);
          encoder.clearBuffer(poses);
          encoder.clearBuffer(todo);
        }
      }
      if (name === 'compactFilm') encoder.clearBuffer(todo,0,4);
      const offset = index++*pitch;
      slots.set([width,first,end,Number(compact),pixels,0,slices,Math.ceil(Math.log2(spp)),height],offset/4);
      const pass = encoder.beginComputePass(clock?.stamp());
      pass.setPipeline(pipes[name]);
      pass.setBindGroup(0, pair[Number(srcPing)], [offset]);
      pass.dispatchWorkgroups(groups);
      pass.end();
    };
    for (let from=0, to=adaptive ? Math.min(16,budget) : budget;;) {
      for (let i=from; i<to; i+=4)
        dispatch('integrateFilm',slice+i*slices,Math.min(i+4,to)*slices,false,from>0);
      if (to === budget) break;
      dispatch('estimateFilm',to);
      dispatch('classifyFilm',to,0,true);
      dispatch('compactFilm',to);
      from = to;
      to = Math.min(2*to,budget);
    }
    dispatch('mergeFilm',budget,Number(last));
    if (last) {
      for (const step of [1,2,4]) dispatch('filterFilm',step,0,step!==2);
      encoder.copyBufferToBuffer(pong,0,readback,0,pong.size);
      encoder.copyBufferToBuffer(todo,4,readback,pong.size,4);
    }
    queue.writeBuffer(params,0,slots.buffer,0,index*pitch);
    for (const item of encoders) queue.submit([item.finish()]);
    gpu.record_submit_host_ms += elapsed(recordStart);
    stats.compute_submissions += encoders.length;
    stats.compute_dispatches += index;
    const wait = performance.now();
    let pixelsOut, taken;
    if (last) {
      await readback.mapAsync(mode.READ);
      const data = readback.getMappedRange();
      pixelsOut = Buffer.from(new Uint8Array(data,0,pong.size));
      taken = new DataView(data).getUint32(pong.size,true);
      readback.unmap();
      gpu.gpu_to_host_bytes += readback.size;
      gpu.copy_and_wait_host_ms += elapsed(wait);
    } else {
      await queue.onSubmittedWorkDone();
      stats.queue_waits++;
      gpu.periodic_wait_host_ms += elapsed(wait);
    }
    if (clock) await clock.drain();
    const error = await device.popErrorScope();
    if (error) throw Error(error.message);
    check();
    if (last && (taken < pixels*slices || taken > pixels*spp || (!adaptive && taken !== pixels*spp)))
      throw Error('Invalid resident sample ledger');
    if (profile && last) {
      for (const key in gpu) gpu[key] = ms(gpu[key]);
      gpu.compute_pass_gpu_ms = clock ? clock.finish() : null;
      stats.gpu_profile = gpu;
    }
    compute += elapsed(start);
    await write(JSON.stringify({ ...meta, ...stats, resident: true, pages: 1, page_bytes: sums.size,
      scene_bytes: scene.size, reused_scene: upload===192, scene_upload_bytes: upload,
      readback_bytes: last ? pong.size : 0, compute_readback_ms: meta.fallback || !last ? null : ms(compute),
      ...(adaptive && last ? { samples_taken: taken, mean_spp: taken/pixels } : {}) }) + '\n');
    if (last) {
      const chunk = 16 << 20;
      for (let at=0; at<pixelsOut.length; at+=chunk) await write(pixelsOut.subarray(at,at+chunk));
    }
    slice = (slice+1)%slices;
    device.pushErrorScope('validation');
  }
  if (slice) throw Error('Incomplete resident shutter');
}
