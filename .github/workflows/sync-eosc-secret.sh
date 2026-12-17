#!/usr/bin/env bash
#
# Merge non-empty TWIN4DEM_BACKEND_* environment variables and secrets from the
# GitHub `eosc` Environment into the target Kubernetes/OKD Secret without
# overwriting unrelated keys (such as TWIN4DEM_BACKEND_SECRET_KEY).
set -euo pipefail

if [ "${HYDRATE_DB:-false}" = "true" ] && [ -z "${TWIN4DEM_BACKEND_ADMIN_PASSWORD:-}" ]; then
  echo "Error: TWIN4DEM_BACKEND_ADMIN_PASSWORD secret must be set in the 'eosc' environment when hydrate_db=true." >&2
  exit 1
fi

sync_keys='[
  "TWIN4DEM_BACKEND_ADMIN_PASSWORD",
  "TWIN4DEM_BACKEND_ADMIN_USERNAME",
  "TWIN4DEM_BACKEND_ADMIN_EMAIL",
  "TWIN4DEM_BACKEND_SITE_DOMAIN",
  "TWIN4DEM_BACKEND_SITE_NAME",
  "TWIN4DEM_BACKEND_GOOGLE_CLIENT_ID",
  "TWIN4DEM_BACKEND_GOOGLE_CLIENT_SECRET",
  "TWIN4DEM_BACKEND_MICROSOFT_CLIENT_ID",
  "TWIN4DEM_BACKEND_MICROSOFT_CLIENT_SECRET",
  "TWIN4DEM_BACKEND_MICROSOFT_TENANT",
  "TWIN4DEM_BACKEND_AUTO_SEED",
  "TWIN4DEM_BACKEND_FIXTURE_PATH"
]'

payload="$(jq -n --argjson keys "$sync_keys" \
  '{stringData: ($ENV | with_entries(select((.key | IN($keys[])) and .value != "")))}'
)"

if [ "$(printf '%s' "$payload" | jq '.stringData | length')" -eq 0 ]; then
  echo "No hydration credentials configured in 'eosc' environment; skipping Secret sync."
  exit 0
fi

printf '%s' "$payload" | kubectl patch secret "$EOSC_SECRET_NAME" \
  -n "$EOSC_NAMESPACE" \
  --type=merge \
  --patch-file /dev/stdin >/dev/null
