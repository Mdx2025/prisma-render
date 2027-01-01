// Inlined by studio/campaign/inspector.py, next to the shared camera module.
// Each track owns a real simulation, not a scaled or time-warped animation.
const el = (id) => document.getElementById(id);
const slider = document.querySelector("input[type=range]");
const canvas = el("view");
const enabled = (id) => el(id).getAttribute("aria-pressed") === "true";
const press = (id, on) => el(id).setAttribute("aria-pressed", String(on));
const massIds = ["normal", "light", "heavy"];

async function unpack(track, id) {
  const bytes = Uint8Array.from(atob(el("mesh" + id).textContent), (c) => c.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  const data = await new Response(stream).arrayBuffer();
  const [columns, rows, points, triangles] = track.shape;
  track.product = new Float32Array(data, 0, 3 * points);
  track.faces = new Uint32Array(data, points * 12, 3 * triangles);
  let last;
  for (const sample of track.frames) {
    const values = new Int16Array(data, sample.grid, columns * rows * 4);
    if (last) for (let i = 0; i < values.length; i++) values[i] += last[i];
    last = sample.values = values;
    if (sample.particles) {
      sample.drops = new Int16Array(data, sample.grid + values.byteLength, sample.particles * 3);
    }
  }
  // Drop the pre-roll reference when the film opens on independent inserts.
  if (track.frames.length > 1 && track.frames[1].frame > track.stride) track.frames.shift();
}

function pipeline(gl) {
  const program = gl.createProgram();
  function compile(type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, "#version 300 es\nprecision highp float;\nprecision highp int;\n" + source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  compile(
    gl.VERTEX_SHADER,
    `
    layout(location=0) in vec4 point;
    uniform vec3 origin, target;
    uniform mat3 basis, view;
    uniform vec2 pan, scale;
    uniform float quantum, depth, dotSize;
    uniform int layer;
    out vec3 v;
    out float strain, touching, localHeight;
    void main() {
      vec3 p = layer == 0 ? origin + basis * point.xyz : point.xyz * quantum;
      if (layer == 4) p = origin + basis * p;
      localHeight = point.y;
      v = view * (p - target);
      touching = float(point.w < 0.);
      strain = (abs(point.w)-touching)/32767.;
      gl_Position = vec4((v.xy+pan)*scale, -v.z*depth, 1.);
      gl_PointSize = dotSize;
      if (layer == 3 && touching == 0.) gl_Position.x = 3.;
    }`,
  );
  compile(
    gl.FRAGMENT_SHADER,
    `
    in vec3 v;
    in float strain, touching, localHeight;
    uniform bool showProduct, showCap;
    uniform float capHeight;
    uniform int layer, mode;
    out vec4 color;
    void main() {
      vec3 n = normalize(cross(dFdx(v), dFdy(v)));
      float lit = max(0.,dot(n,normalize(vec3(-.7,1.,.75))));
      float gloss = pow(max(0.,dot(n,normalize(vec3(-.5,.3,1.)))),22.);
      float rim = pow(1.-abs(n.z),2.);
      vec3 base = vec3(.47,.59,.73)*(.52+.55*lit)+.32*gloss+.18*rim;
      if (layer == 0) {
        bool cap = localHeight > capHeight;
        if (cap ? !showCap : !showProduct) discard;
        color = vec4(cap ? .54 * base : base, 1.);
      }
      else if (layer == 4) {
        float r = length(gl_PointCoord-.5);
        if (r > .5) discard;
        color = vec4(.21,.86,1.,1.-r);
      }
      else if (layer == 2) color = vec4(.98,.92,.8,.41);
      else if (layer == 3) {
        if(length(gl_PointCoord-.5)>.5) discard;
        color = vec4(.18,1.,.72,1.);
      } else {
        vec3 silk = vec3(1.,.51,.15)*(.47+.56*lit)+.19*rim+.18*gloss;
        if (mode == 1) {
          float t = clamp(strain*10.,0.,1.);
          vec3 gold = vec3(1.,.82,.28);
          silk = t<.5 ? mix(vec3(.14,.44,.81),gold,t*2.) : mix(gold,vec3(1.,.24,.13),2.*t-1.);
        }
        if (mode == 2) silk = mix(vec3(.35,.42,.52), vec3(.16,1.,.68), touching);
        color = vec4(silk,mode == 0 ? .7 : .91);
      }
    }`,
  );
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const uniform = {};
  for (let i = 0; i < gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS); i++) {
    const name = gl.getActiveUniform(program, i).name;
    uniform[name] = gl.getUniformLocation(program, name);
  }
  return uniform;
}

function renderer() {
  const gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
  if (!gl) throw Error("Enable WebGL 2 to display the 3D mesh. The measurements remain available.");
  const u = pipeline(gl);
  const [cols, rows] = model.tracks[0].shape;
  function buffer(type, data, usage = gl.STATIC_DRAW) {
    const handle = gl.createBuffer();
    gl.bindBuffer(type, handle);
    gl.bufferData(type, data, usage);
    return handle;
  }
  const faces = [],
    wires = [];
  for (let j = 0; j < rows; j++)
    for (let i = 0; i < cols; i++) {
      const a = j * cols + i;
      if (i) wires.push(a - 1, a);
      if (j) wires.push(a - cols, a);
      if (i && j) faces.push(a - cols - 1, a - cols, a, a, a - 1, a - cols - 1);
    }
  const tris = buffer(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(faces));
  const lines = buffer(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(wires));
  const cloth = buffer(gl.ARRAY_BUFFER, cols * rows * 8, gl.DYNAMIC_DRAW);
  const particles = buffer(gl.ARRAY_BUFFER, model.tracks[0].frames[0].particles * 6, gl.DYNAMIC_DRAW);
  gl.uniform1f(u.capHeight, model.cap * model.height);
  const solid = buffer(gl.ARRAY_BUFFER, model.tracks[0].product);
  const indices = buffer(gl.ELEMENT_ARRAY_BUFFER, model.tracks[0].faces);
  gl.enableVertexAttribArray(0);
  gl.enable(gl.DEPTH_TEST);
  gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  gl.enable(gl.BLEND);
  const h = model.height;
  const reference = model.tracks[0].frames[0].pose;
  gl.uniform3f(u.target, reference[0], reference[1] + 0.36 * h, reference[2]);
  gl.uniform1f(u.depth, 0.13 / h);
  function draw(w, height, magnification, x, y, yaw, pitch) {
    if (!w || !height) return;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    const cx = Math.round(w * dpr),
      cy = Math.round(height * dpr);
    if (canvas.width !== cx || canvas.height !== cy) {
      canvas.width = cx;
      canvas.height = cy;
    }
    gl.viewport(0, 0, cx, cy);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    yaw += enabled("side") ? Math.PI / 2 : -0.58;
    pitch += enabled("side") ? 0 : 0.065;
    const c = Math.cos(yaw),
      s = Math.sin(yaw),
      a = Math.cos(pitch),
      b = Math.sin(pitch);
    gl.uniformMatrix3fv(u.view, false, [c, b * s, -a * s, 0, a, b, s, -b * c, a * c]);
    gl.uniform2f(u.scale, (2 * magnification) / w, (2 * magnification) / height);
    gl.uniform2f(u.pan, x, -y);
    const sample = current();
    gl.uniform1f(u.quantum, sample.quantum);
    gl.uniform1f(u.dotSize, 4 * dpr);
    const mode = el("display").selectedIndex;
    gl.uniform1i(u.mode, mode);
    const drawMesh = (layer, buf, n, kind = gl.TRIANGLES) => {
      gl.uniform1i(u.layer, layer);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buf);
      gl.drawElements(kind, n, gl.UNSIGNED_INT, 0);
    };
    gl.uniform3fv(u.origin, sample.pose.slice(0, 3));
    gl.uniformMatrix3fv(u.basis, false, sample.pose.slice(3));
    gl.uniform1i(u.showProduct, enabled("product"));
    gl.uniform1i(u.showCap, enabled("cap"));
    if (enabled("product") || enabled("cap")) {
      gl.bindBuffer(gl.ARRAY_BUFFER, solid);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      drawMesh(0, indices, track.faces.length);
    }
    if (enabled("cloth")) {
      gl.bindBuffer(gl.ARRAY_BUFFER, cloth);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, sample.values);
      gl.vertexAttribPointer(0, 4, gl.SHORT, false, 0, 0);
      gl.enable(gl.POLYGON_OFFSET_FILL);
      gl.polygonOffset(1, 1);
      // A depth prepass keeps translucent folds independent of triangle order.
      gl.colorMask(false, false, false, false);
      drawMesh(1, tris, faces.length);
      gl.colorMask(true, true, true, true);
      gl.depthFunc(gl.LEQUAL);
      drawMesh(1, tris, faces.length);
      gl.disable(gl.POLYGON_OFFSET_FILL);
      if (enabled("grid")) drawMesh(2, lines, wires.length, gl.LINES);
      if (mode === 2) {
        gl.disable(gl.DEPTH_TEST);
        gl.uniform1i(u.layer, 3);
        gl.drawArrays(gl.POINTS, 0, cols * rows);
        gl.enable(gl.DEPTH_TEST);
      }
      gl.depthFunc(gl.LESS);
    }
    if (enabled("particles") && sample.drops) {
      gl.bindBuffer(gl.ARRAY_BUFFER, particles);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, sample.drops);
      gl.vertexAttribPointer(0, 3, gl.SHORT, false, 0, 0);
      gl.disable(gl.DEPTH_TEST);
      gl.uniform1i(u.layer, 4);
      gl.uniform1f(u.dotSize, 7 * dpr);
      gl.drawArrays(gl.POINTS, 0, sample.particles);
      gl.enable(gl.DEPTH_TEST);
    }
  }
  return attachCamera(canvas, draw, { width: 1.38 * h, height: 2.09 * h, panLimit: 3 * h });
}

let track,
  camera,
  playing = 0;
const current = () => track.frames[Number(slider.value)];
const position = (f) =>
  (f - track.frames[0].frame) / Math.max(1, track.frames.at(-1).frame - track.frames[0].frame);
function update() {
  const s = current(),
    at = s.frame;
  el("clock").textContent = "F " + at + " / " + track.frames.at(-1).frame;
  slider.setAttribute("aria-valuetext", "Frame " + at);
  el("phase").textContent =
    at === track.bottom
      ? "Lowest point"
      : track.contact == null || at < track.contact
        ? "Approach"
        : at === track.contact
          ? "Contact"
          : at < track.bottom
            ? "Loading"
            : "Recovery";
  el("mass").textContent = +(track.mass * 1000).toFixed(2) + " g";
  el("drop").textContent = s.drop.toFixed(2) + " mm";
  el("strain").textContent = (100 * s.strain).toFixed(2) + "%";
  el("nodes").textContent = s.contacts;
  el("intrusion").textContent = s.penetration.toFixed(3) + " mm";
  el("force").textContent = s.reaction.toFixed(3) + " N";
  el("cursor").setAttribute("transform", "translate(" + 200 * position(at) + " 0)");
  el("legend").hidden = el("display").selectedIndex !== 1 || !enabled("cloth");
  camera?.update();
}
function stop() {
  cancelAnimationFrame(playing);
  playing = 0;
  el("play").textContent = "Play";
}
function seek(frame) {
  let best = 0;
  track.frames.forEach((s, i) => {
    if (Math.abs(s.frame - frame) < Math.abs(track.frames[best].frame - frame)) best = i;
  });
  slider.value = best;
  update();
}
function selectTrack(id) {
  stop();
  const frame = track ? current().frame : null;
  track = model.tracks[id];
  massIds.forEach((name, i) => press(name, i === id));
  slider.max = track.frames.length - 1;
  slider.disabled = el("play").disabled = track.frames.length === 1;
  el("peak").disabled = track.bottom == null;
  el("event").disabled = track.contact == null;
  el("issues").textContent = track.warnings.map((w) => w.code.replaceAll("_", " ")).join(" · ");
  const values = track.frames.map((s) => s.drop);
  const top = Math.min(...values),
    span = Math.max(...values) - top || 1;
  el("curve").setAttribute(
    "d",
    track.frames
      .map(
        (s, i) => (i ? "L" : "M") + 200 * position(s.frame) + " " + (5 + (70 * (s.drop - top)) / span),
      )
      .join(" "),
  );
  seek(frame ?? track.contact ?? track.frames[0].frame);
}
async function start() {
  if (!globalThis.DecompressionStream)
    throw Error("Open this inspector in a browser with gzip stream support.");
  for (const [i, t] of model.tracks.entries()) await unpack(t, i);
  el("cap").hidden = model.cap >= 1;
  if (model.cap >= 1) press("cap", false);
  else el("product").textContent = "Body";
  el("particles").hidden = !model.tracks[0].frames[0].particles;
  if (model.interaction === "kinematic")
    el("note").textContent = "Directed path · Mass does not drive this take.";
  selectTrack(0);
  massIds.forEach((id, i) => (el(id).onclick = () => selectTrack(i)));
  el("display").onchange = update;
  slider.oninput = () => {
    stop();
    update();
  };
  el("event").onclick = () => {
    stop();
    seek(track.contact);
  };
  el("peak").onclick = () => {
    stop();
    seek(track.bottom);
  };
  el("play").onclick = () => {
    if (playing) return stop();
    if (+slider.value === +slider.max) slider.value = 0;
    let at = current().frame,
      last = performance.now();
    function step(now) {
      at += (now - last) * 0.001 * model.fps * parseFloat(el("rate").value);
      last = now;
      seek(at);
      if (at >= track.frames.at(-1).frame) stop();
      else playing = requestAnimationFrame(step);
    }
    playing = requestAnimationFrame(step);
  };
  for (const id of ["cloth", "product", "cap", "particles", "grid", "side"])
    el(id).onclick = () => {
      press(id, !enabled(id));
      if (id === "side") camera?.reset({ instant: true });
      update();
    };
  el("reset").onclick = () => {
    press("side", false);
    camera?.reset();
  };
  camera = renderer();
}
start().catch((error) => {
  el("error").textContent = error.message;
  if (!track) el("phase").textContent = "Unavailable";
});
