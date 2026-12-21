# Write your first scene

[Setup](setup.md) · [Triangle source](../examples/triangle/main.cpp) · [Berry POP source](../examples/berry-pop/main.cpp)

Start with one solid triangle. This example uses only standard C++ and the
top-level Prisma headers. From the repository root:

```sh
mkdir -p build
c++ -std=c++20 -O3 -pthread -ffp-contract=off -Iinclude examples/triangle/main.cpp -o build/triangle
./build/triangle
```

Open `build/triangle.ppm` in a PPM-capable viewer. Expect a coral triangle
on a dark blue background, 256 × 256 pixels.

![Expected output: coral triangle centered on a dark blue square](triangle.png)

To embed Prisma in another
project, add this repository's `include/` directory to your include path,
keep the C++20, thread and floating-point flags above, and include
`<prisma/render.hpp>`. No library link step is required beyond the thread runtime.

## From vertices to pixels

1. **Geometry.** Call `mesh.put` once per vertex and pass the returned indices
   to `mesh.face(a, b, c, Solid)`. The example's winding faces +Z. The camera
   starts at Z = 5, looks down −Z and centers the frame on the origin.
2. **Acceleration.** Call `mesh.build()` after adding faces. The BVH lets
   each ray skip groups of triangles. An empty mesh is an error. Keep the mesh
   alive and do not change it while the studio uses it.
3. **Surface.** The callback `Finish coral(const Vertex &, Kind)` supplies
   the base color and bump vector. Its inputs let you vary the finish across
   the surface or by face type. Keep it safe for concurrent calls. The
   triangle uses only ambient illumination; Berry POP adds area lights.
4. **Render.** The last line in the example is:

```cpp
render(mesh, studio, {.04f, .05f, .08f}, 2.f, 256, 4, 2, "build/triangle.ppm");
```

After the mesh and studio come the linear background RGB, square camera span
in scene units, width in pixels, samples per pixel, worker count and output
path. Create the output directory first. The renderer maps the linear values
to display RGB and writes a binary P6 PPM. A PNG filename alone does not
change the format.

## Try one change at a time

- Change the span from `2.f` to `3.f` and rebuild. More space appears around
  the triangle without changing its geometry.
- Change the first three numbers returned by `coral` to `.08f, .32f, .85f`
  to change the surface, not the background.
- Increase samples from 4 to 16 to smooth the slanted edges. Doubling width
  instead quadruples the pixel count before any change to sampling.

For a multi-material example, follow [the exporter](../examples/berry-pop/export.js)
through [mesh loading](../examples/berry-pop/geometry.hpp) and
[scene setup](../examples/berry-pop/main.cpp). The temporary mesh files are
local implementation details, not a general interchange format.

## From one triangle to a moving model

Follow [Knot](knot.md) to sweep a closed mesh along a curve, export it to OBJ
and render a full turn under fixed lights. The same `Mesh`, `Studio` and
`render` calls apply.

## Source map

| Task | Source |
| --- | --- |
| Follow a complete scene from mesh to image | [Berry POP](../examples/berry-pop/main.cpp) |
| Understand vectors, optics and deterministic sampling | [math.hpp](../include/prisma/math.hpp) |
| Build a bounding volume hierarchy (BVH) and trace rays | [mesh.hpp](../include/prisma/mesh.hpp) |
| Export a triangle mesh | [obj.hpp](../include/prisma/obj.hpp) |
| Change area lights, occlusion, reflections and gel transmission | [studio.hpp](../include/prisma/studio.hpp) |
| Follow the orthographic camera, thread pool and PPM output | [render.hpp](../include/prisma/render.hpp) |
