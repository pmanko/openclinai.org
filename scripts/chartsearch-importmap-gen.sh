#!/usr/bin/env bash
# Generate the custom importmap.json that Caddy serves at
# /openmrs/spa/importmap.json. We fetch the current baked importmap from
# the running frontend container, then rewrite only the
# @openmrs/esm-chartsearchai-app entry to point at our locally-built
# bundle directory. Re-fetching the base each run keeps unrelated module
# version entries in sync with whatever `:nightly-chartsearch` is
# currently in use — no manual editing of importmap.json ever.
#
# Where the base is fetched from:
#   - default: the local docker container `${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}-openmrs-frontend`
#   - cloud:   pass CLOUD=1 to fetch via gcp_ssh + the VM's container
#
# Output: artifacts/openmrs/spa-custom/importmap.json

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
if [ -f "${ROOT}/scripts/sandbox-env-lib.sh" ]; then
  # shellcheck source=scripts/sandbox-env-lib.sh
  . "${ROOT}/scripts/sandbox-env-lib.sh"
  load_sandbox_env "${ROOT}"
fi
FRONTEND_CONTAINER="${OPENMRS_FRONTEND:-${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}-openmrs-frontend}"
ARTIFACT_DIR="${ROOT}/artifacts/openmrs/spa-custom"
TARGET_NAME="openmrs-esm-chartsearchai-app-multiturn"
OUT="${ARTIFACT_DIR}/importmap.json"
ENTRY_VALUE="./${TARGET_NAME}/openmrs-esm-chartsearchai-app.js"

mkdir -p "${ARTIFACT_DIR}"

if ! command -v jq >/dev/null 2>&1; then
  echo "error: jq is required to rewrite the importmap entry" >&2
  exit 1
fi

if [ "${CLOUD:-0}" = "1" ]; then
  echo "ERROR: cloud importmap generation is pending umbrella U3 migration." >&2
  exit 1
else
  echo "==> fetching live importmap from local frontend container (${FRONTEND_CONTAINER})"
  if ! docker inspect -f '{{.State.Status}}' "${FRONTEND_CONTAINER}" >/dev/null 2>&1; then
    echo "error: ${FRONTEND_CONTAINER} container not running locally" >&2
    echo "  bring the local sandbox up first (make sandbox-up)" >&2
    exit 1
  fi
  BASE_JSON="$(docker exec "${FRONTEND_CONTAINER}" cat /usr/share/nginx/html/importmap.json)"
fi

echo "${BASE_JSON}" | jq --arg value "${ENTRY_VALUE}" '.imports."@openmrs/esm-chartsearchai-app" = $value' > "${OUT}"

echo "    wrote ${OUT}"
echo "    chartsearchai entry → $(jq -r '.imports."@openmrs/esm-chartsearchai-app"' "${OUT}")"
echo "    total entries: $(jq '.imports | length' "${OUT}")"
