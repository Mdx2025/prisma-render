import * as T from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { attachCamera } from '../../viewer/camera.mjs';

const get = id => document.getElementById(id);
const canvas = get('view');
const still = get('still');
const live = get('live');
const controls = get('controls');
const status = get('status');
const detail = get('detail');
const play = get('play');
const cursor = get('cursor');
const wire = get('wire');
const pressed = (button, flag) => button.setAttribute('aria-pressed', String(flag));
let request;
let green = false;
let changeFinish;
function showPoster(interactive) {
  get('poster').hidden = interactive || green;
  get('greenPoster').hidden = interactive || !green;
}
function choose(flag) {
  if (green === flag) return;
  green = flag;
  get('download').hidden = green;
  get('greenDownload').hidden = !green;
  pressed(get('chrome'), !green);
  pressed(get('green'), green);
  canvas.parentElement.toggleAttribute('data-green', green);
  showPoster(!canvas.hidden);
  changeFinish?.();
}
get('green').onclick = () => choose(true);
get('chrome').onclick = () => choose(false);
function stop() {
  cancelAnimationFrame(request);
  request = undefined;
  play.textContent = 'Animar';
}
function mode(interactive, hint) {
  stop();
  canvas.hidden = !interactive;
  showPoster(interactive);
  controls.disabled = !interactive;
  pressed(still, !interactive);
  pressed(live, interactive);
  status.textContent = hint || (interactive ?
    'Arrastrá para girar. Usá dos dedos o la rueda para acercarte.' :
    'Imagen calculada por Prisma. Elegí Modelo 3D para explorar las piezas y mover la palanca.');
}
function fallback() {
  live.disabled = true;
  mode(false, 'La vista 3D necesita WebGL 2. Podés ver el render o descargar el GLB para abrirlo en otro visor.');
}
async function init() {
  const context = canvas.getContext('webgl2', { alpha: true, antialias: true });
  if (!context) return fallback();
  function load(id) {
    const bytes = Uint8Array.from(atob(get(id).href.split(',')[1]), c => c.charCodeAt(0));
    return new GLTFLoader().parseAsync(bytes.buffer, '');
  }
  const [{ scene: machine, animations }, alternate] = await Promise.all([
    load('download'), load('greenDownload'),
  ]);
  const surfaces = [];
  machine.traverse(node => {
    if (!node.isMesh) return;
    const other = alternate.scene.getObjectByName(node.name);
    surfaces.push({ node, original: { material:node.material, geometry:node.geometry },
      alternate: { material:other.material, geometry:other.geometry } });
  });
  const renderer = new T.WebGLRenderer({ canvas, context, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;
  const world = new T.Scene();
  // A dark studio with broad luminous cards and black flags. Avoid external HDRs.
  const room = new T.Scene();
  room.background = new T.Color(.024,.032,.038);
  function card(x,y,z,w,h,power,r,g,b) {
    const panel = new T.Mesh(new T.PlaneGeometry(w,h),
      new T.MeshBasicMaterial({ color: new T.Color(r*power,g*power,b*power) }));
    panel.position.set(x,y,z);
    panel.lookAt(0,0,0);
    room.add(panel);
  }
  card(-3,1,2,1.8,6,5,1,.9,.78);
  card(3,0,1,1,5,4,.84,.94,1);
  card(-1,1,-3,2,5,3,1,.78,.55);
  card(-.6,0,4,1.8,4,.8,.89,.92,1);
  card(0,4,0,6,5,3,1,.94,.9);
  card(0,-3,0,12,12,.28,.72,.82,.9);
  const generator = new T.PMREMGenerator(renderer);
  world.environment = generator.fromScene(room, .018).texture;
  generator.dispose();
  for (const panel of room.children) {
    panel.geometry.dispose();
    panel.material.dispose();
  }
  const key = new T.DirectionalLight(0xffedd6, 1.15);
  key.position.set(-3, 4, 2);
  world.add(machine, key, new T.HemisphereLight(0xfff4e7, 0x3f5263, .65));
  const mixer = new T.AnimationMixer(machine);
  const clip = animations[0];
  mixer.clipAction(clip).play();
  const camera = new T.OrthographicCamera(-1, 1, 1, -1, .01, 8);
  const center = new T.Vector3();
  const shifts = { frame: [0,-.06,0], tower: [0,.04,-.07], cup: [.02,0,.12],
    gauge: [-.09,.045,.035], group: [-.03,.045,.05], steam: [.08,0,-.02] };
  const base = machine.children.map(part => [part, part.position.clone()]);
  let span, elevation, azimuth;
  const controller = attachCamera(canvas, (w,h,zoom,x,y,yaw,pitch) => {
    if (canvas.hidden || !w || !h) return;
    const unit = span / (zoom * 640);
    const aspect = w / h;
    camera.left = -w * unit / 2 - x * span / 640;
    camera.right = camera.left + h * unit * aspect;
    camera.top = h * unit / 2 + y * span / 640;
    camera.bottom = camera.top - h * unit;
    camera.position.setFromSphericalCoords(2, Math.max(.02, Math.min(Math.PI-.02, Math.PI/2-elevation-pitch)), azimuth-yaw).add(center);
    camera.lookAt(center);
    camera.updateProjectionMatrix();
    const density = renderer.getPixelRatio();
    if (canvas.width !== Math.floor(w*density) || canvas.height !== Math.floor(h*density))
      renderer.setSize(w,h,false);
    renderer.render(world, camera);
  }, { width:640, height:640 });
  function frame() {
    const choice = detail.value;
    const full = choice === 'all' || choice === 'explode';
    for (const [part, origin] of base) {
      part.position.copy(origin);
      if (choice === 'explode') part.position.add(new T.Vector3(...shifts[part.name]));
      part.visible = full || part.name === choice || (choice === 'tray' && part.name === 'frame');
    }
    machine.getObjectByName('frame').traverse(node => {
      if (node.isMesh) node.visible = choice !== 'tray' || node.name === 'tray';
    });
    machine.getObjectByName('extract').visible = choice === 'all';
    machine.updateMatrixWorld(true);
    const box = new T.Box3().setFromObject(full ? machine : machine.getObjectByName(choice), true);
    box.getCenter(center);
    const size = box.getSize(new T.Vector3());
    span = Math.max(size.x, size.y, size.z)*1.33;
    if (choice === 'all') { center.set(.002,.145,.012); span=.42; }
    if (choice === 'explode') { center.set(.012,.14,.015); span=.59; }
    if (choice === 'group') { center.set(.03,.202,.125); span=.36; }
    elevation = choice === 'tray' ? 1.08 : choice === 'gauge' ? .04 : .27;
    azimuth = choice === 'gauge' ? .1 : (green && choice === 'all' ? -.5 : .54);
    controller.reset({ instant:true });
  }
  function pose(t) {
    cursor.value = t;
    get('seconds').textContent = Number(cursor.value).toFixed(2).replace('.',',') + ' s';
    mixer.setTime(t);
    controller.update();
  }
  function mesh(flag) {
    pressed(wire,flag);
    machine.traverse(node => { if (node.isMesh) node.material.wireframe = flag; });
    controller.update();
  }
  function reset() {
    stop();
    detail.value = 'all';
    pose(0);
    frame();
    mesh(false);
  }
  still.onclick = () => { if (!live.disabled) mode(false); };
  live.onclick = () => { mode(true); frame(); };
  get('reset').onclick = reset;
  detail.onchange = () => { stop(); frame(); };
  wire.onclick = () => mesh(wire.getAttribute('aria-pressed') !== 'true');
  cursor.oninput = () => { stop(); pose(Number(cursor.value)); };
  play.onclick = () => {
    if (request !== undefined) return stop();
    if (detail.value === 'tray') { detail.value = 'all'; frame(); }
    const start = performance.now() - Number(cursor.value)*1000;
    play.textContent = 'Pausar';
    function tick(t) {
      pose(((t-start)/1000 + clip.duration) % clip.duration);
      request = requestAnimationFrame(tick);
    }
    request = requestAnimationFrame(tick);
  };
  changeFinish = () => {
    for (const item of surfaces) Object.assign(item.node, green ? item.alternate : item.original);
    mesh(wire.getAttribute('aria-pressed') === 'true');
  };
  if (green) changeFinish();
  canvas.addEventListener('webglcontextlost', fallback);
  live.disabled = false;
  mode(false);
}
init().catch(error => { console.error(error); fallback(); });
