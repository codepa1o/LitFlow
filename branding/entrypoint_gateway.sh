#!/bin/sh
set -eu

: "${DEER_FLOW_HOME:=/app/backend/.deer-flow}"
: "${DEER_FLOW_CONFIG_PATH:=${DEER_FLOW_HOME}/config.yaml}"
: "${DEER_FLOW_EXTENSIONS_CONFIG_PATH:=${DEER_FLOW_HOME}/extensions_config.json}"
export DEER_FLOW_HOME DEER_FLOW_CONFIG_PATH DEER_FLOW_EXTENSIONS_CONFIG_PATH

mkdir -p "$DEER_FLOW_HOME" "$(dirname "$DEER_FLOW_EXTENSIONS_CONFIG_PATH")"

if [ ! -s "$DEER_FLOW_CONFIG_PATH" ]; then
  if [ ! -f /opt/litflow/branding/seed/config.yaml ]; then
    echo "LitFlow gateway seed config is missing: /opt/litflow/branding/seed/config.yaml" >&2
    exit 1
  fi
  cp /opt/litflow/branding/seed/config.yaml "$DEER_FLOW_CONFIG_PATH"
fi

if [ ! -s "$DEER_FLOW_EXTENSIONS_CONFIG_PATH" ]; then
  cp /opt/litflow/branding/extensions_config.json "$DEER_FLOW_EXTENSIONS_CONFIG_PATH"
fi

/app/backend/.venv/bin/python /opt/litflow/branding/prepare_gateway_config.py "$DEER_FLOW_CONFIG_PATH"

exec "$@"
