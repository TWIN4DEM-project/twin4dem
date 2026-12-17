#!/usr/bin/env bash
#
# Wait for web and Celery deployments on EOSC and print pod/route status.
set -euo pipefail

kubectl rollout status deployment/twin4dem -n "$EOSC_NAMESPACE" --timeout=120s
kubectl rollout status deployment/twin4dem-celery -n "$EOSC_NAMESPACE" --timeout=120s
kubectl get pods,routes -n "$EOSC_NAMESPACE" -l app.kubernetes.io/instance=twin4dem
