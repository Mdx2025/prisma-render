// Shared stackless traversal, sampling, panel lighting and output.
struct Node { lo: vec3f, first: u32, hi: vec3f, count: u32 }
struct Triangle {
  a: vec4f, b: vec4f, c: vec4f,
  na: vec4f, nb: vec4f, nc: vec4f,
}
struct Light {
  p: vec3f, width: f32, axis: vec3f, height: f32, up: vec3f, power: f32,
  normal: vec3f, reflection: f32, rgb: vec3f,
}
struct Params {
  ambient: vec3f, span: f32, background: vec4f, rotation: mat3x3f,
  width: u32, start: u32, end: u32, spp: u32,
  rough: f32, aperture: f32, density: f32, marine: u32, height: u32,
}
struct Hit { t: f32, u: f32, v: f32, id: u32 }
@group(0) @binding(0) var<storage, read> nodes: array<Node>;
@group(0) @binding(1) var<storage, read> triangles: array<Triangle>;
@group(0) @binding(2) var<storage, read> lights: array<Light>;
@group(0) @binding(3) var<uniform> params: Params;
@group(0) @binding(4) var<storage, read_write> sums: array<vec4f>;
@group(0) @binding(5) var<storage, read_write> outputPixels: array<u32>;

const miss = 0xffffffffu;
const pi = 3.14159265359;


fn unit(v: vec3f) -> vec3f { return v*(1.0/max(sqrt(dot(v,v)),1e-15)); }

fn trace(origin: vec3f, direction: vec3f, limit: f32, anyHit: bool) -> Hit {
  let o = objectSpace(origin);
  let d = objectSpace(direction);
  let inv = select(vec3f(-1), vec3f(1), d >= vec3f(0)) / max(abs(d), vec3f(1e-18));
  var h = Hit(limit, 0, 0, miss);
  var i = 0u;
  while (i < arrayLength(&nodes)) {
    let b = nodes[i];
    let x = (b.lo-o)*inv;
    let y = (b.hi-o)*inv;
    let lo = min(x,y);
    let hi = max(x,y);
    let enter = max(max(lo.x,lo.y),max(lo.z,0.0));
    let exitT = min(min(hi.x,hi.y),min(hi.z,h.t));
    if (enter > exitT || enter >= h.t) {
      i = select(i+1u, b.first, b.count == 0u);
      continue;
    }
    i++;
    for (var j = b.first; j < b.first+b.count; j++) {
      let tri = triangles[j];
      let ab = tri.b.xyz-tri.a.xyz;
      let ac = tri.c.xyz-tri.a.xyz;
      let p = cross(d,ac);
      let det = dot(ab,p);
      if (abs(det) < 1e-16) { continue; }
      let reciprocal = 1.0/det;
      let s = o-tri.a.xyz;
      let u = dot(s,p)*reciprocal;
      if (u < 0 || u > 1) { continue; }
      let q = cross(s,ab);
      let v = dot(d,q)*reciprocal;
      if (v < 0 || u+v > 1) { continue; }
      let t = dot(ac,q)*reciprocal;
      if (t > 0.00007 && t < h.t) {
        h = Hit(t,u,v,j);
        if (anyHit) { return h; }
      }
    }
  }
  return h;
}

fn hash32(value: u32) -> u32 {
  var h = (value ^ (value >> 16u)) * 0x7feb352du;
  h = (h ^ (h >> 15u)) * 0x846ca68bu;
  return h ^ (h >> 16u);
}

fn sampleAt(pixel: u32, step: u32, dim: u32) -> f32 {
  let stride = array<f32,16>(.754877666,.569840296,.414213562,.732050808,
                             .618033989,.324717957,.141592654,.718281828,
                             .236067978,.645751311,.302775638,.795831523,
                             .385164807,.51763809,.669201609,.271828182);
  let shift = f32(hash32(pixel+0x9e3779b9u*dim) >> 8u) / 16777216.0;
  return fract(shift+(f32(step)+0.5)*stride[dim%16u]);
}

fn ease(a: f32, b: f32, x: f32) -> f32 {
  let t = saturate((x-a)/(b-a));
  return t*t*(3-2*t);
}

fn edge(x: f32, size: f32, blur: f32) -> f32 {
  return ease(blur,-blur,abs(x)-size*.5)*ease(-size*.5-blur,-size*.5+blur,abs(x));
}

fn silk(box: Light, o: vec3f, refl: vec3f, rough: f32) -> f32 {
  let facing = -dot(box.normal,refl);
  if (facing <= .0001) { return 0.0; }
  let dist = dot(box.normal,o-box.p)/facing;
  if (dist <= 0) { return 0.0; }
  let delta = o+refl*dist-box.p;
  let blur = dist*(.022+rough*rough*1.93);
  let x = dot(delta,box.axis);
  let y = dot(delta,box.up);
  let shape = edge(x,box.width,blur)*edge(y,box.height,blur);
  let uv = vec2f(x,y)/(.48*vec2f(box.width,box.height)+blur);
  let veil = exp(-dot(uv,uv));
  return (.77*shape+.23*veil)*box.reflection*pi*box.power/
         ((box.width+.37*blur)*(box.height+.37*blur));
}

fn channel(value: f32) -> u32 {
  var x = max(value,0.0);
  if (x>.56) { x=1-.44*exp(-((x-.56)/.44)); }
  let s = select(1.055*pow(x,1/2.4)-.055,12.92*x,x<.0031308);
  return u32(saturate(s)*255+.5);
}

@compute @workgroup_size(8,8)
fn main(@builtin(global_invocation_id) id: vec3u) {
  if (id.x>=params.width || id.y>=params.height) { return; }
  let index = id.y*params.width+id.x;
  var total = vec3f(0);
  if (params.start>0u) { total=sums[index].rgb; }
  for (var s=params.start; s<params.end; s++) {
    total += min(shade(vec2f(id.xy),hash32(index),s),vec3f(10));
  }
  // A zero target requests a progressive checkpoint. Preserve linear sums
  // for the next dispatch, and show the mean of samples taken so far.
  if (params.end!=params.spp) { sums[index]=vec4f(total,0); }
  if (params.end==params.spp || params.spp==0u) {
    let c = total/f32(params.end);
    outputPixels[index] = channel(c.x) | (channel(c.y)<<8u) | (channel(c.z)<<16u);
  }
}
