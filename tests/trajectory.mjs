// Exercise the actual trajectory functions around the normalization boundary.
// Non-constant storage inputs are essential: WGSL constants are folded on the host.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { isSoftware } from '../examples/compute/kernel.mjs';

const path = new URL('../examples/compute/photo.wgsl', import.meta.url);
const api = await import(pathToFileURL(createRequire(path).resolve('webgpu')));
const backend = { darwin: 'metal', win32: 'd3d12' }[process.platform] ?? 'vulkan';
const gpu = api.create(['backend=' + backend]);
const adapter = await gpu.requestAdapter({ powerPreference: 'high-performance' });
assert(adapter && (process.argv.includes('--allow-software') || !isSoftware(adapter.info)));
const device = await adapter.requestDevice();
try {
  const values = [];
  for (let exponent = -32; exponent <= 32; ++exponent) {
    for (const mantissa of [0, 1, 2, 0x7ffffd, 0x7ffffe, 0x7fffff])
      values.push((127 + exponent) * 0x800000 + mantissa);
  }
  const bytes = new Uint32Array([0x31504750, ...values]);
  const data = new Float32Array(bytes.buffer, 4);
  const code = readFileSync(path, 'utf8') + `
    @compute @workgroup_size(1)
    fn boundaries(@builtin(global_invocation_id) tid: vec3u) {
      let x = scalar(tid.x+1u);
      let a = vec3f(1,1,1);
      let v = vec3f(x,-x,1.0);
      sums[tid.x] = vec4f(root32(x),inv32(x),inv32(-x),fixedDot(a,v));
    }
  `;
  device.pushErrorScope('validation');
  const module = device.createShaderModule({code});
  const errors = (await module.getCompilationInfo()).messages.filter(m => m.type === 'error');
  assert.deepEqual(errors.map(m => m.message), []);
  const pipeline = await device.createComputePipelineAsync({
    layout: 'auto', compute: { module, entryPoint: 'boundaries' },
  });
  const {GPUBufferUsage: usage, GPUMapMode} = api.globals;
  const size = data.length * 16;
  const input = device.createBuffer({size: bytes.byteLength, usage: usage.STORAGE | usage.COPY_DST});
  const result = device.createBuffer({size, usage: usage.STORAGE | usage.COPY_SRC});
  const copy = device.createBuffer({size, usage: usage.COPY_DST | usage.MAP_READ});
  device.queue.writeBuffer(input,0,bytes);
  const group = device.createBindGroup({layout:pipeline.getBindGroupLayout(0), entries:[
    {binding:0, resource:{buffer:input}}, {binding:2, resource:{buffer:result}},
  ]});
  const encoder = device.createCommandEncoder();
  const pass = encoder.beginComputePass();
  pass.setPipeline(pipeline);
  pass.setBindGroup(0,group);
  pass.dispatchWorkgroups(data.length);
  pass.end();
  encoder.copyBufferToBuffer(result,0,copy,0,size);
  device.queue.submit([encoder.finish()]);
  assert.equal(await device.popErrorScope(), null);
  await copy.mapAsync(GPUMapMode.READ);
  const output = new Float32Array(copy.getMappedRange());
  data.forEach((x,i) => {
    const expected = [Math.sqrt(x), 1/x, -1/x, 1];
    expected.forEach((value,j) =>
      assert.equal(output[4*i+j],Math.fround(value),`operation ${j}, input 0x${values[i].toString(16)}`));
  });
  copy.unmap();
  console.log('PASS', data.length, 'WebGPU trajectory boundary inputs');
} finally {
  device.destroy();
}
