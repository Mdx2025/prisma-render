// Knot only: opaque glaze, orthographic rays and rectangular studio lights.
// All rays traverse the same object-space mesh, even across different poses.
const rough = 0.19;
fn objectSpace(v: vec3f) -> vec3f { return v * params.rotation; }

fn shade(xy: vec2f, pixel: u32, step: u32) -> vec3f {
  let width = f32(params.width);
  let uv = xy + vec2f(sampleAt(pixel,step,0),sampleAt(pixel,step,1));
  let origin = vec3f((uv-width*.5)*vec2f(1,-1)*(params.span/width),5);
  let ray = vec3f(0,0,-1);
  let h = trace(origin,ray,1e15,false);
  if (h.id == miss) { return params.background.rgb; }
  let tri = triangles[h.id];
  let bary = vec3f(1-h.u-h.v,h.u,h.v);
  let y = dot(bary,vec3f(tri.a.w,tri.b.w,tri.c.w));
  let base = mix(vec3f(.012,.036,.19),vec3f(.02,.52,.62),ease(-2.4,2.5,y));
  let normal = normalize(params.rotation*(tri.na.xyz*bary.x+tri.nb.xyz*h.u+tri.nc.xyz*h.v));
  let n = select(normal,-normal,normal.z < 0);
  let point = params.rotation*(tri.a.xyz*bary.x+tri.b.xyz*h.u+tri.c.xyz*h.v);
  let o = point+n*.00030;
  let refl = reflect(ray,n);
  let fresnel = .041+.68*pow(1-saturate(n.z),5.0);

  let r = sqrt(sampleAt(pixel,step,4));
  let phi = 2*pi*sampleAt(pixel,step,5);
  let axis = normalize(select(vec3f(0,-n.z,n.y),vec3f(-n.y,n.x,0),abs(n.z)<.95));
  let hemi = n*sqrt(max(0.0,1-r*r))+r*(axis*cos(phi)+cross(n,axis)*sin(phi));
  let ao = trace(o,hemi,1.2,false);
  let occ = select(1/(1+ao.t*6),0.0,ao.id==miss);
  let bounce = params.ambient*(1-.80*occ)+vec3f(.17,.059,.023)*(.078*occ);
  var cover = 1.0;
  if (dot(refl,n)>.003) {
    let cone = hemi-n*dot(n,hemi);
    if (trace(o,normalize(refl+cone*(.05+rough*rough*2)),11,true).id!=miss) {
      cover = .16+.52*rough;
    }
  }
  var direct = vec3f(0);
  var spec = vec3f(0);
  for (var i=0u; i<arrayLength(&lights); i++) {
    let box = lights[i];
    let dim = 6u+2u*i;
    let delta = box.p+box.axis*((sampleAt(pixel,step,dim)-.5)*box.width)
                     +box.up*((sampleAt(pixel,step,dim+1u)-.5)*box.height)-o;
    let dist = length(delta);
    let l = delta/dist;
    let cosine = saturate(dot(n,l));
    if (cosine>0) {
      let flux = box.power*saturate(-dot(l,box.normal))/(dist*dist);
      let mask = select(.035,1.0,trace(o,l,dist,true).id==miss);
      direct += box.rgb*(cosine*flux*mask);
    }
    let amount = silk(box,o,refl,rough);
    if (amount>1e-6) {
      spec += box.rgb*(amount*fresnel*cover*ease(0,.10,dot(n,refl)));
    }
  }
  return (bounce+direct)*base+spec;
}
