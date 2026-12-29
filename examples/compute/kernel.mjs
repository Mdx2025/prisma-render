// Same WGSL, scene stream and dispatch code in Node and in the offline browser demo.
export const elapsed = start => Math.round((performance.now() - start) * 1000) / 1000;

function unpack(bytes, frames, studioMode) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let offset = 16;
  function read(size) {
    offset += size;
    if (offset > bytes.length) throw Error('Incomplete scene stream');
    return bytes.subarray(offset - size, offset);
  }
  const nodes = read(view.getUint32(0, true) * 32);
  const triangles = read(view.getUint32(4, true) * 96);
  const lights = read(view.getUint32(8, true) * 80);
  const studio = read(32);
  const rotations = read(frames * 48);
  const objects = studioMode ? read(bytes.length - offset) : null;
  if (bytes.length !== offset || view.getUint32(12, true) !== frames)
    throw Error('Unexpected scene format; rebuild gpu-scene');
  return { nodes, triangles, lights, studio, rotations, objects };
}

export function isSoftware(info) {
  return !!info.isFallbackAdapter || /swiftshader|llvmpipe|lavapipe|software/i.test(
    [info.description, info.vendor, info.architecture].join(' '));
}

// Allocate once per scene. The caller owns the device and destroys it on exit.
export async function makeKernel(device, api, subject, code) {
  const { GPUBufferUsage: usage, GPUMapMode } = api;
  const { queue } = device;
  const module = device.createShaderModule({ code });
  const pipeline = await device.createComputePipelineAsync({
    layout: 'auto', compute: { module, entryPoint: 'main', constants: subject === 'knot' || subject === 'studio' ? {} : {
      alloy: subject === 'alloy' ? 1 : 0, grid: subject === 'lens' ? 1 : 0,
    } },
  });
  function upload(bytes) {
    const buffer = device.createBuffer({ size: bytes.length, usage: usage.STORAGE | usage.COPY_DST });
    queue.writeBuffer(buffer, 0, bytes);
    return buffer;
  }

  return function prepare(bytes, frames, width, spp, settings) {
    const data = unpack(bytes, frames, subject === 'studio');
    const height = settings.height ?? width;
    const pixels = width * height;
    const params = device.createBuffer({ size: 128, usage: usage.UNIFORM | usage.COPY_DST });
    const sums = device.createBuffer({ size: pixels * 16, usage: usage.STORAGE });
    const output = device.createBuffer({ size: pixels * 4, usage: usage.STORAGE | usage.COPY_SRC });
    const readback = device.createBuffer({ size: pixels * 4, usage: usage.MAP_READ | usage.COPY_DST });
    const buffers = [upload(data.nodes), upload(data.triangles), upload(data.lights), params, sums, output];
    if (data.objects) buffers.push(upload(data.objects));
    const group = device.createBindGroup({
      layout: pipeline.getBindGroupLayout(0),
      entries: buffers.map((buffer, binding) => ({ binding, resource: { buffer } })),
    });
    const uniforms = new Uint8Array(128);
    const view = new DataView(uniforms.buffer);
    uniforms.set(data.studio);
    view.setUint32(80, width, true);
    view.setUint32(112, height, true);
    view.setFloat32(96, settings.rough, true);
    view.setFloat32(100, settings.aperture, true);
    view.setFloat32(104, settings.density, true);
    view.setUint32(108, settings.marine, true);

    // Pixels are RGBx. The consumer must read or copy them before unmap().
    return async function draw(frame, consume, progress) {
      if (!Number.isInteger(frame) || frame < 0 || frame >= frames) throw Error('Invalid frame index');
      const start = performance.now();
      uniforms.set(data.rotations.subarray(frame * 48, (frame + 1) * 48), 32);
      // Only Studio opts into intermediate readbacks at 1, 4, 16, 64 spp.
      let milestone = progress ? 1 : spp;
      for (let j = 0; j < spp;) {
        const end = Math.min(j + 4, milestone);
        const checkpoint = end === milestone && end < spp;
        view.setUint32(92, checkpoint ? 0 : spp, true);
        view.setUint32(84, j, true);
        view.setUint32(88, end, true);
        queue.writeBuffer(params, 0, uniforms);
        const encoder = device.createCommandEncoder();
        const pass = encoder.beginComputePass();
        pass.setPipeline(pipeline);
        pass.setBindGroup(0, group);
        pass.dispatchWorkgroups(Math.ceil(width / 8), Math.ceil(height / 8));
        pass.end();
        if (end === milestone) encoder.copyBufferToBuffer(output, 0, readback, 0, pixels * 4);
        queue.submit([encoder.finish()]);
        j = end;
        if (end !== milestone) continue;
        await readback.mapAsync(GPUMapMode.READ);
        const ms = elapsed(start);
        try {
          const rgba = new Uint8Array(readback.getMappedRange());
          if (checkpoint) progress(rgba, end);
          else consume(rgba);
        } finally {
          readback.unmap();
        }
        if (!checkpoint) return ms;
        milestone = Math.min(spp, milestone * 4);
      }
    };
  };
}
