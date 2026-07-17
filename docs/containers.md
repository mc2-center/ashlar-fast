# Containers

## Current: GitHub Container Registry (GHCR)

The production image is built and published automatically on each GitHub Release
by [`.github/workflows/release.yml`](../.github/workflows/release.yml):

- Registry: `ghcr.io/mc2-center/ashlar-fast`
- Tags: semver (`0.1.0`, `0.1`) + `latest` (on release) + `sha-<commit>`
- Platforms: `linux/amd64`, `linux/arm64`
- Built from the self-contained [`Dockerfile`](../Dockerfile); smoke-tested
  (`ashlar-fast --version`) before publishing.
- `ashlar-fast` is on `PATH` with no ENTRYPOINT, so it runs under Nextflow.

```bash
docker run --rm -v "$PWD":/data -w /data \
  ghcr.io/mc2-center/ashlar-fast:latest \
  ashlar-fast cycle1.ome.tif cycle2.ome.tif -m 30 -o mosaic.ome.tif
```

GHCR is the interim host. It is native to this repo and needs no extra secrets
(`GITHUB_TOKEN`).

## Future: nf-core convention

Per the nf-core custom-container spec
(<https://nf-co.re/docs/specifications/pipelines/recommendations/custom_containers>),
externally-hosted images should ultimately be moved into the nf-core registry so
they cannot be deleted by a third party. There are two supported paths:

1. **Seqera Containers / Wave** (nf-core's stated future default for module
   containers). This builds from a conda `environment.yml`. To use it,
   `ashlar-fast` would ship an `environment.yml` declaring `ashlar` (bioconda)
   plus the `ashlar-fast` pip package, then a container is generated at
   <https://seqera.io/containers/> and served from `community.wave.seqera.io`
   (Docker) and `community-cr-prod.seqera.io` (Singularity).
   Docs: <https://nf-co.re/docs/developing/containers/seqera-containers>

2. **Mirror to `quay.io/nf-core`** (for images not buildable from conda).
   Request via the nf-core `#request-core` Slack channel; a core-team member
   mirrors `ghcr.io/mc2-center/ashlar-fast:<tag>` to
   `quay.io/nf-core/ashlar-fast:<tag>` and sets the repo public.

When referenced in an nf-core module, the `container` directive uses the
Singularity-vs-Docker ternary; a mirrored image slots into the Docker branch as
`quay.io/nf-core/ashlar-fast:<tag>` (Docker URLs omit the `https://` prefix;
Singularity URLs include it).

Migration is deferred; GHCR serves until then.
