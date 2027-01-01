# Build for the CPU that will render: the eight-wide BVH uses AVX2 when it can and
# SSE2 or NEON pairs otherwise. Use `make ARCH=` for a portable binary.
ARCH ?= $(shell $(CXX) -march=native -x c++ -E /dev/null >/dev/null 2>&1 && echo -march=native)
CXXFLAGS ?= -std=c++20 -O3 -ffp-contract=off -fno-math-errno $(ARCH) -Wall -Wextra -Wpedantic
HEADERS := $(wildcard include/prisma/*.hpp)
EX := examples/berry-pop

.PHONY: all meshes check demo
all: build/berry-pop

build:
	mkdir -p build
build/berry-pop: $(EX)/main.cpp $(EX)/geometry.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@
meshes: | build
	node $(EX)/export.js
build/test: tests/core.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@
build/test-obj: tests/obj.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@
check: build/test build/test-obj build/test-optics
	./build/test-optics
	./build/test-obj
	./build/test
demo: all meshes
	python3 $(EX)/render.py --width 640 --spp 12 0 1

.PHONY: check-demo
check-demo: demo
	python3 tests/check_demo.py

.PHONY: preview
preview:
	node $(EX)/build-preview.mjs

build/knot: examples/knot/main.cpp examples/knot/scene.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-knot
check-knot: build/knot
	python3 tests/check_knot.py

build/atelier: benchmarks/atelier/main.cpp benchmarks/atelier/models.hpp benchmarks/atelier/studio.hpp benchmarks/atelier/number.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/test-optics: tests/optics.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-atelier
check-atelier: build/atelier
	python3 tests/check_atelier.py

build/gpu-scene: examples/compute/export.cpp examples/compute/stream.hpp examples/knot/scene.hpp benchmarks/atelier/models.hpp benchmarks/atelier/studio.hpp benchmarks/atelier/number.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/test-geometry: tests/geometry.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/studio: studio/main.cpp examples/compute/stream.hpp $(wildcard studio/*.hpp studio/vendor/*.h) $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@ -ldl

.PHONY: check-studio
check-studio: build/test-geometry build/studio
	./build/test-geometry
	python3 tests/check_studio.py
	python3 tests/check_live.py

.PHONY: check-scenes
check-scenes: build/studio
	python3 tests/check_scenes.py

.PHONY: check-csg
check-csg: build/studio
	python3 tests/check_csg.py

build/test-photo: tests/photoreal.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-photo
check-photo: build/test-photo build/studio
	./build/test-photo
	python3 tests/check_photo.py

.PHONY: check-portable
check-portable: build/studio
	python3 tests/check_portable.py

.PHONY: check-portrait benchmark-portrait
build/portrait: examples/portrait/main.cpp examples/portrait/mira.hpp $(wildcard studio/*.hpp studio/vendor/*.h) $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -Istudio -pthread $< -o $@

build/bust: benchmarks/advance/bust.cpp examples/portrait/mira.hpp $(wildcard studio/*.hpp studio/vendor/*.h) $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -Istudio -pthread $< -o $@

build/test-portrait: tests/portrait.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

check-portrait: build/test-portrait build/portrait
	./build/test-portrait
	python3 examples/portrait/render.py --check

benchmark-portrait: build/portrait
	python3 examples/portrait/render.py --benchmark

build/test-contracts: tests/contracts.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-contracts
check-contracts: build/test-contracts
	./build/test-contracts
	python3 tests/check_contracts.py

# === scene-accel ===
build/test-accel: tests/accel.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/bench-instancing: benchmarks/accel/instancing_bench.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-accel
check-accel: build/test-accel build/bench-instancing
	./build/test-accel
# === /scene-accel ===

# === assets-gltf ===
build/test-wire-scene: tests/wire_scene.cpp include/prisma/wire_scene.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-assets
check-assets: build/test-wire-scene
	python3 tests/check_assets_gltf.py
	python3 tests/check_gltf_occlusion.py
	python3 tests/check_gltf_uvs.py
	python3 tests/check_gltf_lights.py
# === /assets-gltf ===

# === physical-transport ===
build/test-openpbr: tests/openpbr.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-openpbr
check-openpbr: build/test-openpbr
	python3 tests/check_openpbr.py
# === /physical-transport ===

# === webgpu-runtime ===
.PHONY: check-webgpu-runtime
check-webgpu-runtime:
	python3 tests/check_webgpu_runtime.py
# === /webgpu-runtime ===

# === film-reconstruction ===
build/test-film: tests/film_reconstruct.cpp include/prisma/exr.hpp include/prisma/reconstruct.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/bench-temporal: benchmarks/film/temporal_bench.cpp include/prisma/reconstruct.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-film
check-film: build/test-film build/bench-temporal
	./build/test-film
	python3 tests/check_film.py
# === /film-reconstruction ===

# === geometry-animation ===
build/test-geoanim: tests/geoanim.cpp include/prisma/curves.hpp include/prisma/deform.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/bench-geoanim: benchmarks/geoanim/geoanim_bench.cpp include/prisma/curves.hpp include/prisma/deform.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-geoanim
check-geoanim: build/test-geoanim build/bench-geoanim
	python3 tests/check_geoanim.py
# === /geometry-animation ===

# === studio-interactive ===
.PHONY: check-editor
check-editor: build/studio
	python3 tests/check_editor.py
# === /studio-interactive ===

# === photoreal-animation ===
.PHONY: check-animation
check-animation: build/studio
	python3 tests/check_animation.py
# === /photoreal-animation ===

# === engine-v3 ===
build/test-engine: tests/engine.cpp studio/look.hpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@
build/test-engine-portable: tests/engine.cpp studio/look.hpp $(HEADERS) | build
	$(CXX) $(filter-out -march=native,$(CXXFLAGS)) -Iinclude -pthread $< -o $@

.PHONY: check-engine
check-engine: build/test-engine build/test-engine-portable build/studio
	./build/test-engine
	./build/test-engine-portable
	python3 tests/check_engine.py
# === /engine-v3 ===

# === studio-device ===
.PHONY: check-device
check-device:
	python3 tests/check_device.py
	python3 tests/check_stills.py
# === /studio-device ===

# Filter8 is opt-in. Like tuned, rebuild the worker even if one exists.
.PHONY: filter8 check-filter8
filter8: | build
	$(CXX) $(CXXFLAGS) -DPRISMA_FILTER8 -Iinclude -pthread studio/main.cpp -o build/studio -ldl

check-filter8: | build
	$(CXX) $(CXXFLAGS) -DPRISMA_FILTER8 -Iinclude -pthread tests/filter8.cpp -o build/test-filter8 -ldl
	./build/test-filter8

# === tuned ===
# Profile-guided worker (GCC): same pixels, faster. Rendering a few small
# Photoreal frames teaches the compiler which branches a real frame takes.
# For a combined Fast + Photoreal profile: make tuned PGO_FAST=1.
.PHONY: tuned
ifeq ($(FILTER8),1)
tuned: override CXXFLAGS += -DPRISMA_FILTER8
endif
tuned: | build
	rm -f build/tuned.gcda
	$(CXX) $(CXXFLAGS) -fprofile-generate -fprofile-update=atomic -Iinclude -pthread -c studio/main.cpp -o build/tuned.o
	$(CXX) -fprofile-generate -pthread build/tuned.o -o build/studio-train -ldl
ifeq ($(PGO_FAST),1)
	python3 benchmarks/v3/train.py build/studio-train --fast-only
endif
	python3 benchmarks/v3/train.py build/studio-train
	$(CXX) $(CXXFLAGS) -fprofile-use -fprofile-partial-training -Iinclude -pthread -c studio/main.cpp -o build/tuned.o
	$(CXX) -pthread build/tuned.o -o build/studio -ldl
# === /tuned ===

# === embree ===
# Optional ray-throughput comparison: make bench-embree EMBREE=/path/to/embree
.PHONY: bench-embree
bench-embree: | build
	$(CXX) $(CXXFLAGS) -Iinclude -isystem $(EMBREE)/include -pthread benchmarks/v3/embree.cpp -L$(EMBREE)/lib64 -Wl,-rpath,$(abspath $(EMBREE))/lib64 -lembree4 -o build/bench-embree
	python3 benchmarks/v3/embree.py build/bench-embree
# === /embree ===

build/test-dynamics: tests/dynamics.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-create
check-create: build/test-dynamics build/studio
	./build/test-dynamics
	python3 tests/check_create.py

build/test-transport: tests/transport.cpp $(wildcard studio/*.hpp studio/vendor/*.h) $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@ -ldl

.PHONY: check-advance
check-advance: build/studio build/test-transport
	./build/test-transport
	python3 tests/check_advance.py

.PHONY: check-next
check-next: build/studio
	python3 tests/check_sessions.py
	python3 tests/check_components.py
	python3 tests/check_ballots.py
	python3 tests/check_usage.py
	python3 tests/check_predictions.py
	python3 tests/check_receipts.py
	python3 tests/check_rect.py
	python3 tests/check_deformation.py

build/check-pour: benchmarks/next/pour.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-pour
check-pour: build/check-pour build/studio
	./build/check-pour > build/pour.jsonl
	python3 tests/check_pour.py

build/check-cloud: benchmarks/next/cloud.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-cloud
check-cloud: build/check-cloud
	./build/check-cloud > build/cloud.jsonl

build/plume: examples/plume/main.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/test-plume: tests/plume.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude $< -o $@

.PHONY: check-plume
check-plume: check-cloud build/plume build/test-plume
	./build/test-plume
	./build/plume 12 48 > build/plume.ppm
	./build/plume 12 48 4 0 11 > build/plume.stream
	python3 -c 'from pathlib import Path as P; a=P("build/plume.ppm").read_bytes(); b=P("build/plume.stream").read_bytes(); assert b.endswith(a) and len(b)==2*len(a) and b!=a+a'

SOL := examples/portrait/sol.hpp examples/portrait/lighting.hpp
build/sol: examples/portrait/sol.cpp $(SOL) $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/test-eyelids: tests/eyelids.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-face
check-face: build/sol build/test-eyelids
	./build/test-eyelids
	./build/sol build/sol.ppm 13 128 4 -30 left 3

build/face-track: benchmarks/next/face.cpp $(SOL) $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/campaign: studio/campaign/main.cpp $(wildcard studio/campaign/*.hpp) $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

build/test-campaign: tests/campaign.cpp $(HEADERS) | build
	$(CXX) $(CXXFLAGS) -Iinclude -pthread $< -o $@

.PHONY: check-campaign
check-campaign: build/test-campaign build/campaign build/studio
	./build/test-campaign
	python3 tests/check_campaign.py
