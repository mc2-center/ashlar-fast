# Self-contained production image for ashlar-fast.
#
# Unlike fast/Dockerfile (which builds FROM a locally-built reference image for
# development), this is standalone: it installs pinned ASHLAR + a JDK + the
# ashlar_fast package from source, so CI can build and publish it directly.
# Built and pushed automatically on release by .github/workflows/release.yml.
FROM python:3.12-slim

# Full JDK required by pyjnius (it probes for javac) to drive ASHLAR's bundled
# BioFormats jar.
RUN apt-get update && apt-get install -y --no-install-recommends \
        default-jdk-headless \
    && rm -rf /var/lib/apt/lists/*
ENV JAVA_HOME=/usr/lib/jvm/default-java

# One thread per numeric lib: ashlar-fast parallelizes ACROSS tiles/channels with
# processes, so nested multi-threaded FFT/BLAS would oversubscribe cores and make
# FFT error metrics nondeterministic. Single-threaded per worker is faster here
# and deterministic.
ENV OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

WORKDIR /opt/ashlar-fast
COPY pyproject.toml README.md ./
COPY ashlar_fast ./ashlar_fast
# Installs the `ashlar-fast` console script and pinned deps (ashlar==1.20.0 ...).
RUN pip install --no-cache-dir .

# No ENTRYPOINT: `ashlar-fast` is on PATH (nf-core/nextflow convention), so
# `docker run <image> ashlar-fast ...` works and the shell stays available.
WORKDIR /data
