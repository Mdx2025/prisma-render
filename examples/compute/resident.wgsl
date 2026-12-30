// Appended only for a resident film. Use the production path integrator,
// including its pixel/step seed and order. Additional dispatches implement
// Film::adapt, Film::mergePose and the pinhole-guided Develop::filter.
struct Decision {
  stopped: u32,
  total: u32,
  noisy: u32,
}
struct Means {
  rgbMoment: vec4f,
  albedo: vec4f,
}
struct WorkList {
  live: atomic<u32>,
  taken: atomic<u32>,
  ids: array<u32>,
}
@group(0) @binding(3) var<storage, read_write> decisions: array<Decision>;
@group(0) @binding(4) var<storage, read_write> poses: array<Means>;
@group(0) @binding(5) var<storage, read> sourceFilm: array<vec4f>;
@group(0) @binding(6) var<storage, read_write> destFilm: array<vec4f>;
@group(0) @binding(7) var<storage, read_write> todo: WorkList;

@compute @workgroup_size(64)
fn integrateFilm(@builtin(global_invocation_id) thread: vec3u) {
  var i = thread.x;
  if (i >= batch.pixelEnd) { return; }
  if (batch.pixelBase != 0u) {
    if (i >= atomicLoad(&todo.live)) { return; }
    i = todo.ids[i];
  }
  tracePixel(i);
}

fn filmVariance(rgb: vec3f, second: f32, n: f32) -> f32 {
  return max(0.,second - sq(luma(rgb))) / max(n-1,1.);
}

// Store each pixel's variance of the mean and average luminance separately.
// A stopped pixel still contributes those same values to its neighbours.
@compute @workgroup_size(64)
fn estimateFilm(@builtin(global_invocation_id) thread: vec3u) {
  let i = thread.x;
  if (i >= batch.pixelEnd) { return; }
  let n = f32(select(decisions[i].stopped,batch.first,decisions[i].stopped == 0u));
  let value = sums[i*3u] / n;
  destFilm[i] = vec4f(luma(value.xyz),filmVariance(value.xyz,value.w,n),0,0);
}

@compute @workgroup_size(64)
fn classifyFilm(@builtin(global_invocation_id) thread: vec3u) {
  let i = thread.x;
  if (i >= batch.pixelEnd) { return; }
  let x = i % batch.width;
  let y = i / batch.width;
  var variance = 0.;
  var light = 0.;
  var lo = 1e20;
  var hi = 0.;
  var count = 0.;
  for (var v=max(1u,y)-1u; v<=min(y+1u,batch.height-1u); v++) {
    for (var u=max(1u,x)-1u; u<=min(x+1u,batch.width-1u); u++) {
      let sample = sourceFilm[v*batch.width+u].xy;
      variance += sample.y;
      light += sample.x;
      lo = min(lo,sample.x);
      hi = max(hi,sample.x);
      count += 1.;
    }
  }
  let exposure = scalar(27u);
  let root = sqrt(light/count*exposure + .001);
  let edge = batch.first * batch.stride < scene[69u] && (hi-lo)*exposure > .08*root;
  decisions[i].noisy = select(0u,1u,edge || sqrt(variance/count)*exposure > scalar(68u)*root);
}

// One atomic slot per continuing pixel. Slot order cannot affect sampling:
// every ray's ID still comes from its original full-film coordinates.
@compute @workgroup_size(64)
fn compactFilm(@builtin(global_invocation_id) thread: vec3u) {
  let i = thread.x;
  if (i >= batch.pixelEnd || decisions[i].stopped != 0u) { return; }
  let x = i % batch.width;
  let y = i / batch.width;
  for (var v=max(1u,y)-1u; v<=min(y+1u,batch.height-1u); v++) {
    for (var u=max(1u,x)-1u; u<=min(x+1u,batch.width-1u); u++) {
      if (decisions[v*batch.width+u].noisy != 0u) {
        let pos = atomicAdd(&todo.live,1u);
        todo.ids[pos] = i;
        return;
      }
    }
  }
  decisions[i].stopped = batch.first;
}

@compute @workgroup_size(64)
fn mergeFilm(@builtin(global_invocation_id) thread: vec3u) {
  let i = thread.x;
  if (i >= batch.pixelEnd) { return; }
  let n = select(decisions[i].stopped,batch.first,decisions[i].stopped == 0u);
  decisions[i].stopped = 0u;
  decisions[i].total += n;
  poses[i].rgbMoment += sums[3u*i] / f32(n);
  poses[i].albedo += sums[3u*i+1u] / f32(n);
  if (batch.end == 0u) { return; }
  let total = decisions[i].total;
  atomicAdd(&todo.taken,total);
  let q = poses[i].rgbMoment / f32(batch.stride);
  let tint = clamp(poses[i].albedo.xyz / f32(batch.stride),vec3f(.02),vec3f(1));
  let variance = filmVariance(q.xyz,q.w,f32(total));
  destFilm[i] = vec4f(q.xyz/tint,variance);

  // Match the independent *pinhole* guide of the final shutter pose.
  let u = (f32(i%batch.width)+.5)/f32(batch.width);
  let v = (f32(i/batch.width)+.5)/f32(batch.height);
  let aspect = f32(batch.width)/f32(batch.height);
  let film = (loadVec(RIGHT)*((2*u-1)*aspect)+loadVec(UP)*(1-2*v))*scalar(FORWARD+3u);
  let ray = Ray(loadVec(EYE),unit(loadVec(FORWARD)+film));
  let floorHit = plane(ray);
  let h = closest(ray,floorHit.t,false);
  var normal = select(floorHit.n,vec3f(0,0,1),floorHit.t>=1e14);
  var obj = miss;
  if (h.id != miss) {
    let j = scene[TRI]+36u*h.id;
    var nn = sum3(loadVec(j+12u)*(1-h.u-h.v),loadVec(j+16u)*h.u,loadVec(j+20u)*h.v);
    if (fixedDot(nn,nn) < 1e-8) { nn = fixedCross(loadVec(j+4u),loadVec(j+8u)); }
    normal = normalOf(h,nn);
    obj = objectSlot(h);
  }
  // Reuse the free sum buffer; do not allocate another full-size normal map.
  sums[3u*i] = vec4f(normal,h.t);
  sums[3u*i+1u] = vec4f(tint,variance/sq(luma(tint)));
  sums[3u*i+2u].x = f32(obj);
}

@compute @workgroup_size(64)
fn filterFilm(@builtin(global_invocation_id) thread: vec3u) {
  let i = thread.x;
  if (i >= batch.pixelEnd) { return; }
  let x = i32(i % batch.width);
  let y = i32(i / batch.width);
  let step = i32(batch.first);
  let a = sums[3u*i];
  let tint = sums[3u*i+1u];
  let obj = sums[3u*i+2u].x;
  let rgb = sourceFilm[i];
  var result = rgb.xyz;
  var total = 1.;
  for (var v = -2; v <= 2; v++) {
    for (var u = -2; u <= 2; u++) {
      let xx = x + step*u;
      let yy = y + step*v;
      if ((u==0 && v==0) || xx<0 || yy<0 || xx>=i32(batch.width) || yy>=i32(batch.height)) {
        continue;
      }
      let j = u32(yy)*batch.width+u32(xx);
      if (obj != sums[3u*j+2u].x) { continue; }
      let b = sums[3u*j];
      let cosine = clamp(dot(a.xyz,b.xyz),0.,1.);
      let z = abs(a.w-b.w)/(.005+.018*a.w*f32(step));
      let delta = rgb.xyz-sourceFilm[j].xyz;
      let sigma = (tint.w+sums[3u*j+1u].w)*3/f32(step)+sq(.002+.014*luma(rgb.xyz));
      let weight = exp(-.55*f32(u*u+v*v)-12*(1-cosine)-sq(z)-dot(delta,delta)/(3*sigma));
      result += sourceFilm[j].xyz*weight;
      total += weight;
    }
  }
  result /= total;
  if (step==4) { result *= tint.xyz; }
  destFilm[i] = vec4f(result,rgb.w);
}
