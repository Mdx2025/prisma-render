// Build only from the repository's two scenes. No network fetches or server.
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import validator from 'gltf-validator';
import { Box3, Vector3, AnimationMixer } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import assert from 'node:assert/strict';

if (process.argv.length !== 3) throw Error('usage: node benchmarks/espresso/package.mjs NEW_DIRECTORY');
const file = path => fileURLToPath(new URL(path, import.meta.url));
const output = resolve(process.argv[2]);
mkdirSync(output);
const patch = readFileSync(file('finish.jsonl'), 'utf8').split('\n')[0];
const poses = [0, .615, 2.5, 3.75];

// Compare every animated solid, not only the root or the end keyframes.
// GLB units are metres, Studio reports the world-space bounds in millimetres.
function checkPose(scene, inspection) {
  scene.updateMatrixWorld(true);
  const point = new Vector3();
  const box = new Box3();
  const covered = new Set();
  scene.traverse(node => {
    if (!node.isMesh) return;
    const name = node.userData.name || node.name;
    assert.equal(node.material.name, inspection.parts_by_name[name], name);
    const positions = node.geometry.attributes.position;
    box.makeEmpty();
    for (let i = 0; i < positions.count; ++i)
      box.expandByPoint(point.fromBufferAttribute(positions, i).applyMatrix4(node.matrixWorld));
    const expected = inspection.part_bounds_mm[name];
    const values = [...box.min.toArray(), ...box.max.toArray()];
    values.forEach((x, axis) => assert.ok(Math.abs(x*1000 - expected[axis]) < .0005,
      name + ' bound ' + axis + ' at ' + inspection.time + ' s'));
    covered.add(name);
  });
  assert.equal(covered.size, inspection.parts);
}

async function variant(name, image, edit) {
  const path = resolve(output, name + '.glb');
  const commands = [...(edit ? [patch] : []), JSON.stringify({ export: path }),
    ...poses.flatMap(time => [JSON.stringify({ time }), JSON.stringify({ inspect:true })])];
  const reply = execFileSync(file('../../prisma'), ['live', file('espresso.json')], {
    input: commands.join('\n') + '\n', encoding: 'utf8',
  }).trim().split('\n').map(line => JSON.parse(line));
  assert.equal(reply.length, commands.length + 1);
  for (const result of reply) assert.ok(result.ok, result.error);
  if (edit) assert.equal(reply[1].bvh, 'reuse');

  const bytes = readFileSync(path);
  const png = readFileSync(file(image));
  assert.equal(png.toString('hex', 0, 8), '89504e470d0a1a0a');
  assert.equal(png.readUInt32BE(16), 1440);
  assert.equal(png.readUInt32BE(20), 1440);
  const report = await validator.validateBytes(bytes);
  const issues = report.issues;
  assert.equal(issues.numErrors + issues.numWarnings, 0, JSON.stringify(issues));
  const { scene, animations } = await new GLTFLoader().parseAsync(
    bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length), '');
  const bounds = new Box3().setFromObject(scene, true);
  const materials = new Set();
  const meshes = new Map();
  let triangles = 0;
  scene.traverse(node => {
    if (!node.isMesh) return;
    meshes.set(node.name, node.geometry);
    triangles += node.geometry.index.count / 3;
    materials.add(node.material);
  });
  const parts = meshes.size;
  assert.equal(parts, reply[0].parts);
  assert.equal(triangles, reply[0].triangles);
  assert.ok(parts >= 127 && materials.size >= 14);
  assert.ok(Math.abs(bounds.min.z + .14) < .00001 && Math.abs(bounds.min.y) < .00001);
  assert.ok(bounds.max.y > .3 && bounds.max.y < .35);
  assert.equal(animations[0].duration, 4);
  const mixer = new AnimationMixer(scene);
  mixer.clipAction(animations[0]).play();
  const moving = ['lever', 'pointer'].map(key => scene.getObjectByName(key));
  const before = moving.map(node => node.quaternion.clone());
  const liquid = scene.getObjectByName('liquid');
  const startLevel = liquid.position.y;
  mixer.setTime(2.5);
  assert.ok(liquid.position.y - startLevel > .003);
  moving.forEach((node, i) => assert.ok(node.quaternion.angleTo(before[i]) > .5));
  mixer.setTime(4);
  assert.ok(Math.abs(liquid.position.y - startLevel) < .00001);
  moving.forEach((node, i) => assert.ok(node.quaternion.angleTo(before[i]) < .001));
  const inspections = reply.filter(row => row.part_bounds_mm);
  assert.equal(inspections.length, poses.length);
  for (const [i, time] of poses.entries()) {
    mixer.setTime(time);
    const inspection = inspections[i];
    assert.equal(inspection.time, time);
    checkPose(scene, inspection);
  }
  console.log(JSON.stringify({ name, parts, triangles, poses, materials: materials.size,
    errors: issues.numErrors, warnings: issues.numWarnings,
    notes: [...new Set(issues.messages.map(m => m.code))] }));
  const stats = parts + ' piezas · ' + materials.size + ' materiales · ' +
    triangles.toLocaleString('es-ES') + ' triángulos';
  return { meshes, stats, poster: png.toString('base64'), model: bytes.toString('base64') };
}

const chrome = await variant('Espresso', 'hero.png', false);
const green = await variant('Lacquer', 'lacquer.png', true);
assert.equal(chrome.stats, green.stats);
for (const [name, geometry] of chrome.meshes) {
  const other = green.meshes.get(name);
  assert.deepEqual(other.index.array, geometry.index.array);
  for (const key of ['position', 'normal'])
    assert.deepEqual(other.attributes[key].array, geometry.attributes[key].array);
}
const result = await build({
  entryPoints: [file('view.mjs')], bundle: true, minify: true,
  platform: 'browser', format: 'iife', write: false, legalComments: 'inline',
});
const license = readFileSync(file('node_modules/three/LICENSE'), 'utf8');
const html = readFileSync(file('view.html'), 'utf8')
  .replace('POSTER_BYTES', chrome.poster)
  .replace('MODEL_BYTES', chrome.model)
  .replace('GREEN_POSTER', green.poster)
  .replace('GREEN_MODEL', green.model)
  .replace('PART_STATS', chrome.stats)
  .replace('BUNDLE_CODE', () => '/* ' + license + ' */\n' + result.outputFiles[0].text.replace(/<\/script/gi, '<\\/script'));
writeFileSync(resolve(output, 'Prisma-Espresso.html'), html, { flag: 'wx' });
