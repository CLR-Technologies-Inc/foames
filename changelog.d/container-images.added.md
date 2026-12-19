Releases publish the dev bench and agent benchmark sandbox images to ghcr.io for amd64 and arm64, with signed build provenance and CycloneDX SBOMs attached to the release.
The dev bench pulls a published image when `BENCH_IMAGE` is set in `docker/.env`.
