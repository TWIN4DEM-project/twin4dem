#!/usr/bin/env bash
#
# Validate workflow_dispatch inputs for deploy-eosc.yml and export image_ref.
set -euo pipefail

if ! [[ "$INPUT_IMAGE_TAG" =~ ^[0-9A-Za-z][0-9A-Za-z._-]*$ ]]; then
  echo "Error: invalid image_tag '${INPUT_IMAGE_TAG}'." >&2
  exit 1
fi

if ! [[ "$INPUT_CHART_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Error: chart_version '${INPUT_CHART_VERSION}' must match '<X.Y.Z>'." >&2
  exit 1
fi

if [ "$INPUT_RESET_DB" = "true" ] && [ "$INPUT_RUN_MIGRATIONS" != "true" ]; then
  echo "Error: reset_db=true requires run_migrations=true (the reset runs inside the migrations hook Job)." >&2
  exit 1
fi

if [ "$INPUT_RESET_DB" = "true" ]; then
  echo "::warning::reset_db=true drops every table in the database before migrating."
fi

repo_lc="${GITHUB_REPOSITORY,,}"
echo "image_ref=ghcr.io/${repo_lc}:${INPUT_IMAGE_TAG}" >> "$GITHUB_OUTPUT"
