#!/usr/bin/env bash
#
# Deploy twin4dem to EOSC via Helm using the decoded values.eosc.yml.
set -euo pipefail

owner_lc="${GITHUB_REPOSITORY_OWNER,,}"
helm upgrade --install twin4dem "oci://ghcr.io/${owner_lc}/twin4dem-charts/twin4dem" \
  --version "$CHART_VERSION" \
  --namespace "$EOSC_NAMESPACE" \
  -f "${RUNNER_TEMP}/values.eosc.yml" \
  --set-string "image.tag=${IMAGE_TAG}" \
  --set "migrations.enabled=${RUN_MIGRATIONS}" \
  --set "migrations.resetDb=${RESET_DB}" \
  --set "hydrate.enabled=${HYDRATE_DB}" \
  --wait \
  --timeout 5m
