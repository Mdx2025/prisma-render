// Optional offline WebGPU path. Run from the repository root after building gpu-scene.
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { create, globals } from 'webgpu';
import { parseArgs } from 'node:util';

import { elapsed, makeKernel, isSoftware } from './kernel.mjs';

function scene(subject, frames, dir, settings) {
  return execFileSync('./build/gpu-scene', [subject, String(frames), dir, String(settings.yaw), String(settings.light)],
    { maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'inherit'] });
}

async function render(draw, frames, width, dir) {
  const pixels = width * width;
  const header = Buffer.from(`P6\n${width} ${width}\n255\n`);
  const ppm = Buffer.alloc(header.length + pixels * 3);
  header.copy(ppm);
  const timeline = [];
  for (let frame = 0; frame < frames; ++frame) {
    const start = performance.now();
    const computeAndReadback = await draw(frame, bytes => {
      for (let i = 0, dest = header.length; i < pixels * 4; i += 4) {
        ppm[dest++] = bytes[i];
        ppm[dest++] = bytes[i + 1];
        ppm[dest++] = bytes[i + 2];
      }
    });
    const name = 'frame-' + String(frame).padStart(3, '0') + '.ppm';
    writeFileSync(join(dir, name), ppm, { flag: 'wx' });
    timeline.push({ frame, compute_readback_ms: computeAndReadback, wall_ms: elapsed(start) });
  }
  return timeline;
}

async function main() {
  const start = performance.now();
  const [subject, ...args] = process.argv.slice(2);
  const [frames, width, spp] = args.slice(0, 3).map(Number);
  const dir = args[3];
  const knot = subject === 'knot';
  if (!['knot', 'perfume', 'alloy', 'lens'].includes(subject) || !dir ||
      ![frames, width, spp].every((n, i) => /^[0-9]+$/.test(args[i]) &&
        Number.isInteger(n) && n >= 1 && n <= [360, 2048, 256][i]))
    throw Error('usage: node examples/compute/render.mjs knot|perfume|alloy|lens FRAMES WIDTH SPP NEW_DIRECTORY [options]');

  const limits = { yaw: [14, -360, 360], light: [0, -180, 180], rough: [.19, .01, .6],
    aperture: [0, 0, .5], density: [1, 0, 4], marine: [0, 0, 1] };
  const options = { 'allow-software': { type: 'boolean' } };
  if (!knot) for (const key of Object.keys(limits)) options[key] = { type: 'string' };
  // Match the CPU spelling (e.g. --yaw -26) as well as --yaw=-26.
  const flags = [];
  for (let i = 4; i < args.length; ++i) {
    if (args[i].startsWith('--') && !args[i].includes('=') && /^-[.0-9]/.test(args[i+1]))
      flags.push(args[i] + '=' + args[++i]);
    else flags.push(args[i]);
  }
  const { values } = parseArgs({ args: flags, options });
  const allowSoftware = values['allow-software'];
  const settings = {};
  for (const [key, [fallback, low, high]] of Object.entries(limits)) {
    const raw = values[key];
    const value = raw === undefined ? fallback : Number(raw);
    if ((raw !== undefined && !/^-?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(raw)) || !(value >= low && value <= high) ||
        (key === 'marine' && (!Number.isInteger(value) || (value && subject !== 'perfume'))))
      throw Error('Invalid --' + key);
    settings[key] = value;
  }

  const backend = process.platform === 'darwin' ? 'metal' : 'vulkan';
  const gpu = create(['backend=' + backend]);
  const adapter = await gpu.requestAdapter({ powerPreference: 'high-performance' });
  if (!adapter) throw Error('No ' + backend + ' adapter. Use the C++ renderer instead.');
  const { description, vendor, architecture } = adapter.info;
  const fallback = isSoftware(adapter.info);
  if (fallback && !allowSoftware)
    throw Error('Software adapter: use --allow-software only for validation, not hardware timings.');
  const device = await adapter.requestDevice();
  let failure;
  device.addEventListener('uncapturederror', e => { failure = e.error; });
  device.lost.then(info => { if (info.reason !== 'destroyed') failure = Error(info.message); });
  try {
    const source = name => readFileSync(new URL(name + '.wgsl', import.meta.url), 'utf8');
    const code = source('common') + (knot ? source('knot') : source('transport') + source('atelier'));
    const prepare = await makeKernel(device, globals, subject, code);
    const setup = elapsed(start);
    const exported = performance.now();
    const data = scene(subject, frames, dir, settings);
    const sceneTime = elapsed(exported);
    device.pushErrorScope('validation');
    const draw = prepare(data, frames, width, spp, settings);
    const timeline = await render(draw, frames, width, dir);
    const error = await device.popErrorScope();
    if (failure || error) throw failure || error;
    const report = { subject, settings: knot ? undefined : settings, backend, description, vendor, architecture, fallback, width, spp, frames,
      setup_ms: setup, scene_obj_ms: sceneTime, total_ms: elapsed(start), timeline };
    writeFileSync(join(dir, 'timings.json'), JSON.stringify(report, null, 2) + '\n', { flag: 'wx' });
    console.log(backend, description, fallback ? '(software)' : '', frames, 'frames:', report.total_ms, 'ms');
  } finally {
    device.destroy();
  }
}

main().catch(error => {
  console.error('Prisma:', error.message);
  process.exitCode = 1;
});
