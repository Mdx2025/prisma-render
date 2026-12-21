# A perspective render in C++20

[Prisma](../README.md) · [Runnable example](../benchmarks/atelier/main.cpp) · [Atelier measurements](../benchmarks/atelier/README.md)

Use this path when the scene needs a lens or a transparent solid. The original
orthographic `render` and `Studio` path still drives Knot and Berry POP. A
`Finish::gel` is an artistic fruit shader, **not** a substitute for clear glass.

## Start with a closed mesh

Supply an outward-wound, closed triangle mesh, with consistently oriented
vertex normals. Build once after geometry changes. Move the camera instead
of transforming every vertex and rebuilding the BVH for every frame.

```cpp
#include <prisma/optics.hpp>
#include <prisma/render.hpp>

void photograph(prisma::Mesh& mesh) {
  using namespace prisma;
  mesh.build();
  const int width = 320;
  Lens camera({0, 1, 7}, {0, 1, 0}, 32, .03f);
  auto material = [](const Vertex&, Kind, bool) {
    return Surface::boundary({1.52f, {.08f, .42f, .68f}});
  };
  auto sky = [](Ray r, float) {
    return mix(V(.08f, .05f, .03f), V(1.2f, 1.4f, 1.6f), .5f + .5f*r.d.y);
  };
  auto diffuse = [](const Vertex&, V) { return V(.2f); };
  Frame frame = integrate(width, 32, 4, [&](int x, int y, const Samples& s) {
    Ray ray = camera.ray((x+s.at(0))/width, (y+s.at(1))/width, s);
    return transport(mesh, ray, material, sky, diffuse);
  }, .12f);
  save(frame.linear, width, width, "glass.ppm");
}
```

The four lens arguments are the eye, target, full field of view in degrees
and aperture **radius** in scene units. The focus plane passes through the
target. Set the radius to zero for a pinhole. A fifth argument overrides
world up; it must not be parallel to the viewing axis. Use normalized film
coordinates (top left is 0,0). Samples 0–1 jitter the film, 2–3 the aperture.

## Choose a surface at each hit

The callback sees the interpolated vertex, face kind and whether the ray
hit the front face. Store part IDs in a constant vertex attribute per face
as in [the example](../benchmarks/atelier/models.hpp); do not index materials
by original face order after building the BVH.

- **Clear:** `Surface::boundary(inside, outside)`. Each medium contains a
  positive refractive index and non-negative RGB absorption **per scene unit**.
  The normal points from inside to outside. An omitted outside means air.
  Doubling the path length squares each channel's transmittance. If geometry
  is scaled by 10, divide absorption by 10 for the same appearance.
- **Nested:** for a filled bottle the outer wall is glass/air; the inner
  wall is liquid/glass below the fill line and air/glass above. Use one
  interface between adjacent media, not two overlapping surfaces. The
  horizontal liquid/air surface faces up. The geometric normal chooses the
  side; smooth normals control visible reflection and refraction.
- **Opaque:** `Surface{{}, {.93f,.46f,.28f}, .19f}` models a copper-like
  conductor with no diffuse component, RGB reflectance at normal incidence
  and a reflection width. A matte surface can use
  `Surface{{.61f,.53f,.45f}, .04f, .5f}`. The room callback receives the
  outgoing ray and width; implement the blur there. The diffuse callback
  supplies irradiance divided by pi. Both return **linear** light.

## Know the limits

Transport assumes normalized rays. Keep features large compared with
`prisma::eps` (0.00007 scene units). The default is 12 steps per path and
one level of secondary reflection. Total internal reflection stays on the
same path. Very weak branches (reflectance ≤ 0.0005), remaining energy at
the depth limit and branches beyond the split budget are dropped. More
camera samples do **not** fix these approximations. This is not a spectral
path tracer, a generic overlapping-volume solver or a caustics simulator.

`integrate(width, spp, workers, shader, tolerance, seed)` calls a thread-safe
shader with a deterministic per-pixel sample sequence. Zero tolerance or
at most eight samples uses the full budget. With a positive tolerance, a
pilot estimates contrast and the renderer revisits edges. Use zero for a
reference, especially for isolated glints. Each sample is capped at 10 per
linear channel before averaging. `save` applies the existing highlight curve
and sRGB encoding to a binary PPM. Shader exceptions are rethrown to the caller.
