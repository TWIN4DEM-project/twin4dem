#!/usr/bin/env bash
#
# Verify that the target Docker image tag and Helm chart version exist in GHCR.
set -euo pipefail

docker buildx imagetools inspect "$IMAGE_REF" >/dev/null
echo "$HELM_TOKEN" | helm registry login ghcr.io --username "$GITHUB_ACTOR" --password-stdin
owner_lc="${GITHUB_REPOSITORY_OWNER,,}"
helm show chart "oci://ghcr.io/${owner_lc}/twin4dem-charts/twin4dem" \
  --version "$CHART_VERSION" >/dev/null
