#pragma once
#include "sol.hpp"

namespace sol {
inline Ray camera(float u, float v, float yaw) {
  return {aim + turn({span*u, -span*v, 450},yaw), turn({0,0,-1},yaw)};
}
inline V iris(V normal, Pose pose) {
  V n = turn(normal,-pose.gaze);
  float r = length({n.x,n.y-.016f,0}) * orbit(1).radius, a = atan2f(n.y,n.x);
  float strand = noise({cosf(a)*20,sinf(a)*20,r*.56f}) + .3f*sinf(157*a+r);
  V color = mix(V(.04f,.125f,.118f), V(.21f,.086f,.033f), ease(5,2.3f,r));
  color *= 1 + .51f*strand;
  color = mix(color,V(.011f,.017f,.018f),ease(4.65f,5.66f,r));
  color = mix(V(.003f,.002f,.003f),color,ease(2.34f,2.58f,r));
  return mix(color,V(.45f,.41f,.36f),ease(5.88f,6.23f,r));
}

inline V albedo(Vertex v, Pose pose, int part) {
  V p = v.p;
  float a = abs(p.x), y = -p.y;
  V base{.51f,.234f,.143f};
  if (part == Ear)
    return base*V(.98f,.82f,.77f);
  if (part == Neck)
    return base*.76f;
  if (part == Lid) {
    float line = v.local.y;
    float rim = v.local.z > .5f ? .39f : .85f;
    return base * mix(rim,1.f,ease(0,.082f,line)) *
           (1 - .17f*bell((line-.32f)/.038f)*v.local.z*(1-pose.blink));
  }
  if (part == Collar)
    return V(.019f,.07f,.085f) * (.95f + .1f*noise(p*1.8f));
  auto g = [&](float x, float h, float dx, float dy) {
    return bell((a-x)/dx) * bell((y-h)/dy);
  };
  if (p.z > 38) {
    float line = pose.seam(p.x), d = y-line;
    float half = 22 + 3 * pose.smile;
    float edge = d < 0 ? 5.1f+1.75f*bell((a-6)/3) : 8.1f;
    float lips = ease(1.18f,.76f,sq(d/edge)+sq(a/half));
    base = mix(base,V(.45f,.101f,.085f),.68f*lips);
    base *= 1-.67f*bell(d/.84f)*ease(half+2,half-2,a);
    base *= 1-.72f*g(9,148.1f-.29f*(a-8),3.6f,1.2f);
    base = mix(base,V(.54f,.151f,.095f),.3f*g(39,135,21,16));
    base *= (1-.16f*g(31,110,21,12)) * (1-.1f*g(24,pose.brow(a),17,4.4f));
    float freckles = ease(.65f,.78f,noise(p*1.11f)) * g(27,128,26,12);
    base *= 1-.32f*freckles;
  }
  float border = hairline(atan2f(p.x, p.z+7));
  return mix(V(.024f,.009f,.007f),base,ease(border-4,border+3,y-1.74f*noise(p*.55f)));
}

struct Shot {
  const Mesh &mesh;
  Pose pose;
  int width;
  float yaw;
  bool reverse;
  V operator()(int x, int y, Samples s) const {
    float u = (x+s.at(0))/width-.5f, v = (y+s.at(1))/width-.5f;
    Ray r = camera(u,v,yaw);
    auto hit = mesh.trace(r);
    if (!mesh.contains(hit))
      return V(.006f,.016f,.029f)+V(.084f,.151f,.165f)*bell((u+.08f)*2)*bell((v+.07f)*1.8f);
    auto vertex = mesh.sample(hit);
    V p = vertex.p, n = vertex.n;
    int part = int(vertex.attr.x+.5f);
    bool eye = part == Eye, fiber = part >= Hair;
    if (dot(n,r.d)>0)
      n = -n;
    V pigment;
    if (fiber)
      pigment = V(.039f,.013f,.007f)*vertex.attr.y;
    else if (eye)
      pigment = iris(n,pose);
    else {
      Finish layer = skin(albedo(vertex,pose,part),p*.93f,.017f);
      pigment = layer.base;
      if (part == Lid) {
        // Ease the shading normal into the bony socket at the outer crease.
        V rim = unit({p.x/70.f, (.008f*(111+p.y)), .95f});
        n = unit(mix(n,rim,.78f*ease(.01f,.45f,vertex.local.y)));
      }
      n = unit(n + layer.bump);
    }
    float rim = sq(1 - sat(dot(n,-r.d)));
    V color = pigment * (V(.17f,.177f,.20f) + .048f*n.y);
    float side = reverse ? 1.f : -1.f;
    float pan = side * mix(.96f,.39f,pose.phase);
    for (int i = 0; i < 2; ++i) {
      V center = i ? V(-pan*1.15f,.3f,-.45f+.43f*pose.phase)
                   : V(pan,.45f+.22f*sinf(pi*pose.phase),1);
      float radius = i ? .37f : .5f;
      V light = unit(center + V(s.at(2+2*i)-.5f,s.at(3+2*i)-.5f,0)*radius);
      float ndl = dot(light,n);
      if (ndl <= 0 || mesh.trace<true>({p+n*.038f,light},solid).id >= 0)
        continue;
      V h = unit(light-r.d);
      V tint = i ? V(.58f,.81f,1.1f) : V(1.16f,1.f,.90f);
      float diffuse = eye || fiber ? ndl : (ndl+.18f)/1.18f;
      float glint = powf(sat(dot(n,h)), part == Collar ? 12.f : 75.f);
      V spec = V(part == Collar ? .008f : .047f)*glint + .068f*rim;
      if (eye) {
        V reflection = reflect(r.d,n);
        V dist = (reflection*length(center) - center)/radius;
        spec = V(2.7f)*ease(.325f,.125f,max(abs(dist.x),abs(dist.y)))*ease(1,.24f,abs(dist.z));
      }
      if (fiber) {
        float sheen = bell(dot(unit(vertex.local),h)/.185f);
        spec = V(.15f,.097f,.063f)*(sheen*.6f + .6f*rim);
      }
      color += tint*(pigment*diffuse + spec);
    }
    return color;
  }
};
} // namespace sol
