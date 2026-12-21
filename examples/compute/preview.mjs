// Package a local, single-file WebGPU demo. No Node WebGPU package or server needed.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

const output = process.argv[2];
if (!output || process.argv.length !== 3) throw Error('usage: node examples/compute/preview.mjs NEW_FILE.html');
const read = name => readFileSync(new URL(name, import.meta.url), 'utf8');
const encode = buffer => gzipSync(buffer).toString('base64');
const shaders = Object.fromEntries(['common', 'knot', 'atelier'].map(k => [k, read(k + '.wgsl')]));
shaders.atelier = read('transport.wgsl') + shaders.atelier;
const cases = [
  ['Knot', 'knot', 'A glazed trefoil under fixed studio lights.'],
  ['Amber', 'perfume', 'Thick glass, amber liquid and a fluted gold cap.', 19],
  ['Marine', 'perfume', 'Cooler glass studio with a finite lens aperture.', -26, 1, .12],
  ['Alloy', 'alloy', 'Three finishes with reflections between rings.'],
  ['Lens', 'lens', 'A glass sphere bends and inverts the grid.'],
];

function pack([name, subject, caption, yaw = 14, marine = 0, aperture = 0]) {
  const dir = mkdtempSync(join(tmpdir(), 'prisma-'));
  try {
    const knot = subject === 'knot';
    const [width, spp] = knot ? [512, 8] : [256, 32];
    const cpu = join(dir, 'cpu');
    const settings = { yaw, marine, aperture, density: 1, rough: .19 };
    if (knot) {
      execFileSync('build/knot', ['1', width, spp, cpu, '4'].map(String));
    } else {
      execFileSync('build/atelier', [subject, cpu, '--workers', '4', '--width', width, '--spp', spp,
        '--adaptive', '0', '--yaw', yaw, '--aperture', aperture, '--marine', marine].map(String));
    }
    const ppm = readFileSync(join(cpu, 'frame-000.ppm'));
    const header = Buffer.from(`P6\n${width} ${width}\n255\n`);
    if (!ppm.subarray(0, header.length).equals(header) || ppm.length !== width*width*3 + header.length)
      throw Error('Invalid CPU reference');
    const data = execFileSync('build/gpu-scene', [subject, '1', join(dir, 'gpu'), yaw, '0'].map(String),
      { maxBuffer: 64 * 1024 * 1024 });
    const obj = knot ? 'knot.obj' : 'model.obj';
    if (!readFileSync(join(cpu, obj)).equals(readFileSync(join(dir, 'gpu', obj))))
      throw Error('Mismatched geometry');
    return { name, caption, subject, settings, width, spp, triangles: data.readUInt32LE(4),
      reference: encode(ppm.subarray(header.length)), mesh: encode(data) };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
const scenes = cases.map(pack);
const gallery = ['amber', 'marine', 'light', 'polish', 'satin', 'alloy', 'lens', 'turn', 'sampling']
  .map(name => {
    const type = name === 'turn' ? 'webp' : 'png';
    const data = readFileSync(`benchmarks/atelier/images/${name}.${type}`);
    return 'data:image/' + type + ';base64,' + data.toString('base64');
  });
const html = read('preview.html')
  .replace('/* kernel */', () => read('kernel.mjs'))
  .replace('/* assets */', () => 'const assets=' + JSON.stringify({ scenes, shaders, gallery }) + ';');
writeFileSync(output, html, { flag: 'wx' });
console.log('Saved', output, Buffer.byteLength(html), 'bytes');
