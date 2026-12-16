#!/usr/bin/env bash
#
# Decode values.eosc.yml and configure an isolated kubeconfig for EOSC deploys.
set -euo pipefail

kubeconfig="${RUNNER_TEMP}/kubeconfig"
values_file="${RUNNER_TEMP}/values.eosc.yml"

umask 077
printf '%s' "$VALUES_EOSC_YAML" | base64 --decode > "$values_file"

KUBECONFIG="$kubeconfig" kubectl config set-cluster eosc --server="$EOSC_SERVER" >/dev/null
KUBECONFIG="$kubeconfig" kubectl config set-credentials github-deploy --token="$EOSC_DEPLOY_TOKEN" >/dev/null
KUBECONFIG="$kubeconfig" kubectl config set-context eosc \
  --cluster=eosc \
  --user=github-deploy \
  --namespace="$EOSC_NAMESPACE" >/dev/null
KUBECONFIG="$kubeconfig" kubectl config use-context eosc >/dev/null
KUBECONFIG="$kubeconfig" kubectl auth can-i create deployments -n "$EOSC_NAMESPACE" >/dev/null
