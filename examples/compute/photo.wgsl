// Photoreal path integrator. Packet layout: studio/photo_gpu.hpp.
struct Batch { width: u32, first: u32, end: u32, pixelBase: u32, pixelEnd: u32, page: u32, stride: u32, bits: u32, height: u32 }
@group(0) @binding(0) var<storage, read> scene: array<u32>;
@group(0) @binding(1) var<uniform> batch: Batch;
@group(0) @binding(2) var<storage, read_write> sums: array<vec4f>;

const pi = 3.14159265359;
const tau = 2*pi;
const eps = .00007;
const far = 1e15;
const miss = 0xffffffffu;
const air = vec4f(0,0,0,1);
const NODE = 2u;
const NODE_COUNT = 3u;
const TRI = 4u;
const OBJECT = 5u;
const MATERIAL = 6u;
const TEXTURE = 7u;
const MAP = 8u;
const LIGHT = 9u;
const LIGHT_COUNT = 10u;
const LAYER = 11u;
const SOBOL = 12u;
const BOUNCES = 13u;
const MARBLE = 14u;
const ENV = 15u;
const EYE = 16u;
const FORWARD = 20u;
const RIGHT = 24u;
const UP = 28u;
const FLOOR = 32u;
const FRONT = 36u;
const FLOW = 40u;
const VAPOR = 44u;

fn scalar(i: u32) -> f32 { return bitcast<f32>(scene[i]); }
fn loadVec(i: u32) -> vec3f { return vec3f(scalar(i), scalar(i+1u), scalar(i+2u)); }
fn sq(x: f32) -> f32 { return x*x; }
fn p5(x: f32) -> f32 { return sq(sq(x))*x; }
fn bell(x: f32) -> f32 { return exp(-x*x); }
// A backend may contract multiply-adds, approximate reciprocals and
// reassociate sums. On paths through fine fibres an ulp can change a hit.
// Observe the binary32 bits at trajectory-sensitive steps only. The mask
// is exactly zero on every PGP1 packet (validated by photo.mjs), but is
// not a compile-time constant. This limits contraction; it does not make
// the entire integrator, transcendentals or GPU images bit-exact.
fn fixedFloat(x: f32) -> f32 {
  return bitcast<f32>(bitcast<u32>(x) ^ (scene[0u] ^ 0x31504750u));
}
fn fixedV(x: vec3f) -> vec3f {
  return bitcast<vec3f>(bitcast<vec3u>(x) ^ vec3u(scene[0u] ^ 0x31504750u));
}
fn fixedDot(x: vec3f, y: vec3f) -> f32 {
  let a = fixedV(x*y);
  return fixedFloat(fixedFloat(a.x+a.y)+a.z);
}
fn fixedCross(x: vec3f, y: vec3f) -> vec3f {
  return fixedV(fixedV(x.yzx*y.zxy)-fixedV(x.zxy*y.yzx));
}
// Residual of a*b using two 12-bit mantissas and the remaining bits.
fn residual(a: f32, b: f32, ab: f32) -> f32 {
  let ah = bitcast<f32>(bitcast<u32>(a) & 0xfffff000u);
  let bh = bitcast<f32>(bitcast<u32>(b) & 0xfffff000u);
  let al = a-ah;
  let bl = b-bh;
  let first = fixedFloat(fixedFloat(ah*bh)-ab);
  return fixedFloat(fixedFloat(first+fixedFloat(ah*bl))+fixedFloat(al*bh))+fixedFloat(al*bl);
}
// The first correction below a power of four may itself round to
// a half-ulp. sqrt(4^k*(1-2^-24)) is just below this midpoint;
// round down to the binary32 predecessor of 2^k. Unit rays land
// on this boundary particularly often.
fn root32(a: f32) -> f32 {
  let x = fixedFloat(sqrt(a));
  let xx = fixedFloat(x*x);
  let rem = fixedFloat(a-xx)-residual(x,x,xx);
  let v = fixedFloat(x+fixedFloat(rem/(2*max(1e-18,x))));
  let bits = bitcast<u32>(a);
  let below = (bits & 0xffffffu) == 0x7fffffu;
  let predecessor = (((bits >> 24u)+63u) << 23u) | 0x7fffffu;
  return select(v, bitcast<f32>(predecessor), below && bits >= 0x800000u);
}
// Similarly 1/(1-2^-24) rounds UP, not down. Use that result
// scaled by the reciprocal power of two for normal inputs/outputs.
fn inv32(a: f32) -> f32 {
  let x = fixedFloat(1.0/a);
  let ax = fixedFloat(a*x);
  let rem = fixedFloat(1-ax)-residual(a,x,ax);
  let v = fixedFloat(x+fixedFloat(rem*x));
  let bits = bitcast<u32>(a);
  let exponent = (bits >> 23u) & 255u;
  let below = (bits & 0x7fffffu) == 0x7fffffu;
  let next = ((253u-exponent) << 23u) | (bits & 0x80000000u) | 1u;
  return select(v,bitcast<f32>(next),below && exponent > 0u && exponent < 253u);
}
fn div32(a: f32, b: f32) -> f32 {
  let v = fixedFloat(a/b);
  let ab = fixedFloat(b*v);
  return v+fixedFloat((fixedFloat(a-ab)-residual(b,v,ab))/b);
}
fn sum3(x: vec3f, y: vec3f, z: vec3f) -> vec3f {
  return fixedV(fixedV(fixedV(x)+fixedV(y))+fixedV(z));
}
fn world32(m: mat3x3f, v: vec3f) -> vec3f {
  return sum3(m[0]*v.x,m[1]*v.y,m[2]*v.z);
}
fn local32(m: mat3x3f, v: vec3f) -> vec3f {
  return vec3f(fixedDot(m[0],v),fixedDot(m[1],v),fixedDot(m[2],v));
}
fn reflect32(v: vec3f, n: vec3f) -> vec3f {
  return fixedV(v-fixedV(n*(2*fixedDot(v,n))));
}
fn unit(v: vec3f) -> vec3f {
  return fixedV(v*inv32(max(root32(fixedDot(v,v)),1e-15)));
}
fn blend(a: f32, b: f32, t: f32) -> f32 { return a+(b-a)*t; }
fn blend3(a: vec3f, b: vec3f, t: f32) -> vec3f { return a+(b-a)*t; }
fn ease(a: f32, b: f32, x: f32) -> f32 {
  let t = saturate((x-a)/(b-a));
  return t*t*(3-2*t);
}
fn luma(v: vec3f) -> f32 { return dot(v,vec3f(.2126,.7152,.0722)); }
fn hash32(value: u32) -> u32 {
  var h = (value ^ (value >> 16u))*0x7feb352du;
  h = (h ^ (h >> 15u))*0x846ca68bu;
  return h ^ (h >> 16u);
}
fn u01(h: u32) -> f32 { return f32(h >> 8u)*(1.0/16777216.0); }
// Extended PGP1 packets carry sampling flags before the first node.
// Overrides are optional. Paged films and changing features use the packet.
// The resident runner may specialize an otherwise identical pipeline when
// an entire packet can rule out expensive paths, never approximate a hit.
override packetFlags: u32 = 0xffffffffu;
override allowGlass: bool = true;
override allowTextures: bool = true;
override allowEnvironment: bool = true;
fn flags() -> u32 {
  if (packetFlags != 0xffffffffu) { return packetFlags; }
  return select(0u,scene[48u],scene[NODE] > 48u);
}
fn spread(a: u32) -> u32 {
  var x = (a | (a << 8u)) & 0x00ff00ffu;
  x = (x | (x << 4u)) & 0x0f0f0f0fu;
  x = (x | (x << 2u)) & 0x33333333u;
  return (x | (x << 1u)) & 0x55555555u;
}
fn scramble(a: u32, seed: u32) -> u32 {
  var x = a ^ (a*0x3d20adeau);
  x = (x+seed)*((seed >> 16u) | 1u);
  x ^= x*0x05526c56u;
  return x ^ (x*0x53a22864u);
}
fn away(p: vec3f) -> f32 {
  let grain = select(0.0,5e-7,(flags() & 32u) != 0u);
  return 2*eps+grain*max(abs(p.x),max(abs(p.y),abs(p.z)));
}
var<private> tileSeed: u32;
fn blue(order: u32, pair: u32, axis: u32) -> f32 {
  let key = hash32(0x9e3779b9u*(pair+1u)+scene[49u]+tileSeed);
  var x = reverseBits(scramble(reverseBits(order),key));
  if (axis == 0u) { return u01(reverseBits(scramble(x,hash32(key ^ 0x1b873593u)))); }
  x ^= (x >> 1u) & 0x55555555u;
  x ^= (x >> 2u) & 0x33333333u;
  x ^= (x >> 4u) & 0x0f0f0f0fu;
  x ^= (x >> 8u) & 0x00ff00ffu;
  x ^= x >> 16u;
  return u01(reverseBits(scramble(x,hash32(key ^ 0x5bd1e995u))));
}
fn cameraSample(pixel: u32, step: u32, dim: u32) -> f32 {
  if ((flags() & 1u) != 0u) { return blue(pixel | step,dim/2u,dim%2u); }
  let stride = array<f32,4>(.754877666,.569840296,.414213562,.732050808);
  return fract(u01(hash32(pixel+0x9e3779b9u*dim))+(f32(step)+.5)*stride[dim]);
}
struct PathSamples { pixel: u32, row: u32, depth: u32 }
fn pathSamples(pixel: u32, step: u32, depth: u32) -> PathSamples {
  if ((flags() & 1u) != 0u) { return PathSamples(pixel | step,step,depth); }
  var row = step;
  if (depth != 0u) {
    let key = hash32(pixel+depth);
    row ^= (row >> 1u) & key;
    row ^= (row >> 2u) & (key >> 8u);
    row ^= (row >> 4u) & (key >> 16u);
    row ^= key >> 24u;
  }
  return PathSamples(pixel,row,depth);
}
fn sampleAt(s: PathSamples, dim: u32) -> f32 {
  if ((flags() & 1u) != 0u) {
    let pair = array<u32,10>(0,1,1,2,3,2,4,5,5,6);
    let axis = array<u32,10>(0,0,1,0,0,1,0,0,1,0);
    return blue(s.pixel,2u+7u*s.depth+pair[dim-4u],axis[dim-4u]);
  }
  let h = hash32(s.pixel+0x9e3779b9u*(dim+s.depth*10u));
  var q = scene[scene[SOBOL]+s.row*10u+dim-4u];
  q ^= (q >> 1u) & h;
  q ^= (q >> 2u) & (h*0x9e3779b9u);
  q ^= (q >> 4u) & (h*0x85ebca6bu);
  q ^= (q >> 8u) & (h*0xc2b2ae35u);
  return u01(q ^ hash32(h));
}

fn extra(s: PathSamples, i: u32) -> f32 {
  if ((flags() & 1u) != 0u) {
    return blue(s.pixel,1024u+32u*s.depth+i/2u,i%2u);
  }
  let seed = hash32(s.pixel ^ 0x6c8e9cf5u)+0x9e3779b9u*(i+s.depth*64u);
  let stride = select(.754877666,.569840296,i%2u != 0u);
  return fract(u01(hash32(seed))+(f32(s.row)+.5)*stride);
}
fn perpendicular(v: vec3f) -> vec3f {
  return unit(select(vec3f(0,-v.z,v.y),vec3f(-v.y,v.x,0),abs(v.z)<.95));
}
fn scatterPhase(d: vec3f, g: f32, u: f32, v: f32) -> vec3f {
  var c = 1-2*u;
  if (abs(g) >= .001) { c = (1+sq(g)-sq((1-sq(g))/(1-g+2*g*u)))/(2*g); }
  let local = circle(tau*v)*sqrt(max(0,1-c*c));
  let x = perpendicular(d);
  return unit(x*local.x+cross(d,x)*local.y+d*c);
}

struct Field { value: f32, grad: vec3f }
fn corner(p: vec3i) -> f32 {
  let b = bitcast<vec3u>(p);
  return 2*u01(hash32(b.x*73856093u+b.y*19349663u+b.z*83492791u))-1;
}
fn field(p: vec3f) -> Field {
  let cell = vec3i(floor(p));
  let d = fract(p);
  let t = d*d*(3-2*d);
  let slope = d*(1-d)*6;
  let a = corner(cell);
  let b = corner(cell+vec3i(1,0,0));
  let c = corner(cell+vec3i(0,1,0));
  let e = corner(cell+vec3i(1,1,0));
  let f = corner(cell+vec3i(0,0,1));
  let g = corner(cell+vec3i(1,0,1));
  let h = corner(cell+vec3i(0,1,1));
  let l = corner(cell+vec3i(1,1,1));
  let ab = blend(a,b,t.x);
  let ce = blend(c,e,t.x);
  let fg = blend(f,g,t.x);
  let hl = blend(h,l,t.x);
  let base = blend(ab,ce,t.y);
  let top = blend(fg,hl,t.y);
  return Field(blend(base,top,t.z), slope*vec3f(
    blend(blend(b-a,e-c,t.y),blend(g-f,l-h,t.y),t.z),
    blend(ce-ab,hl-fg,t.z),top-base));
}
fn noise(p: vec3f) -> f32 { return field(p).value; }
fn turn(p: vec3f, a: f32) -> vec3f {
  let c = cos(a);
  let s = sin(a);
  return vec3f(c*p.x+s*p.z,p.y,c*p.z-s*p.x);
}

struct Ray { o: vec3f, d: vec3f }
struct Hit { t: f32, u: f32, v: f32, id: u32, body: u32 }
fn meshHit(ray: Ray, initial: Hit, anyHit: bool, begin: u32, end: u32, body: u32) -> Hit {
  let inv = select(vec3f(-1),vec3f(1),bitcast<vec3u>(ray.d) < vec3u(0x80000000u)) /
            max(abs(ray.d),vec3f(1e-18));
  var hit = initial;
  var i = begin;
  while (i < end) {
    let b = scene[NODE]+8u*i;
    let first = scene[b+3u];
    let count = scene[b+7u];
    let x = (loadVec(b)-ray.o)*inv;
    let y = (loadVec(b+4u)-ray.o)*inv;
    let lo = min(x,y);
    let hi = max(x,y);
    let enter = max(max(lo.x,lo.y),max(lo.z,0.0));
    let exitT = min(min(hi.x,hi.y),min(hi.z,hit.t));
    // A supplied upper bound (e.g. a floor touching the object) is
    // exclusive, as in Mesh::traceBinary. Once a triangle was hit,
    // keep boxes at that distance for the deterministic triangle tie.
    if (enter > exitT || (hit.id == miss && enter >= hit.t)) {
      i = select(i+1u,first,count == 0u);
      continue;
    }
    i++;
    for (var j = first; j < first+count; j++) {
      let tri = scene[TRI]+36u*j;
      if (scene[tri+3u] == 2u) { continue; } // Kind::Air; CPU traces visible.
      let ab = loadVec(tri+4u);
      let ac = loadVec(tri+8u);
      let p = fixedCross(ray.d,ac);
      let det = fixedDot(ab,p);
      if (abs(det) < 1e-16) { continue; }
      let reciprocal = inv32(det);
      let s = ray.o-loadVec(tri);
      let u = fixedFloat(fixedDot(s,p)*reciprocal);
      if (u < 0 || u > 1) { continue; }
      let q = fixedCross(s,ab);
      let v = fixedFloat(fixedDot(ray.d,q)*reciprocal);
      if (v < 0 || u+v > 1) { continue; }
      let t = fixedFloat(fixedDot(ac,q)*reciprocal);
      // The lowest index wins a tie, whatever the visiting order.
      if (t > eps && (t < hit.t || (t == hit.t && hit.id != miss && body == hit.body && j < hit.id))) {
        hit = Hit(t,u,v,j,body);
        if (anyHit) { return hit; }
      }
    }
  }
  return hit;
}

fn basis(i: u32) -> mat3x3f {
  return mat3x3f(loadVec(i),loadVec(i+4u),loadVec(i+8u));
}

fn objectSlot(h: Hit) -> u32 {
  if (h.body != miss) { return scene[h.body+3u]; }
  return u32(scalar(scene[TRI]+36u*h.id+15u)+.5);
}

fn normalOf(h: Hit, n: vec3f) -> vec3f {
  if (h.body == miss) { return unit(n); }
  return unit(world32(basis(h.body+4u),n));
}

fn localPoint(h: Hit, j: u32) -> vec3f {
  if (h.body != miss && scene[h.body+15u] == 0u) {
    return loadVec(j)+loadVec(j+4u)*h.u+loadVec(j+8u)*h.v;
  }
  return loadVec(j+24u)*(1-h.u-h.v)+loadVec(j+28u)*h.u+loadVec(j+32u)*h.v;
}

fn closest(ray: Ray, limit: f32, anyHit: bool) -> Hit {
  var h = Hit(limit,0,0,miss,miss);
  if ((flags() & 4096u) == 0u) {
    return meshHit(ray,h,anyHit,0u,scene[NODE_COUNT],miss);
  }
  // Depth-first TLAS in world coordinates. Leaves point to shared BLASes.
  let inv = select(vec3f(-1),vec3f(1),bitcast<vec3u>(ray.d) < vec3u(0x80000000u)) /
            max(abs(ray.d),vec3f(1e-18));
  var b = scene[62u];
  while (b < scene[63u]) {
    let x = (loadVec(b)-ray.o)*inv;
    let y = (loadVec(b+4u)-ray.o)*inv;
    let lo = min(x,y);
    let hi = max(x,y);
    let leaf = scene[b+7u] != 0u;
    let slot = scene[b+3u];
    if (max(max(lo.x,lo.y),max(lo.z,0.0)) > min(min(hi.x,hi.y),min(hi.z,h.t))) {
      b = select(slot,b+8u,leaf);
      continue;
    }
    b += 8u;
    if (leaf) {
      let axes = basis(slot+4u);
      let r = Ray(local32(axes,fixedV(100*ray.o)-loadVec(slot)),local32(axes,100*ray.d));
      h = meshHit(r,h,anyHit,scene[slot+7u],scene[slot+11u],slot);
      if (anyHit && h.id != miss) { return h; }
    }
  }
  return h;
}

struct Ground { t: f32, n: vec3f }
fn validGround(ray: Ray, d: f32, current: f32, radius: f32, front: vec3f, curve: f32) -> bool {
  if (d <= eps || d >= current) { return false; }
  let p = ray.o+ray.d*d;
  if (curve != 0) {
    return abs(dot(p,cross(front,vec3f(0,1,0)))) <= radius && dot(p,front) <= radius;
  }
  return sq(p.x)+sq(p.z) <= sq(radius);
}
fn plane(ray: Ray) -> Ground {
  var hit = Ground(far,vec3f(0,1,0));
  let radius = scalar(FLOOR+3u);
  if (radius == 0) { return hit; }
  let front = loadVec(FRONT);
  let curve = scalar(FLOW);
  let x = -dot(ray.o,front)-scalar(FRONT+3u);
  let dx = -dot(ray.d,front);
  if (ray.o.y > 0 && ray.d.y < -1e-6) {
    let d = div32(-ray.o.y,ray.d.y);
    if ((curve == 0 || x+d*dx <= 0) && validGround(ray,d,hit.t,radius,front,curve)) {
      hit.t = d;
    }
  }
  if (curve == 0) { return hit; }
  if (dx > 1e-6) {
    let d = (curve-x)/dx;
    if (ray.o.y+ray.d.y*d >= curve && validGround(ray,d,hit.t,radius,front,curve)) {
      hit = Ground(d,front);
    }
  }
  let y = ray.o.y-curve;
  let dy = ray.d.y;
  let a = sq(dx)+sq(dy);
  let b = x*dx+y*dy;
  let disc = sq(b)-a*(sq(x)+sq(y)-sq(curve));
  if (a > 1e-10 && disc >= 0) {
    let d = (sqrt(disc)-b)/a;
    let u = x+dx*d;
    let v = y+dy*d;
    if (u >= 0 && v <= 0 && validGround(ray,d,hit.t,radius,front,curve)) {
      hit = Ground(d,unit(front*u-vec3f(0,v,0)));
    }
  }
  return hit;
}

struct Ink { color: vec3f, metal: f32, rough: f32, ior: f32, aniso: f32, coat: f32 }
struct Surface { ink: Ink, n: vec3f }
fn loadInk(slot: u32) -> Ink {
  let i = scene[MATERIAL]+slot*8u;
  return Ink(loadVec(i),scalar(i+3u),scalar(i+4u),scalar(i+5u),scalar(i+6u),scalar(i+7u));
}
// Per-import UVs and RGBA8 textures. Transfer colour before interpolation.
fn importedUv(id: u32, corner: u32) -> vec2f {
  let at = scene[53u]+id*6u+corner*2u;
  return vec2f(scalar(at),scalar(at+1u));
}
fn interpolatedUv(h: Hit) -> vec2f {
  return importedUv(h.id,0u)*(1-h.u-h.v)+importedUv(h.id,1u)*h.u+importedUv(h.id,2u)*h.v;
}
fn fold(i: i32, n: i32, mode: u32) -> u32 {
  if (mode == 1u) { return u32(clamp(i,0,n-1)); }
  let extent = select(n,2*n,mode == 2u);
  let k = ((i%extent)+extent)%extent;
  return u32(select(k,extent-1-k,k >= n));
}
fn imageSample(desc: u32, uv: vec2f, colour: bool) -> vec4f {
  let start = scene[desc];
  if (start == 0u) { return vec4f(1); }
  let st = vec3f(uv,1);
  var xy = vec2f(dot(loadVec(desc+4u),st),dot(loadVec(desc+7u),st));
  if (!all(abs(xy) < vec2f(1e5))) { xy = vec2f(0); }
  let size = vec2i(i32(scene[start]),i32(scene[start+1u]));
  let pos = xy*vec2f(size)-.5;
  let t = fract(pos);
  let corner = vec2i(floor(pos));
  var result = vec4f(0);
  for (var k = 0; k < 4; k++) {
    let i = k&1;
    let j = k>>1u;
    let w = select(1-t.x,t.x,i != 0)*select(1-t.y,t.y,j != 0);
    let index = fold(corner.x+i,size.x,scene[desc+1u]) +
                fold(corner.y+j,size.y,scene[desc+2u])*u32(size.x);
    let rgba = scene[start+4u+index];
    var tex = unpack4x8unorm(rgba);
    if (colour) {
      let lut = scene[55u];
      tex = vec4f(scalar(lut+(rgba&255u)), scalar(lut+((rgba>>8u)&255u)),
                  scalar(lut+((rgba>>16u)&255u)),tex.w);
    }
    result += w*tex;
  }
  return result;
}
var<private> cutoutKey: u32;
fn intersect(ray: Ray, limit: f32, anyHit: bool, depth: u32) -> Hit {
  if ((flags()&16u) == 0u) { return closest(ray,limit,anyHit); }
  var start = 0.0;
  for (var layer = 0u; layer <= 256u; layer++) {
    var h = closest(Ray(ray.o+ray.d*start,ray.d),limit-start,false);
    h.t += start;
    if (h.id == miss || layer == 256u) { return h; }
    let tri = scene[TRI]+36u*h.id;
    if (scene[tri+3u] != 4u) { return h; }
    let obj = objectSlot(h);
    let skin = scene[52u]+47u*scene[scene[OBJECT]+16u*obj+3u];
    let opacity = scalar(skin+32u)*imageSample(skin,interpolatedUv(h),false).w;
    let cut = scalar(skin+31u);
    if (cut == -2) {
      let seed = hash32(cutoutKey+8u*depth+select(0u,1u,anyHit));
      if (opacity > u01(hash32(seed+0x9e3779b9u*layer))) { return h; }
    } else if (opacity >= cut) { return h; }
    start = h.t+away(ray.o+ray.d*h.t);
    if (start >= limit) { break; }
  }
  return Hit(limit,0,0,miss,miss);
}
fn importedSurface(slot: u32, ink: Ink, n: vec3f, h: Hit, j: u32) -> Surface {
  let skin = scene[52u]+47u*slot;
  let uv = interpolatedUv(h);
  var m = ink;
  if (scene[54u] != 0u) {
    let tint = scene[54u]+12u*h.id;
    m.color *= loadVec(tint)*(1-h.u-h.v)+loadVec(tint+4u)*h.u+loadVec(tint+8u)*h.v;
  }
  m.color *= imageSample(skin,uv,true).xyz;
  let mr = imageSample(skin+10u,uv,false);
  m.rough *= mr.y;
  m.metal *= mr.z;
  if (scene[skin+20u] == 0u) { return Surface(m,n); }
  let a = importedUv(h.id,0u);
  let b = importedUv(h.id,1u)-a;
  let c = importedUv(h.id,2u)-a;
  let det = b.x*c.y-c.x*b.y;
  if (abs(det) <= 1e-20) { return Surface(m,n); }
  var e = loadVec(j+4u);
  var g = loadVec(j+8u);
  if (h.body != miss) {
    let axes = basis(h.body+16u);
    e = axes*e;
    g = axes*g;
  }
  let along = (e*c.y-g*b.y)/det;
  let t = unit(along-n*dot(along,n));
  if (dot(t,t) <= .5) { return Surface(m,n); }
  let sign = select(1.0,-1.0,dot(cross(n,t),(g*b.x-e*c.x)/det)<0);
  let q = imageSample(skin+20u,uv,false).xyz*2-1;
  let bump = scalar(skin+30u);
  return Surface(m,unit(t*(q.x*bump)-cross(n,t)*(sign*q.y*bump)+n*max(.01,q.z)));
}
fn texel(id: u32, uv: vec2f) -> vec3f {
  let desc = scene[MAP]+id*4u;
  let base = scene[desc];
  let w = scene[desc+1u];
  let h = scene[desc+2u];
  let q = fract(uv)*vec2f(f32(w),f32(h))-.5;
  let i = u32(i32(floor(q.x))+i32(w)) % w;
  let j = u32(i32(floor(q.y))+i32(h)) % h;
  let next = (i+1u) % w;
  let row0 = base+4u*j*w;
  let row1 = base+4u*((j+1u)%h)*w;
  return blend3(blend3(loadVec(row0+4u*i),loadVec(row0+4u*next),fract(q.x)),
                blend3(loadVec(row1+4u*i),loadVec(row1+4u*next),fract(q.x)),fract(q.y));
}
fn applyTexture(slot: u32, ink: Ink, normal: vec3f, p: vec3f, axes: mat3x3f) -> Surface {
  if (!allowTextures) {
    var plain = ink;
    plain.color = min(ink.color,vec3f(1));
    plain.rough = saturate(ink.rough);
    return Surface(plain,unit(normal+vec3f(0)));
  }
  let tx = scene[TEXTURE]+slot*16u;
  let u = loadVec(tx);
  let v = loadVec(tx+4u);
  let scale = scalar(tx+3u);
  let pattern = scene[tx+11u];
  let color = scene[tx+12u];
  let roughness = scene[tx+13u];
  let normalMap = scene[tx+14u];
  // Height is already baked into PhotoSet::relief before export.
  let uv = vec2f(.5+dot(p,u)/scale,.5-dot(p,v)/scale);
  var m = ink;
  var n = normal;
  if (color != 0u) { m.color *= texel(color,uv); }
  if (roughness != 0u) { m.rough = texel(roughness,uv).x; }
  if (normalMap != 0u) {
    let q = texel(normalMap,uv)*2-1;
    let a = axes*u;
    let t = unit(a-n*dot(a,n));
    if (dot(t,t) > .99) {
      var b = cross(n,t);
      if (dot(b,axes*v) < 0) { b = -b; }
      n = unit(t*q.x+b*q.y+n*max(.01,q.z));
    }
  }
  var bump = vec3f(0);
  switch pattern {
    case 1u: { // Wood
      let q = p*(50/scale);
      let drift = noise(q*vec3f(.03,.006,.03));
      let ring = (length(vec2f(q.x+74,q.z+41))+.035*q.y+4.2*drift+
                  .5*noise(q*vec3f(.16,.016,.16)))/3.1;
      let age = ring-floor(ring);
      let year = noise(vec3f(floor(ring)*.73,5,9));
      let late = ease(.12,.90,age)*(1-ease(.93,1,age));
      let fibre = noise(q*vec3f(1.3,.022,1.3))+.5*noise(q*vec3f(4.1,.07,4.1));
      let pore = field(q*vec3f(3.6,.11,3.6));
      let open = ease(.30,.72,pore.value);
      m.color *= clamp(1.06+.16*drift+.15*fibre-(.30+.16*year)*late-.34*open,.2,1.6);
      m.rough += .05*open-.03*late;
      bump = pore.grad*vec3f(.018,.001,.018);
    }
    case 2u: { // Brushed
      let grain = noise(p*vec3f(.03,9,9));
      let dull = noise(p*.26);
      m.rough += .045*grain+.024*dull;
      bump = field(p*vec3f(.11,10,10)).grad*vec3f(.0001,.0022,.0022);
    }
    case 3u: { // Glaze
      let f = field(p*1.6);
      bump = f.grad*.006;
      m.rough += f.value*.02;
    }
    case 4u: { // Foam
      let r = length(p.xz);
      let q = turn(p,.85*exp(-r*.08)+.22*noise(p*.13));
      let fine = field(p*7.5);
      let mottling = .50*noise(q*.26)+.24*noise(q*.67)+.13*noise(p*2.3)+.11*fine.value;
      let edge = ease(22,26,r);
      let center = 1-ease(1,4,r);
      let hue = saturate(.56+.70*mottling-.42*edge-.6*center);
      m.color *= blend3(vec3f(.24,.11,.05),vec3f(1.25,1.56,1.3),hue);
      m.rough = blend(.14,.42,hue);
      bump = fine.grad*.031+field(q*.88).grad*.034;
    }
    case 5u: { // Liquid
      let f = field(p*vec3f(2.9,.38,2.9));
      bump = f.grad*.042;
      m.color *= 1+.53*f.value;
    }
    case 6u: { // Weave
      let x = 6.28318530718*dot(u,p)/scale;
      let y = 6.28318530718*dot(v,p)/scale;
      let over = .5+.5*cos(x)*cos(y);
      let thread = blend(cos(2*x),cos(2*y),over);
      m.color *= .85+.13*thread+.055*noise(p*3);
      m.rough += .06*thread;
      bump = u*(.19*(1-over)*sin(2*x))+v*(.19*over*sin(2*y));
    }
    case 7u: { // Peel
      let pores = field(p*3.1);
      m.color *= 1+.23*noise(p*.54)+.085*pores.value;
      m.rough += .095*pores.value;
      bump = pores.grad*.042;
    }
    default: {}
  }
  m.color = min(m.color,vec3f(1));
  m.rough = saturate(m.rough);
  return Surface(m,unit(n+axes*bump));
}
fn floorInk(p: vec3f, normal: vec3f) -> Surface {
  var color = loadVec(FLOOR);
  var n = normal;
  if (scene[MARBLE] != 0u) {
    let q = p*1.45;
    let vein = q.x+.61*q.z+.67*noise(q)+.28*noise(q*3.6)+.09*noise(q*11)+.024*noise(q*48);
    let line = abs(fract(vein*.36)-.5);
    color *= 1-.32*bell(line/.032)-.32*bell(line/.006)+.09*noise(q*2)+.03*noise(q*28);
    n = unit(n+field(q*57).grad*.004);
  }
  return Surface(Ink(min(color,vec3f(1)),0,scalar(FLOW+1u),1,0,0),n);
}

struct BSDF {
  basis: mat3x3f, albedo: vec3f, f0: vec3f, wo: vec3f,
  ax: f32, ay: f32, spec: f32, skin: f32, edge: vec3f, missing: f32,
}
struct Scatter { value: vec3f, pdf: f32 }
fn fresnel(f0: vec3f, c: f32) -> vec3f { return f0+(1-f0)*p5(1-saturate(c)); }
fn makeBSDF(n: vec3f, axis: vec3f, view: vec3f, m: Ink) -> BSDF {
  var t = unit(fixedV(axis-fixedV(n*fixedDot(axis,n))));
  if (fixedDot(t,t) < .99) {
    t = unit(select(vec3f(0,-n.z,n.y),vec3f(-n.y,n.x,0),abs(n.z)<.95));
  }
  let basis = mat3x3f(t,fixedCross(n,t),n);
  let wo = local32(basis,view);
  let aspect = root32(1-fixedFloat(.9*m.aniso));
  let alpha = max(.001,sq(fixedFloat(m.rough+fixedFloat((min(m.rough,.105)-m.rough)*m.coat))));
  let skin = .04+.025*m.coat;
  let f0 = blend3(vec3f(skin),m.color,m.metal);
  let albedo = m.color*(1-m.metal);
  let spec = select(clamp(luma(fresnel(f0,wo.z))/(.01+luma(albedo)),.12,.9),1.0,m.metal == 1);
  var edge = vec3f(0);
  var missing = 0.0;
  if (scene[NODE] > 48u) {
    edge = (1-m.color)*(m.metal*scalar(51u));
    if (scene[50u] != 0u) {
      let mu = saturate(wo.z);
      let u = 64*mu/(mu+alpha*(1-mu));
      let v = 64*sqrt(alpha);
      let x = min(63u,u32(u));
      let y = min(63u,u32(v));
      let i = scene[50u]+65u*y+x;
      let E = clamp(blend(blend(scalar(i),scalar(i+1u),u-f32(x)),
                          blend(scalar(i+65u),scalar(i+66u),u-f32(x)),v-f32(y)),.001,1);
      missing = (1-E)/E;
    }
  }
  return BSDF(basis,albedo,f0,wo,div32(alpha,aspect),alpha*aspect,spec,skin,edge,missing);
}
fn smith(b: BSDF, d: vec3f) -> f32 {
  return 2*d.z/(d.z+sqrt(sq(b.ax*d.x)+sq(b.ay*d.y)+sq(d.z)));
}
fn layerEntry(i: u32, skin: f32) -> f32 {
  let index = scene[LAYER]+i*2u;
  return skin*scalar(index)+(1-skin)*scalar(index+1u);
}
fn rho(c: f32, y: u32, v: f32, skin: f32) -> f32 {
  let u = 32*saturate(c);
  let x = min(u32(u),31u);
  let a = y*33u+x;
  let k = u-f32(x);
  return blend(blend(layerEntry(a,skin),layerEntry(a+1u,skin),k),
               blend(layerEntry(a+33u,skin),layerEntry(a+34u,skin),k),v);
}
fn diffuse(b: BSDF, wi: vec3f) -> vec3f {
  if (b.spec == 1) { return vec3f(0); }
  let v = 32*saturate(sqrt(sqrt(b.ax*b.ay)));
  let y = min(u32(v),31u);
  let k = v-f32(y);
  let i = 1089u+y;
  let avg = blend(layerEntry(i,b.skin),layerEntry(i+1u,b.skin),k);
  return b.albedo*((1-rho(wi.z,y,k,b.skin))*(1-rho(b.wo.z,y,k,b.skin)))/(1-avg);
}
fn evalBSDF(b: BSDF, direction: vec3f) -> Scatter {
  let wi = transpose(b.basis)*direction;
  if (wi.z <= 0 || b.wo.z <= 0) { return Scatter(vec3f(0),0); }
  let h = unit(wi+b.wo);
  let ggx = 1/(pi*b.ax*b.ay*sq(sq(h.x/b.ax)+sq(h.y/b.ay)+sq(h.z)));
  let p = ggx*smith(b,b.wo)/max(4*b.wo.z,1e-8);
  let cosine = saturate(dot(b.wo,h));
  var f = fresnel(b.f0,cosine);
  if (any(b.edge != vec3f(0))) {
    let c82 = .139173101;
    f = saturate(f-b.edge*(cosine*(1-cosine)*p5(1-cosine)/(c82*(1-c82))));
  }
  f *= 1+b.f0*b.missing;
  return Scatter(f*(p*smith(b,wi))+diffuse(b,wi)*(wi.z/pi),b.spec*p+(1-b.spec)*wi.z/pi);
}
// Built-in trig accuracy varies by driver. A small direction error can
// choose another occluder or HDR texel. Sampling angles are bounded by
// 3*pi (including panorama rotation); not for arbitrary texture phases.
// Range reduce by pi/2 (split into two floats) before evaluating on [-pi/4, pi/4].

fn circle(angle: f32) -> vec2f {
  let a = fixedFloat(angle);
  let k = round(a * .6366197723675814);
  let z = fixedFloat(a-k*1.5703125);
  let w = fixedFloat(k*.00048382679489661923);
  let x = fixedFloat(z-w);
  let e = fixedFloat(z-x)-w;
  let t = fixedFloat(x*x);
  let p = residual(x,x,t);
  let z3 = fixedFloat(x*t);
  let q3 = residual(x,t,z3)+x*p;
  let r = fixedFloat(z3*.16666667163372039795);
  let sr = ((residual(z3,.16666667163372039795,r)-z3*.000000004967053731282552)+q3*.16666666666666666);
  let ss = t*(.008333333333333333+t*(-.0001984126984126984+t*(.000002755731922398589-t*.00000002505210838544172)));
  let cc = .041666666666666664+t*(-.001388888888888889+t*(.0000248015873015873+t*(-.000000275573192239859+t*.00000000208767569878681)));
  let head = fixedFloat(1-.5*t);
  let c = head+fixedFloat(fixedFloat((1-head)-.5*t)+((t*t*cc-.5*p)-x*e));
  let root = fixedFloat(x-r);
  let s = root+fixedFloat(fixedFloat((x-root)-r)+(z3*ss-sr+e*c));
  let q = i32(k) & 3;
  let v = select(vec2f(c,s),vec2f(-s,c),(q & 1) != 0);
  return select(v,-v,q >= 2);
}

fn sampleBSDF(b: BSDF, choice: f32, u: f32, v: f32) -> vec3f {
  let r = root32(u);
  let disk = circle(tau*v);
  let x = fixedFloat(r*disk.x);
  var y = fixedFloat(r*disk.y);
  if (choice >= b.spec) { return world32(b.basis, vec3f(x,y,root32(max(0,1-u)))); }
  let view = unit(vec3f(b.ax*b.wo.x,b.ay*b.wo.y,b.wo.z));
  let a = select(vec3f(1,0,0),unit(vec3f(-view.y,view.x,0)),view.z < .999999);
  let c = fixedCross(view,a);
  let y0 = root32(max(0,1-fixedFloat(x*x)));
  y = fixedFloat(y0+fixedFloat((y-y0)*(.5*(1+view.z))));
  let h = sum3(a*x,c*y,view*root32(max(0,fixedFloat(1-fixedFloat(x*x))-fixedFloat(y*y))));
  return world32(b.basis,reflect32(-b.wo,unit(vec3f(b.ax*h.x,b.ay*h.y,max(0,h.z)))));
}

struct Panel { p: vec3f, width: f32, x: vec3f, height: f32, y: vec3f, n: vec3f, rgb: vec3f }
fn panel(i: u32) -> Panel {
  let j = scene[LIGHT]+i*20u;
  return Panel(loadVec(j),scalar(j+3u),loadVec(j+4u),scalar(j+7u),loadVec(j+8u),loadVec(j+12u),loadVec(j+16u));
}
struct Emitter { t: f32, pdf: f32, id: u32 }
fn emitter(ray: Ray, limit: f32) -> Emitter {
  var hit = Emitter(limit,0,miss);
  for (var i = 0u; i < scene[LIGHT_COUNT]; i++) {
    let b = panel(i);
    let c = -dot(ray.d,b.n);
    if (c < 1e-6) { continue; }
    let dist = dot(ray.o-b.p,b.n)/c;
    if (dist < eps || dist >= hit.t) { continue; }
    let p = ray.o+ray.d*dist-b.p;
    if (abs(dot(p,b.x)) > b.width*.5 || abs(dot(p,b.y)) > b.height*.5) { continue; }
    hit = Emitter(dist,sq(dist)/(c*b.width*b.height*f32(scene[LIGHT_COUNT])),i);
  }
  return hit;
}
struct Sky { value: vec3f, pdf: f32 }
fn skyTexel(texels: u32, x: u32, y: i32) -> vec3f {
  let row = u32(clamp(y,0,i32(scene[scene[ENV]+1u])-1));
  return loadVec(texels+4u*(row*scene[scene[ENV]]+x));
}
fn sky(d: vec3f) -> Sky {
  let gain = scalar(UP+3u);
  let e = scene[ENV];
  if (!allowEnvironment || e == 0u) { return Sky(vec3f(.16*gain),0); }
  let w = scene[e];
  let h = scene[e+1u];
  let texels = e+5u+h+w*h+scene[e+3u]*h;
  let x = fract((atan2(d.x,d.z)-scalar(e+2u))/tau+.5)*f32(w);
  let y = acos(clamp(d.y,-1,1))*f32(h)/pi;
  let pdf = scalar(texels+4u*(min(u32(y),h-1u)*w+min(u32(x),w-1u))+3u);
  let i = u32(i32(floor(x-.5))+i32(w)) % w;
  let j = (i+1u) % w;
  let r = i32(floor(y-.5));
  let k = fract(x-.5);
  return Sky(gain*blend3(blend3(skyTexel(texels,i,r),skyTexel(texels,j,r),k),
                         blend3(skyTexel(texels,i,r+1),skyTexel(texels,j,r+1),k),fract(y-.5)),pdf);
}
fn lookupCdf(base: u32, count: u32, stride: u32, t: f32) -> vec2f {
  let q = min(u32(t*16777216.0),16777215u);
  var lo = 0u;
  var hi = count-1u;
  while (lo < hi) {
    let mid = (lo+hi)/2u;
    if (scene[base+mid*stride] > q) { hi = mid; } else { lo = mid+1u; }
  }
  var left = 0u;
  if (lo > 0u) { left = scene[base+(lo-1u)*stride]; }
  return vec2f(f32(lo),f32(q-left)/f32(max(1u,scene[base+lo*stride]-left)));
}
fn sampleSky(u: f32, v: f32, w: f32) -> vec4f {
  let e = scene[ENV];
  let width = scene[e];
  let height = scene[e+1u];
  let cdf = e+5u+height;
  if (scene[e+3u] != 0u) {
    let row = lookupCdf(cdf,height,width+1u,u);
    let y = u32(row.x);
    let col = lookupCdf(cdf+y*(width+1u)+1u,width,1u,w);
    let phi = ((col.x+col.y)/f32(width)-.5)*tau+scalar(e+2u);
    let c = blend(scalar(e+4u+y),scalar(e+5u+y),row.y);
    let sinTheta = sqrt(max(0,1-c*c));
    let azimuth = circle(phi);
    let offset = cdf+(width+1u)*height+4u*(y*width+u32(col.x));
    return vec4f(sinTheta*azimuth.y,c,sinTheta*azimuth.x,scalar(offset+3u));
  }
  let q = min(u32(u*16777216.0),16777215u);
  var lo = 0u;
  var hi = width*height-1u;
  while (lo < hi) {
    let middle = (lo+hi)/2u;
    if (scene[cdf+middle] > q) { hi = middle; } else { lo = middle+1u; }
  }
  let y = lo/width;
  let phi = ((f32(lo%width)+v)/f32(width)-.5)*tau+scalar(e+2u);
  let c = blend(scalar(e+4u+y),scalar(e+5u+y),w);
  let s = sqrt(max(0,1-c*c));
  let azimuth = circle(phi);
  return vec4f(s*azimuth.y,c,s*azimuth.x,scalar(cdf+width*height+4u*lo+3u));
}
fn mis(p: f32, q: f32) -> f32 { return sq(p)/(sq(p)+sq(q)+1e-30); }
fn fogSpan(ray: Ray, t: f32) -> vec2f {
  if ((flags() & 2048u) == 0u) { return vec2f(0); }
  let lo = loadVec(scene[60u]+12u);
  let hi = loadVec(scene[60u]+16u);
  var start = 0.0;
  var end = t;
  for (var i = 0; i < 3; i++) {
    if (abs(ray.d[i]) < 1e-9) {
      if (ray.o[i] < lo[i] || ray.o[i] > hi[i]) { return vec2f(0); }
    } else {
      let a = (lo[i]-ray.o[i])/ray.d[i];
      let b = (hi[i]-ray.o[i])/ray.d[i];
      start = max(start,min(a,b));
      end = min(end,max(a,b));
    }
  }
  return vec2f(start,max(start,end));
}
// Compact parabolic density kernels. Integral of the clipped chord, in dm.
fn fogOptical(ray: Ray, span: vec2f) -> f32 {
  let a = scene[60u];
  var sum = scalar(a+11u)*(span.y-span.x);
  let count = u32(scalar(a+19u));
  for (var i = 0u; i < count; i++) {
    let j = a+20u+12u*scene[61u]+8u*i;
    let q = loadVec(j)-ray.o;
    let t = dot(q,ray.d);
    let offset = q-ray.d*t;
    let r2 = sq(scalar(j+3u));
    let chord = r2-dot(offset,offset);
    if (chord <= 0) { continue; }
    let s = sqrt(chord);
    let lo = max(-s,span.x-t);
    let hi = min(s,span.y-t);
    if (lo < hi) {
      sum += scalar(j+4u)*(hi-lo)*max(0,chord-(lo*lo+lo*hi+hi*hi)/3)/r2;
    }
  }
  return sum;
}
fn fogEvent(ray: Ray, span: vec2f, depth: f32) -> f32 {
  if (scalar(scene[60u]+19u) == 0) { return span.x+depth/scalar(scene[60u]+11u); }
  var lo = span.x;
  var hi = span.y;
  for (var i = 0; i < 20; i++) {
    let m = (lo+hi)*.5;
    if (fogOptical(ray,vec2f(span.x,m)) < depth) { lo=m; } else { hi=m; }
  }
  return (lo+hi)*.5;
}
fn phasePdf(c: f32) -> f32 {
  let g = scalar(scene[60u]+15u);
  return (1-g*g)/(4*pi*pow(max(.0001,1+g*g-2*g*c),1.5));
}
fn lightSample(s: PathSamples, i: u32, fog: bool) -> f32 {
  if (fog) { return extra(s,i+10u); }
  if (i >= 14u) { return extra(s,i); }
  return sampleAt(s,i);
}
struct LightRay { d: vec3f, t: f32, rgb: vec3f, pdf: f32 }
fn lamp(o: vec3f, id: u32) -> LightRay {
  let j = scene[60u]+20u+12u*id;
  let kind = scene[j+3u];
  let direction = loadVec(j+4u);
  let power = loadVec(j+8u);
  if (kind == 0u) { return LightRay(-direction,1e14,power,1); }
  let v = loadVec(j)-o;
  let t = length(v);
  let d = unit(v);
  var cone = 1.0;
  if (kind == 2u) { cone = ease(scalar(j+11u),scalar(j+7u),-dot(d,direction)); }
  return LightRay(d,t,power*(cone*100/max(1e-4,sq(t))),1);
}
fn emission(skin: u32, uv: vec2f) -> vec3f {
  return loadVec(skin+43u)*imageSample(skin+33u,uv,true).xyz;
}
fn glowPdf(skin: u32, t: f32, c: f32) -> f32 {
  return scalar(skin+46u)*sq(t)/max(1e-6,abs(c));
}
fn glowLight(o: vec3f, s: PathSamples, fog: bool) -> LightRay {
  let sample = lightSample(s,16u,fog);
  let base = scene[64u];
  var start = 0u;
  var stop = scene[65u]-1u;
  while (start < stop) {
    let middle = (start+stop)/2u;
    if (sample < scalar(base+middle*24u+3u)) { stop = middle; }
    else { start = middle+1u; }
  }
  var xy = vec2f(lightSample(s,17u,fog),lightSample(s,18u,fog));
  if (xy.x+xy.y > 1) { xy = 1-xy; }
  let i = base+start*24u;
  let ab = loadVec(i+4u);
  let ac = loadVec(i+8u);
  let delta = loadVec(i)+ab*xy.x+ac*xy.y-o;
  let t = length(delta);
  let d = unit(delta);
  let c = dot(unit(cross(ab,ac)),d);
  if (abs(c) <= 1e-4 || t <= 4*eps) { return LightRay(); }
  let attr = loadVec(i+12u)*(1-xy.x-xy.y)+loadVec(i+16u)*xy.x+loadVec(i+20u)*xy.y;
  let slot = scene[52u]+scene[i+7u]*47u;
  return LightRay(d,t-max(2*away(o),t*1e-4),emission(slot,attr.yz),glowPdf(slot,t,c));
}
fn faces(g: vec3f, bsdf: BSDF, d: vec3f, fog: bool) -> bool {
  return fog || (dot(d,g) > 0 && dot(d,bsdf.basis[2]) > 0 && bsdf.wo.z > 0);
}
// One sample per kind of light. Both haze and solid surfaces share visibility.
fn floorCone(p: vec3f) -> vec4f {
  let base = scene[67u];
  let q = (p.xz-loadVec(base).xz)*scalar(base+3u);
  if (any(q < vec2f(0)) || any(q >= vec2f(128))) { return vec4f(0); }
  let i = base+4u+4u*(u32(q.y)*128u+u32(q.x));
  return vec4f(loadVec(i),scalar(i+3u));
}
fn guidedPdf(cone: vec4f, d: vec3f, other: f32) -> f32 {
  if (cone.w <= 0) { return other; }
  return .5*(other+select(0.,1/(tau*cone.w),dot(d,cone.xyz) >= 1-cone.w));
}
fn direct(o: vec3f, g: vec3f, bsdf: BSDF, s: PathSamples, fog: bool, cone: vec4f) -> vec3f {
  var total = vec3f(0);
  let count = select(2u,5u,(flags() & (512u|1024u|8192u)) != 0u);
  for (var k = 0u; k < count; k++) {
    var q: LightRay;
    if (k == 0u) {
      let n = scene[LIGHT_COUNT];
      if (n == 0u) { continue; }
      let b = panel(min(u32(lightSample(s,4u,fog)*f32(n)),n-1u));
      let offsetX = fixedFloat((lightSample(s,5u,fog)-.5)*b.width);
      let offsetY = fixedFloat((lightSample(s,6u,fog)-.5)*b.height);
      let delta = fixedV(sum3(b.p,b.x*offsetX,b.y*offsetY)-o);
      let t = length(delta);
      let d = unit(delta);
      let c = -fixedDot(b.n,d);
      if (c <= 1e-6) { continue; }
      q = LightRay(d,t,b.rgb,sq(t)/(b.width*b.height*c*f32(n)));
    } else if (k == 1u) {
      if (!allowEnvironment || scene[ENV] == 0u || scalar(UP+3u) <= 0) { continue; }
      let e = sampleSky(lightSample(s,7u,fog),lightSample(s,8u,fog),lightSample(s,9u,fog));
      q = LightRay(e.xyz,1e14,vec3f(0),e.w);
    } else if (k == 2u) {
      if ((flags() & 512u) == 0u) { continue; }
      let j = scene[60u];
      let sun = loadVec(j);
      let c = 1-lightSample(s,14u,fog)*(1-scalar(j+3u));
      let ring = circle(tau*lightSample(s,15u,fog))*sqrt(max(0,1-c*c));
      let x = perpendicular(sun);
      let d = unit(x*ring.x+cross(sun,x)*ring.y+sun*c);
      q = LightRay(d,1e14,loadVec(j+4u),1/scalar(j+7u));
    } else if (k == 3u) {
      if ((flags() & 8192u) == 0u) { continue; }
      q = glowLight(o,s,fog);
    } else {
      if ((flags() & 1024u) == 0u) { continue; }
      var energy = 0.0;
      for (var id = 0u; id < scene[61u]; id++) {
        let l = lamp(o,id);
        if (faces(g,bsdf,l.d,fog)) { energy += luma(l.rgb); }
      }
      var pick = lightSample(s,19u,fog)*energy;
      for (var id = 0u; id < scene[61u]; id++) {
        let l = lamp(o,id);
        if (!faces(g,bsdf,l.d,fog)) { continue; }
        let share = luma(l.rgb);
        pick -= share;
        if (share > 0 && pick < 0) {
          q = l;
          q.pdf = share/energy;
          break;
        }
      }
    }
    if (q.pdf <= 0 || !faces(g,bsdf,q.d,fog)) { continue; }
    let shadow = Ray(o,q.d);
    if (plane(shadow).t < q.t || intersect(shadow,q.t,true,s.depth).id != miss ||
        emitter(shadow,q.t-eps).id != miss) { continue; }
    var f: Scatter;
    if (fog) {
      let v = phasePdf(dot(q.d,g));
      f = Scatter(vec3f(v),v);
    } else {
      f = evalBSDF(bsdf,q.d);
      f.pdf = guidedPdf(cone,q.d,f.pdf);
    }
    if (f.pdf <= 0) { continue; }
    if (k == 1u) { q.rgb = sky(q.d).value; }
    if ((flags() & 2048u) != 0u) {
      let span = fogSpan(shadow,q.t);
      q.rgb *= exp(-fogOptical(shadow,span));
    }
    total += q.rgb*f.value*(select(mis(q.pdf,f.pdf),1.0,k == 4u)/q.pdf);
  }
  return total;
}
fn dielectric(d: vec3f, n: vec3f, a: f32, b: f32) -> vec4f {
  if (a == b) { return vec4f(d,0); }
  let ci = saturate(-dot(d,n));
  let eta = a/b;
  let k = 1-sq(eta)*(1-sq(ci));
  if (k <= 0) { return vec4f(0,0,0,1); }
  let ct = sqrt(k);
  let rs = (a*ci-b*ct)/(a*ci+b*ct);
  let rp = (a*ct-b*ci)/(a*ct+b*ci);
  return vec4f(unit(d*eta+n*(eta*ci-ct)),saturate(.5*(sq(rs)+sq(rp))));
}
fn airy(r: f32, t: f32, cs: vec3f, sn: vec3f) -> vec3f {
  let a = r+t*cs;
  let b = t*sn;
  let c = 1+r*t*cs;
  let d = r*t*sn;
  return clamp((a*a+b*b)/max(vec3f(1e-12),c*c+d*d),vec3f(0),vec3f(1));
}
// A dielectric film with the incident medium on both sides.
fn filmReflect(ci: f32, a: f32, b: f32, nm: f32) -> vec3f {
  if (nm <= 0) { return vec3f(0); }
  let k = sq(a/b)*max(0,1-ci*ci);
  if (k >= 1) { return vec3f(1); }
  let c = sqrt(1-k);
  let k2 = sq(b/a)*max(0,1-c*c);
  if (k2 >= 1) { return vec3f(1); }
  let outC = sqrt(1-k2);
  let phase = (2*tau*b*nm*c)/vec3f(610,540,460);
  let sn = sin(phase);
  let cs = cos(phase);
  let s = airy((a*ci-b*c)/(a*ci+b*c),(b*c-a*outC)/(b*c+a*outC),cs,sn);
  let p = airy((b*ci-a*c)/(b*ci+a*c),(a*c-b*outC)/(a*c+b*outC),cs,sn);
  return .5*(s+p);
}
fn bandIor(base: f32, amount: f32, channel: i32) -> f32 {
  return select(base+(base-1)*(.06*amount*f32(channel-1)),base,channel < 0);
}
struct GlassEvent { d: vec3f, weight: vec3f, ior: f32, channel: i32, transmitted: bool }
fn sampleGlass(s: PathSamples, d: vec3f, normal: vec3f, g: vec3f, source: f32,
               dest: f32, channel: i32) -> GlassEvent {
  let rough = scalar(58u);
  let dispersion = scalar(59u);
  let alpha = max(.001,sq(rough));
  var n = select(normal,g,dot(d,normal) >= -.0001 || dot(normal,g) < .15);
  var h = n;
  if (rough > 0) {
    let t = perpendicular(n);
    let b = cross(n,t);
    let disk = circle(tau*sampleAt(s,5u))*sqrt(sampleAt(s,4u));
    let view = unit(-vec3f(alpha*dot(d,t),alpha*dot(d,b),dot(d,n)));
    let x = select(vec3f(1,0,0),unit(vec3f(-view.y,view.x,0)),view.z < .999999);
    let v = blend(sqrt(max(0,1-sq(disk.x))),disk.y,.5*(1+view.z));
    let m = x*disk.x+cross(view,x)*v+view*sqrt(max(0,1-sq(disk.x)-sq(v)));
    h = mat3x3f(t,b,n)*unit(vec3f(alpha*m.x,alpha*m.y,max(0,m.z)));
    if (dot(d,h) >= 0) { return GlassEvent(); }
  }
  let pick = dispersion > 0 && channel < 0;
  let ior = bandIor(dest,dispersion,channel);
  var split: array<vec4f,3>;
  var reflected: vec3f;
  for (var passId = 0; passId < 2; passId++) {
    reflected = reflect(d,h);
    var wrongSide = dot(reflected,g) <= 0;
    for (var j = 0; j < select(1,3,pick); j++) {
      split[j] = dielectric(d,h,source,select(ior,bandIor(dest,dispersion,j),pick));
      wrongSide = wrongSide || (split[j].w < 1 && dot(split[j].xyz,g) >= 0);
    }
    if (rough > 0 || !wrongSide) { break; }
    h = g;
    n = g;
  }
  let r = vec3f(split[0].w,split[1].w,split[2].w);
  let p = select(r.x,(r.x+r.y+r.z)/3,pick);
  var event = GlassEvent(reflected,vec3f(1),ior,channel,false);
  if (sampleAt(s,12u) < p) {
    if (pick) { event.weight = r/p; }
  } else {
    let k = select(0,min(i32(3*sampleAt(s,6u)),2),pick);
    if (split[k].w >= 1) { return GlassEvent(); }
    event.transmitted = true;
    event.d = split[k].xyz;
    if (pick) {
      event.channel = k;
      event.ior = bandIor(dest,dispersion,k);
      event.weight = vec3f(0);
      event.weight[k] = 3*(1-split[k].w)/(1-p);
    }
  }
  let side = select(1.0,-1.0,event.transmitted);
  let z = side*dot(event.d,n);
  if (z <= 0 || side*dot(event.d,g) <= 0) { return GlassEvent(); }
  if (rough > 0 && !(event.transmitted && source == event.ior)) {
    event.weight *= 2*z/(z+sqrt(sq(z)+sq(alpha)*max(0,1-sq(z))));
  }
  event.d = unit(event.d);
  return event;
}
fn plume(ray: Ray, hit: f32, background: vec3f) -> vec3f {
  let density = scalar(FLOW+2u);
  if (density == 0) { return background; }
  let seconds = scalar(FLOW+3u);
  let height = scalar(VAPOR+3u);
  let delta = (ray.o-loadVec(VAPOR))/height-vec3f(0,.5,0);
  let mid = -dot(delta,ray.d);
  let closest = delta+ray.d*mid;
  let reach = .43-dot(closest,closest);
  if (reach <= 0) { return background; }
  let lo = max(0,mid-sqrt(reach));
  let hi = min(hit/height,mid+sqrt(reach));
  if (hi <= lo) { return background; }
  let stride = (hi-lo)/24;
  var depth = 0.0;
  for (var i = 0u; i < 24u; i++) {
    var p = delta+ray.d*(lo+(f32(i)+.5)*stride)+vec3f(0,.5,0);
    let y = p.y;
    if (y <= 0 || y >= 1) { continue; }
    let drift = y-.46*seconds;
    p.x -= .13*y*sin(7*drift+seconds);
    p.z += .08*y*cos(9*drift);
    let radius = .16+.08*y;
    let d2 = dot(p.xz,p.xz)/sq(radius);
    if (d2 > 4) { continue; }
    let q = vec3f(p.x,drift,p.z)*vec3f(10,3.5,10);
    let n = noise(q)+.4*noise(q*2.4);
    let envelope = ease(0,.13,y)*ease(1,.18,y)*ease(4,2,d2);
    depth += envelope*exp(-d2)*sq(saturate(.48+n));
  }
  return blend3(background,vec3f(.84,.9,.98),1-exp(-depth*stride*density));
}
struct Features { albedo: vec3f, normal: vec3f }
fn trace(primary: Ray, pixel: u32, step: u32, guides: ptr<function,Features>) -> vec3f {
  var record = (flags() & 2u) != 0u;
  var ray = primary;
  var result = vec3f(0);
  var weight = vec3f(1);
  var prev = 0.0;
  var first = f32(far);
  var medium = air;
  var channel = -1;
  var band = 0u;
  var layers: array<u32,32>;
  var level = 0u;
  for (var depth = 0u; depth <= scene[BOUNCES]; depth++) {
    let s = pathSamples(pixel,step,depth);
    let ground = plane(ray);
    let h = intersect(ray,ground.t,false,s.depth);
    var light = Emitter(min(h.t,ground.t),0,miss);
    if (depth > 0u || (flags() & 131072u) == 0u) {
      light = emitter(ray,light.t);
    }
    let t = light.t;
    if (depth == 0u) { first = t; }
    if (level > 0u) {
      if ((flags() & 64u) != 0u) {
        let slot = scene[57u]+8u*layers[level-1u];
        let volume = vec4f(loadVec(slot),scalar(slot+3u));
        if (volume.z > 0) {
          let travel = -log(1-extra(s,4u))*volume.z;
          if (travel < t) {
            if (depth == scene[BOUNCES]) { break; }
            weight *= exp(-medium.xyz*travel);
            ray = Ray(ray.o+ray.d*travel,scatterPhase(ray.d,volume.w,extra(s,5u),extra(s,6u)));
            prev = 0;
            continue;
          }
        }
      }
      if (light.id != miss) { weight *= exp(-medium.xyz*t); }
    }
    if ((flags() & 2048u) != 0u && medium.w == 1) {
      let span = fogSpan(ray,t);
      if (span.y > span.x) {
        let a = scene[60u]+8u;
        let color = loadVec(a);
        let share = 1-exp(-fogOptical(ray,span));
        let p = ray.o+ray.d*fogEvent(ray,span,-log(1-extra(s,0u)*share));
        result += weight*color*share*direct(p,ray.d,BSDF(),s,true,vec4f(0));
        if (depth == scene[BOUNCES]) {
          weight *= 1-share;
        } else if (extra(s,1u) < share) {
          if (record) {
            if (t < 1e14 && light.id == miss) {
              var n = ground.n;
              var tint = loadVec(FLOOR);
              if (h.id != miss) {
                let j = scene[TRI]+36u*h.id;
                let o = objectSlot(h);
                tint = loadInk(scene[scene[OBJECT]+16u*o+3u]).color;
                n = normalOf(h,loadVec(j+12u)*(1-h.u-h.v)+loadVec(j+16u)*h.u+loadVec(j+20u)*h.v);
              }
              (*guides).normal += select(n,-n,fixedDot(n,ray.d) > 0);
              (*guides).albedo += tint;
            } else {
              (*guides).albedo += vec3f(1);
            }
            record = false;
          }
          let d = scatterPhase(ray.d,scalar(a+7u),extra(s,2u),extra(s,3u));
          prev = phasePdf(fixedDot(d,ray.d));
          weight *= color;
          ray = Ray(p,d);
          if (depth >= 3u) {
            if (sampleAt(s,13u) >= .8) { break; }
            weight *= 1.25;
          }
          continue;
        }
      }
    }
    if (light.id != miss || t >= 1e14) {
      var seen = Sky(vec3f(0),light.pdf);
      if (light.id != miss) { seen.value = panel(light.id).rgb; } else { seen = sky(ray.d); }
      if (light.id == miss && (flags() & 512u) != 0u) {
        let j = scene[60u];
        if (fixedDot(ray.d,loadVec(j)) >= scalar(j+3u)) {
          result += weight*loadVec(j+4u)*select(1.0,mis(prev,1/scalar(j+7u)),prev > 0);
        }
      }
      if (record) { (*guides).albedo += min(weight*seen.value,vec3f(1)); }
      result += weight*seen.value*select(1.0,mis(prev,seen.pdf),prev > 0);
      break;
    }
    if (depth == scene[BOUNCES]) { break; }
    weight *= exp(-medium.xyz*t);
    let p = ray.o+fixedV(ray.d*t);
    var g = ground.n;
    var axis = vec3f(1,0,0);
    var surface: Surface;
    if (h.id == miss) {
      surface = floorInk(p,g);
    } else {
      let j = scene[TRI]+36u*h.id;
      let w = fixedFloat(fixedFloat(1-h.u)-h.v);
      let obj = objectSlot(h);
      let o = scene[OBJECT]+obj*16u;
      let slot = scene[o+3u];
      let m = loadInk(slot);
      let ng = fixedCross(loadVec(j+4u),loadVec(j+8u));
      g = normalOf(h,ng);
      let front = fixedDot(g,ray.d) < 0;
      if (!front) { g = -g; }
      var nn = sum3(loadVec(j+12u)*w,loadVec(j+16u)*h.u,loadVec(j+20u)*h.v);
      if (fixedDot(nn,nn) < 1e-8) { nn = ng; }
      var n = normalOf(h,nn);
      if (fixedDot(n,g) < 0) { n = -n; }
      if (allowGlass && m.ior > 1) {
        if (fixedDot(n,ray.d) >= 0) { n = g; }
        let nested = (flags() & 128u) != 0u;
        var next = select(air,vec4f((1-m.color)*2,m.ior),front);
        var transmitted = false;
        let optical = (flags() & 64u) != 0u;
        if (front && optical) { next = vec4f(loadVec(scene[57u]+slot*8u+4u),m.ior); }
        if (optical && scalar(scene[57u]+slot*8u) > 0) {
          let film = scene[57u]+slot*8u;
          let y = localPoint(h,j).y;
          let nm = clamp(scalar(film)+y*scalar(film+1u),0,10000);
          let r = filmReflect(saturate(-fixedDot(ray.d,n)),medium.w,m.ior,nm);
          let probability = (r.x+r.y+r.z)/3;
          if (sampleAt(s,12u) < probability) {
            let d = reflect32(ray.d,n);
            ray = Ray(p+fixedV(g*away(p)),select(reflect32(ray.d,g),d,fixedDot(d,g) > 0));
            weight *= r/probability;
          } else {
            ray = Ray(p-fixedV(g*away(p)),ray.d);
            weight *= (1-r)/(1-probability);
          }
          prev = 0;
          continue;
        }
        if (!front && nested && level >= 2u) {
          let outer = loadInk(layers[level-2u]);
          next = vec4f((1-outer.color)*2,outer.ior);
          if (optical) {
            next = vec4f(loadVec(scene[57u]+layers[level-2u]*8u+4u),outer.ior);
          }
        }
        if ((flags() & 16384u) != 0u) {
          if (band == 0u) {
            band = scene[66u]+4u*min(11u,u32(12*sampleAt(s,6u)));
            weight *= loadVec(band);
          }
          next.w += (next.w-1)*scalar(band+3u);
        }
        if ((flags() & 256u) != 0u) {
          let event = sampleGlass(s,ray.d,n,g,medium.w,next.w,channel);
          if (all(event.weight == vec3f(0))) { break; }
          transmitted = event.transmitted;
          weight *= event.weight;
          channel = event.channel;
          next.w = event.ior;
          ray = Ray(p+g*select(away(p),-away(p),transmitted),event.d);
        } else {
          var split = dielectric(ray.d,n,medium.w,next.w);
          if (fixedDot(split.xyz,g) > 0) { split = dielectric(ray.d,g,medium.w,next.w); }
          if (sampleAt(s,12u) < split.w) {
            let d = reflect32(ray.d,n);
            ray = Ray(p+fixedV(g*away(p)),select(reflect32(ray.d,g),d,fixedDot(d,g) > 0));
          } else {
            transmitted = true;
            ray = Ray(p-fixedV(g*away(p)),split.xyz);
          }
        }
        if (transmitted) {
          if (nested || (flags() & 64u) != 0u) {
            if (front) {
              if (!nested) { level = 0u; }
              layers[level] = slot;
              level++;
            } else if (level > 0u) { level--; }
          }
          medium = next;
        }
        prev = 0;
        continue;
      }
      axis = loadVec(o+4u);
      let axes = mat3x3f(axis,loadVec(o+8u),loadVec(o+12u));
      let local = localPoint(h,j);
      var input = Surface(m,n);
      if ((flags() & 4u) != 0u) {
        input = importedSurface(slot,m,n,h,j);
        let skin = scene[52u]+47u*slot;
        if (scalar(skin+46u) > 0) {
          let lightPdf = glowPdf(skin,t,fixedDot(g,ray.d));
          result += weight*emission(skin,interpolatedUv(h))*select(1.0,mis(prev,lightPdf),prev > 0);
        }
      }
      surface = applyTexture(slot,input.ink,input.n,local,axes);
    }
    var n = surface.n;
    if (fixedDot(n,ray.d) > -.0001 || fixedDot(n,g) < .15) { n = g; }
    if (record) {
      (*guides).albedo += weight*surface.ink.color;
      (*guides).normal += n;
      record = false;
    }
    let bsdf = makeBSDF(n,axis,-ray.d,surface.ink);
    let origin = fixedV(p+fixedV(g*away(p)));
    var cone = vec4f(0);
    if ((flags() & 32768u) != 0u && h.id == miss && abs(p.y) < .001) { cone = floorCone(p); }
    result += weight*direct(origin,g,bsdf,s,false,cone);
    var d = sampleBSDF(bsdf,sampleAt(s,10u),sampleAt(s,11u),sampleAt(s,12u));
    if (cone.w > 0 && extra(s,32u) < .5) {
      let c = 1-cone.w*sampleAt(s,10u);
      let v = circle(tau*sampleAt(s,11u))*sqrt(max(0.,1-c*c));
      let x = perpendicular(cone.xyz);
      d = unit(cone.xyz*c+x*v.x+fixedCross(cone.xyz,x)*v.y);
    }
    if (fixedDot(g,d) <= 0) { break; }
    var f = evalBSDF(bsdf,d);
    f.pdf = guidedPdf(cone,d,f.pdf);
    if (f.pdf <= 1e-12) { break; }
    prev = f.pdf;
    weight *= f.value/prev;
    ray = Ray(origin,unit(d));
    if (depth >= 3u) {
      let survive = clamp(max(weight.x,max(weight.y,weight.z)),.1,.95);
      if (sampleAt(s,13u) >= survive) { break; }
      weight *= 1.0/survive;
    }
  }
  return plume(primary,first,result);
}

fn camera(index: u32, pixel: u32, step: u32) -> Ray {
  let width = batch.width;
  let u = div32(fixedFloat(f32(index%width)+cameraSample(pixel,step,0u)),f32(width));
  let v = div32(fixedFloat(f32(index/width)+cameraSample(pixel,step,1u)),f32(batch.height));
  let aspect = div32(f32(width),f32(batch.height));
  let right = loadVec(RIGHT);
  let up = loadVec(UP);
  var offset = vec3f(0);
  let aperture = scalar(EYE+3u);
  if (aperture > 0) {
    let r = fixedFloat(aperture*root32(cameraSample(pixel,step,2u)));
    let phi = tau*cameraSample(pixel,step,3u);
    let lens = circle(phi);
    offset = fixedV((fixedV(right*lens.x)+fixedV(up*lens.y))*r);
  }
  let film = fixedV((fixedV(right*fixedFloat((2*u-1)*aspect))+fixedV(up*(1-2*v)))*scalar(FORWARD+3u));
  return Ray(fixedV(loadVec(EYE)+offset),unit(fixedV(loadVec(FORWARD)+film)-offset));
}
@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let index = batch.pixelBase+id.x;
  if (index >= batch.pixelEnd) { return; }
  tracePixel(index);
}

fn tracePixel(index: u32) {
  var pixel = hash32(index);
  if ((flags() & 1u) != 0u) {
    let cell = spread(index%batch.width) | (spread(index/batch.width) << 1u);
    if (batch.bits > 6u) { tileSeed = hash32(cell >> (32u-batch.bits)); }
    pixel = cell << batch.bits;
  } else if (scene[NODE] > 48u && scene[49u] != 0u) {
    pixel = hash32(pixel+0x9e3779b9u*scene[49u]);
  }
  let guided = (flags() & 2u) != 0u;
  let dst = (index-batch.page)*select(1u,3u,guided);
  var total = vec4f(0);
  var guides: Features;
  // Adaptive sampling starts a fresh exposure for each shutter interval.
  let localStart = select(0u, batch.stride - 1u, (flags() & 65536u) != 0u);
  if (batch.first > localStart) {
    total = sums[dst];
    if ((flags() & 65536u) != 0u && (bitcast<u32>(total.w) & 0x80000000u) != 0u) { return; }
    if (guided) { guides = Features(sums[dst+1u].xyz,sums[dst+2u].xyz); }
  }
  for (var step = batch.first; step < batch.end; step += batch.stride) {
    if ((flags() & 16u) != 0u) {
      cutoutKey = hash32(select(pixel,hash32(index),(flags() & 1u) != 0u)+0x51ed270bu*step);
    }
    let ceiling = select(10.0,scalar(56u),(flags() & 8u) != 0u);
    let rgb = min(trace(camera(index,pixel,step),pixel,step,&guides),vec3f(ceiling));
    total += vec4f(rgb,sq(luma(rgb)));
  }
  sums[dst] = total;
  if (guided) {
    sums[dst+1u] = vec4f(guides.albedo,0);
    sums[dst+2u] = vec4f(guides.normal,0);
  }
}
