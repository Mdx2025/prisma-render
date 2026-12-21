# Changelog

## Unreleased

### 2026-12-20

- Added a standalone OBJ writer for triangle meshes and a procedural trefoil example with studio lighting and turntable output.
- Added checks for OBJ validity, mesh seams and frame sequences. Updated the quick start for anonymous cloning and separated library examples from research features.
- Documented a proposed multi-view modeling, material and animation benchmark.

### Earlier changes

- Document setup, scene authoring and test coverage in English. Add a standalone triangle and English viewer controls.
- Archive the isolated Néctar renderer, measured frames, timing data and reproduction harness.

- Add a reusable damped camera and an interactive Berry POP preview with switchable procedural HDR studio lighting. Share both fruit meshes with the CPU exporter.

- Extract the Prisma CPU renderer as a C++20 library with mesh traversal, softboxes, gel shading, orthographic sampling and PPM output.
- Add the Berry POP example and deterministic CPU tests.
