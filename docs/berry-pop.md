# Render Berry POP

Add Node.js 24, pnpm 11 and Python 3.9+ for the example. Node and Three.js
0.180.0 export geometry; C++ computes the image; Python packages the RGB bytes
as PNG without changing them. Run all commands from the repository root.

```sh
pnpm --dir examples/berry-pop install --frozen-lockfile --ignore-scripts
make check-demo
```

The demo renders a raspberry (`out/F000.png`, 401,256 triangles) and a strawberry
(`out/F001.png`, 324,644 triangles) at 640 × 640 and 12 samples per pixel.
Only the test reads the reference PNGs. Expect an **exact RGB match** on a
matching toolchain. Use `make demo` to render without comparing. Once the
executable and meshes exist, choose individual frames and quality settings:

```sh
# Fast strawberry close-up → out/F001-macro.png
python3 examples/berry-pop/render.py --width 320 --spp 4 --macro 1

# Full frames → out/full/F000.png and out/full/F001.png
python3 examples/berry-pop/render.py --out out/full --width 1536 --spp 40 --threads 8 0 1
```

| Argument | Default | Accepted values |
| --- | --- | --- |
| Frame IDs | Required | 0 (raspberry), 1 (strawberry), or both |
| `--width` | 1280 | 64–8192 pixels, multiple of 16 |
| `--spp` | 8 | 1–4096 camera samples per pixel |
| `--threads` | auto | 1–128 workers; pass 4 to repeat the original workload |
| `--out` | `out` | Output directory; matching filenames are replaced |
| `--macro` | Off | Tighter framing; adds `-macro` to the filename |

[View the geometry in 3D](viewer.md) · [Check the output](testing.md#berry-pop) · [Back to Prisma](../README.md)
