.PHONY: reference-image exemplar golden equivalence clean-golden

# ---- Phase 0: pinned reference + golden outputs --------------------------

# Build the pinned ASHLAR v1.20.0 reference container.
reference-image:
	docker build -t ashlar-reference:1.20.0 reference/

# Fetch the exemplar-001 dataset (ASHLAR CI's dataset).
exemplar:
	bash scripts/fetch_exemplar.sh tests/data/exemplar-001

# Produce the golden reference: mosaic + shift dump, from the pinned container.
# Override IMGS / MSHIFT for other datasets.
IMGS  ?= tests/data/exemplar-001/*.ome.tif
MSHIFT ?= 30
golden: reference-image
	mkdir -p tests/data/golden
	python -m tests.equivalence.dump_shifts --engine ashlar \
		$(IMGS) -m $(MSHIFT) -o tests/data/golden/exemplar-001.ome.tif

# Compare the rewrite against the golden reference (fails on any violation).
equivalence:
	python -m tests.equivalence.dump_shifts --engine ashlar-fast \
		$(IMGS) -m $(MSHIFT) -o /tmp/exemplar-001.ome.tif
	python -m tests.equivalence.compare \
		--golden tests/data/golden/exemplar-001.ome.tif \
		--candidate /tmp/exemplar-001.ome.tif \
		--golden-shifts tests/data/golden/exemplar-001.shifts.json \
		--candidate-shifts /tmp/exemplar-001.shifts.json

# ---- Acceleration: build + validate the ashlar-fast path -----------------

fast-image: reference-image
	docker build -t ashlar-fast:dev -f fast/Dockerfile .

# Run the accelerated pipeline and byte-compare against the golden reference.
DFP ?= $(wildcard tests/data/exemplar-001/exemplar-001/illumination/*-dfp.tif)
FFP ?= $(wildcard tests/data/exemplar-001/exemplar-001/illumination/*-ffp.tif)
equivalence-fast: fast-image
	mkdir -p tmp/accel
	docker run --rm -v "$(PWD)":/data -w /data ashlar-fast:dev \
		$(IMGS) -m $(MSHIFT) --min-parallel-edges 0 \
		--dfp $(DFP) --ffp $(FFP) \
		-o tmp/accel/exemplar-001.ome.tif \
		--dump-shifts tmp/accel/exemplar-001.shifts.json
	docker run --rm -v "$(PWD)":/data -w /data --entrypoint python ashlar-fast:dev \
		-m tests.equivalence.compare \
		--golden tests/data/golden/exemplar-001.ome.tif \
		--candidate tmp/accel/exemplar-001.ome.tif \
		--golden-shifts tests/data/golden/exemplar-001.shifts.json \
		--candidate-shifts tmp/accel/exemplar-001.shifts.json

# Scaling table for the phase-correlation primitive (serial vs threading vs loky).
bench-fast: fast-image
	docker run --rm --cpus 8 -v "$(PWD)":/data -w /data \
		--entrypoint python ashlar-fast:dev /data/benchmarks/scale.py

clean-golden:
	rm -rf tests/data/golden
