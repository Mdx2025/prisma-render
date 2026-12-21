// Uniform-sampling port of benchmarks/atelier/studio.hpp. Only the studio
// and camera turn. The BVH and all boundary normals stay in world space.
override alloy: bool = false;
override grid: bool = false;
fn word(u: f32, v: f32) -> bool {
  if (abs(u)>2.36 || abs(v)>.54) { return false; }
  let i = i32((u+2.4)/1.2);
  let x = u-(f32(i)-1.5)*1.2;
  if (i==0) { return abs(length(vec2f(x,.94*v))-.46)<.039; }
  if (abs(x+.33)<.039 && abs(v)<.5) { return true; }
  if (i==3) {
    return x>-.34 && x<.345 && (abs(abs(v)-.46)<.039 || (abs(v)<.039 && x<.23));
  }
  if (i==1 && v<.01 && v>-.5 && abs(x+.70*v)<.039) { return true; }
  let y = select(v,abs(v),i==2);
  if (x<.04) { return x>-.33 && (abs(y)<.039 || abs(y-.46)<.039); }
  return abs(length(vec2f(x-.04,y-.23))-.23)<.039;
}

fn topcoat(id: u32) -> f32 { return 0.0; }
fn coating(id: u32, p: vec3f, front: bool, d: vec3f, n: vec3f) -> Finish {
  let cool = params.marine==1u;
  let r = params.rough;
  if (id==0u) {
    if (!front) { return Finish(vec3f(.72,.614,.43),vec3f(.01),.62); }
    let x = p.x;
    let y = p.y-1.09;
    if (word(x/.218,(y-.012)/.218)) {
      return Finish(vec3f(.021,.009,.004),vec3f(.009),.52);
    }
    let outline = abs(max(abs(x)-.601,abs(y)-.421))<.004;
    let ring = length(vec2f(x,y-.274));
    let mark = abs(ring-.058)<.005 || (ring<.06 && abs(y-.274-.5*x)<.005);
    if (outline || mark || (abs(y+.24)<.0045 && abs(x)<.19)) {
      return Finish(vec3f(.15,.061,.014),vec3f(.65,.36,.12),.24);
    }
    return Finish(vec3f(.91,.813,.655)*(1+.056*noise(p*285)),vec3f(.013),.62);
  }
  if (id==6u) { return Finish(vec3f(.012,.014,.021),vec3f(.12,.13,.16),r*.65); }
  if (id==7u) { return Finish(vec3f(0),vec3f(.93,.46,.28),r); }
  if (id==8u) { return Finish(vec3f(0),vec3f(.78,.80,.84),r*1.6); }
  if (id==4u) {
    let tint = select(vec3f(.80,.50,.194),vec3f(.34,.42,.49),cool);
    return Finish(vec3f(0),tint*(.96+.04*noise(p*295)),r+.115);
  }
  return Finish(vec3f(0),select(vec3f(.92,.61,.24),vec3f(.74,.84,.93),cool),.085);
}

fn direct(p: vec3f, normal: vec3f) -> vec3f {
  var irradiance = vec3f(.18);
  let o = p*params.rotation;
  let n = normal*params.rotation;
  for (var i=0u; i<arrayLength(&lights); i++) {
    let l = lights[i];
    let delta = l.p-o;
    irradiance += l.rgb*(l.power*saturate(dot(n,unit(delta)))/dot(delta,delta));
  }
  return irradiance;
}

fn environment(origin: vec3f, direction: vec3f, blur: f32) -> vec3f {
  let o = origin*params.rotation;
  let d = direction*params.rotation;
  let cool = params.marine==1u;
  if (grid && d.z<-.1) {
    let p = o+d*((-3.5-o.z)/d.z);
    if (min(fract(p.x*2),fract(p.y*2))<.082) { return vec3f(.008); }
    return mix(vec3f(.057,.30,.43),vec3f(1,.56,.15),ease(-.08,.08,p.x));
  }
  let rear = ease(.45-blur,.69+blur,-d.z);
  let q = o+d*((-4-o.z)/min(-.12,d.z));
  let glow = bell((q.x+1.4)/3.25)*bell((q.y-1.15)/3.7)*(1-.62*ease(-.55,1.25,q.x-.61*q.y));
  var wall = vec3f(.047,.014,.009)+vec3f(1.48,.91,.44)*glow;
  if (alloy) { wall=vec3f(.008,.015,.034)+vec3f(.077,.166,.225)*glow; }
  if (cool) { wall=vec3f(.006,.018,.039)+vec3f(.47,.88,1.15)*glow; }
  let flags = vec3f(.015,.014,.016)+vec3f(.38,.32,.25)*ease(.25,1,d.y);
  var color = mix(flags,wall,rear);
  if (d.y<-.0001 && o.y>=0) {
    let p = o-d*(o.y/d.y);
    let r2 = dot(p.xz,p.xz);
    var base = select(vec3f(.49,.261,.142),vec3f(.029,.048,.067),alloy);
    if (cool) { base=vec3f(.072,.162,.225); }
    let shadow = bell(p.x/1.48)*bell(p.z/.96);
    let pos = params.rotation*p;
    let contact = (1-ease(-.1,.3,max(abs(pos.x)-.89,abs(pos.z)-.39)))*select(.84,.1,alloy);
    if (!alloy) {
      let pool = bell((p.x-.13)/1.1)*bell((p.z-.64)/.39);
      base += select(vec3f(1,.32,.015),vec3f(.02,.39,.71),cool)*pool;
    }
    base *= (1-.63*shadow)*(1-contact);
    base *= 1-.49*ease(-.5,1.25,p.x+.54*p.z);
    if (!alloy && r2<60) { base *= 1+.018*noise(p*98)+.012*noise(p*31); }
    color = mix(color,base,ease(60,5,r2));
  }
  if (dot(o,o)<40) {
    for (var i=0u; i<arrayLength(&lights); i++) {
      color += lights[i].rgb*silk(lights[i],o,d,blur);
    }
    if (!grid && !alloy) {
      color += select(vec3f(.87,.46,.195),vec3f(.23,.59,1.05),cool)
             * rear*bell((q.x+.45)/1.4)*bell((q.y-.15)/.84);
    }
  }
  return color;
}

fn opaque(id: u32, p: vec3f) -> bool {
  let label = id==0u && p.z>.5599 && abs(p.x)<.64 && abs(p.y-1.09)<.46;
  return label || (id>=3u && id!=9u);
}

fn media(id: u32, p: vec3f) -> Interface {
  let glass = vec4f(.014,.021,.026,1.518);
  let elixir = vec4f(select(vec3f(.38,1.64,3.88),vec3f(3.7,.76,.39),params.marine==1u)*params.density,1.36);
  if (id==1u) { return Interface(glass,select(air,elixir,p.y<1.835)); }
  if (id==2u) { return Interface(air,elixir); }
  return Interface(air,glass);
}

fn shade(xy: vec2f, pixel: u32, step: u32) -> vec3f {
  let uv = (xy+vec2f(sampleAt(pixel,step,0),sampleAt(pixel,step,1)))/f32(params.width);
  let eye = params.rotation*vec3f(0,3.04,10);
  let forward = vec3f(0,1.45,0)-eye;
  let right = unit(cross(forward,vec3f(0,1,0)));
  let up = unit(cross(right,forward));
  let film = (right*(2*uv.x-1)+up*(1-2*uv.y))*(length(forward)*tan(21.6*pi/360));
  let phi = 2*pi*sampleAt(pixel,step,3);
  let offset = (right*cos(phi)+up*sin(phi))*(params.aperture*sqrt(sampleAt(pixel,step,2)));
  let o = eye+offset;
  let d = unit(forward+film-offset);
  let h = trace(o,d,1e15,false);
  if (h.id!=miss) { return transport(Path(o,d,vec3f(1),air,12u,true),h); }
  var c = environment(o,d,0);
  if (!grid && d.y<-.001) {
    let p = o+d*(-o.y/d.y);
    if (dot(p,p)<12) {
      let r = vec3f(d.x,-d.y,d.z);
      let reflected = trace(p,r,1e15,false);
      if (reflected.id!=miss) {
        let color = transport(Path(p,r,vec3f(1),air,10u,false),reflected);
        c=mix(c,color,.22*ease(11,.8,dot(p,p)));
      }
    }
  }
  return c;
}
