// CPU counterpart: studio/light.hpp. The instance index rides in na.w.
// axis columns take local millimetres to world millimetres.
struct Instance {
  color: vec3f, metal: f32, rough: f32, ior: f32, grain: f32, coat: f32,
  position: vec4f, axes: mat3x3f,
}
struct StudioTable { base: vec4f, flow: vec4f, instances: array<Instance> }
@group(0) @binding(6) var<storage, read> table: StudioTable;

fn opaque(id: u32, p: vec3f) -> bool { return table.instances[id].ior==1; }

fn media(id: u32, p: vec3f) -> Interface {
  let m = table.instances[id];
  return Interface(air,vec4f((1-m.color)*2,m.ior));
}

fn topcoat(id: u32) -> f32 { return table.instances[id].coat; }

fn coating(id: u32, p: vec3f, front: bool, d: vec3f, n: vec3f) -> Finish {
  let m = table.instances[id];
  var color = m.color;
  if (m.grain>0) {
    let v = (transpose(m.axes)*(p*100-m.position.xyz))*vec3f(.41,.025,.41);
    let g = .45*noise(v)+.28*noise(v*2.2)+.18*sin(length(v.xz)*17+noise(v)*6);
    color *= 1+m.grain*g;
  }
  var width = m.rough;
  let anisotropy = m.position.w;
  if (anisotropy>0) {
    let axis = select(m.axes[0],m.axes[1],abs(dot(n,m.axes[1]))<.999);
    let tangent = unit(axis-n*dot(n,axis));
    let along = dot(tangent,d);
    let across = dot(cross(n,tangent),d);
    width = saturate(width*(1+.85*anisotropy*(across*across-along*along)));
  }
  return Finish(color*(1-m.metal),mix(vec3f(.04),color,m.metal),width);
}

fn direct(p: vec3f, n: vec3f) -> vec3f {
  var e = vec3f(.31);
  for (var i=0u; i<arrayLength(&lights); i++) {
    let b = lights[i];
    let d = b.p-p;
    let factor = saturate(dot(n,unit(d)));
    if (factor>0) {
      let shadow = trace(p+n*.00028,unit(d),length(d),false);
      let blocked = shadow.id!=miss && table.instances[u32(triangles[shadow.id].na.w+.5)].ior==1;
      e += b.rgb*(b.power*factor*select(1.0,.18,blocked)/max(.5,dot(d,d)));
    }
  }
  return e;
}

fn environment(o: vec3f, d: vec3f, blur: f32) -> vec3f {
  let bg = params.background.xyz;
  var color = vec3f(.009,.012,.021)+vec3f(.16,.18,.22)*ease(-.22,.75,d.y);
  color += bg*(.25+1.6*ease(.35,-.45,d.z))*ease(-.34,-.08,d.y);
  color += vec3f(.65,.68,.73)*bell((atan2(d.x,d.z)+.18)/(.19+blur))*ease(-.44,.3,d.y);
  if (d.y<-.0001 && o.y>=0) {
    let p = o-d*(o.y/d.y);
    let ground = bg*(.55+.52*bell(p.x/2.5));
    color = mix(color,ground,ease(45,3,dot(p,p)));
  }
  for (var i=0u; i<arrayLength(&lights); i++) {
    color += lights[i].rgb*silk(lights[i],o,d,blur);
  }
  return color;
}

// Counterpart of workbench::Vapor in studio/light.hpp.
fn plume(eye: vec3f, d: vec3f, hit: f32, background: vec3f) -> vec3f {
  let density = table.flow.x;
  if (density == 0) { return background; }
  let seconds = table.flow.y;
  let height = table.base.w;
  let delta = (eye-table.base.xyz)/height-vec3f(0,.5,0);
  let mid = -dot(delta,d);
  let closest = delta+d*mid;
  let reach = .43-dot(closest,closest);
  if (reach<=0) { return background; }
  let lo = max(0.0,mid-sqrt(reach));
  let hi = min(hit/height,mid+sqrt(reach));
  if (hi<=lo) { return background; }
  let stride = (hi-lo)/24.0;
  var depth = 0.0;
  for (var i=0; i<24; i++) {
    var p = delta+d*(lo+(f32(i)+.5)*stride)+vec3f(0,.5,0);
    let y = p.y;
    if (y<=0 || y>=1) { continue; }
    let drift = y-.46*seconds;
    p.x -= .13*y*sin(7*drift+seconds);
    p.z += .08*y*cos(9*drift);
    let radius = .16+.08*y;
    let d2 = dot(p.xz,p.xz)/(radius*radius);
    if (d2>4) { continue; }
    let q = vec3f(p.x,drift,p.z)*vec3f(10,3.5,10);
    let n = noise(q)+.4*noise(q*2.4);
    let envelope = ease(0,.13,y)*ease(1,.18,y)*ease(4,2,d2);
    let weight = saturate(.48+n);
    depth += envelope*exp(-d2)*weight*weight;
  }
  return mix(background,vec3f(.84,.9,.98),1-exp(-depth*stride*density));
}

fn shade(xy: vec2f, pixel: u32, step: u32) -> vec3f {
  let uv = (xy+vec2f(sampleAt(pixel,step,0),sampleAt(pixel,step,1)))/vec2f(f32(params.width),f32(params.height));
  let aspect = f32(params.width)/f32(params.height);
  let eye = params.ambient;
  let forward = params.rotation[0];
  let right = unit(cross(forward,vec3f(0,1,0)));
  let up = unit(cross(right,forward));
  let d = unit(forward+(right*((2*uv.x-1)*aspect)+up*(1-2*uv.y))*params.span);
  let h = trace(eye,d,1e15,false);
  if (h.id!=miss) {
    return plume(eye,d,h.t,transport(Path(eye,d,vec3f(1),air,10u,true),h));
  }
  let bg = params.background.xyz;
  let back = unit(vec3f(eye.x,0,eye.z));
  let q = eye+d*(-dot(eye,back)/min(-.001,dot(d,back)));
  let u = dot(q,cross(vec3f(0,1,0),back));
  let glow = bell((u+.96-.32*q.y)/1.95)*bell((q.y-1.65)/1.75);
  let wall = bg*(.12+2.1*glow);
  if (d.y>=-.0001 || eye.y<=0) { return plume(eye,d,h.t,wall); }
  let p = eye+d*(-eye.y/d.y);
  let delta = p.xz*vec2f(.44,.34);
  let radius = dot(delta,delta);
  let halo = exp(-radius*.53);
  var floorColor = mix(wall,bg*(.5+.85*halo+.45*ease(3,-3,u)),ease(-4,0,dot(p,back)));
  if (radius<8) {
    var shadow = 0.0;
    for (var i=0u; i<2u; i++) {
      let b = lights[i];
      let toward = b.p + b.axis*((sampleAt(pixel,step,4+2*i)-.5)*b.width)
                       + b.up*((sampleAt(pixel,step,5+2*i)-.5)*b.height)-p;
      if (trace(p+vec3f(0,.00007,0),unit(toward),length(toward),true).id!=miss) {
        shadow += select(.48,.24,i==1);
      }
    }
    floorColor *= 1-shadow*ease(8,3,radius);
    let lo = params.rotation[1];
    let hi = params.rotation[2];
    if (lo.y<.02) {
      let offset = (p-(lo+hi)*.5)/max(hi-lo,vec3f(.01));
      floorColor *= 1-.85*bell(offset.x*2.65)*bell(offset.z*2.2);
    }
  }
  return plume(eye,d,h.t,floorColor);
}
