# Pinned ASHLAR v1.20.0 reference container.
#
# Phase 0 of the acceleration: a frozen, reproducible baseline the accelerated
# implementation is validated against. Matches upstream's own runtime stack
# (Python 3.12 + a JRE for pyjnius/BioFormats). Do NOT float these versions —
# the whole point is a stable golden reference.
FROM python:3.12-slim

# Full JDK required by pyjnius (it probes for javac, not just a JRE) to drive
# the bundled BioFormats jar.
RUN apt-get update && apt-get install -y --no-install-recommends \
        default-jdk-headless \
    && rm -rf /var/lib/apt/lists/*

# pyjnius resolves the JVM via JAVA_HOME.
ENV JAVA_HOME=/usr/lib/jvm/default-java

# Single-threaded numeric libs so per-edge FFT error metrics are deterministic
# and bit-identical to the (process-parallel, single-thread-per-worker) accel
# build — otherwise a borderline spanning-tree edge can flip between them.
ENV OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

# Pin the exact upstream release under validation.
RUN pip install --no-cache-dir "ashlar==1.20.0"

# In-process extractor that runs ashlar's real CLI and dumps shift JSON.
COPY run_reference.py /opt/reference/run_reference.py

WORKDIR /data
ENTRYPOINT ["python", "/opt/reference/run_reference.py"]
