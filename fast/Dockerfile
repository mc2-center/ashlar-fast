# ashlar-fast image: the pinned reference stack (ashlar + JVM + tifffile) plus
# joblib for process-parallel edge registration and our ashlar_fast package.
# Built ON the reference so the reused ashlar algorithm classes are byte-identical.
FROM ashlar-reference:1.20.0

RUN pip install --no-cache-dir "joblib>=1.3" "threadpoolctl>=3"

# One thread per numeric lib: we parallelize ACROSS edges/tiles with processes,
# so nested multi-threaded FFT/BLAS would oversubscribe the cores (thrashing) and
# make FFT error metrics vary in low bits run-to-run — which can flip a borderline
# spanning-tree edge and shift a whole component. Single-threaded per worker is
# both faster here and deterministic.
ENV OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

COPY ashlar_fast /opt/ashlar_fast/ashlar_fast
ENV PYTHONPATH=/opt/ashlar_fast

WORKDIR /data
ENTRYPOINT ["python", "-m", "ashlar_fast.run"]
