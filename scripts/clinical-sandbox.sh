#!/usr/bin/env bash
# scripts/clinical-sandbox.sh
# Manage the integrated local clinical sandbox: OpenMRS 3 + QueryStore,
# stock OpenELIS Global 2 (with its private fhir.openelis.org sidecar isolated
# on an internal network), a dedicated Central HAPI FHIR v8 Consolidated SHR,
# one shared Med Agent Hub, host llama.cpp Router Mode (:8077), and MedLog
# telemetry (:15000 / :18080).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "${ROOT}"

# shellcheck source=scripts/sandbox-env-lib.sh
. "${ROOT}/scripts/sandbox-env-lib.sh"
load_sandbox_env "${ROOT}"

COMPOSE_FILE="${SANDBOX_COMPOSE_FILE:-${ROOT}/compose/clinical-sandbox.yml}"
STATE_DIR="${SANDBOX_STATE_DIR:-${ROOT}/artifacts/clinical-sandbox}"
SANDBOX_ENV_FILE="${SANDBOX_ENV_FILE:-${STATE_DIR}/sandbox.env}"
OPENELIS_DOCKER_DIR="${OPENELIS_DOCKER_DIR:-${STATE_DIR}/openelis-docker}"
OPENELIS_DOCKER_REPO="${OPENELIS_DOCKER_REPO:-https://github.com/DIGI-UW/openelis-docker.git}"
OPENELIS_DOCKER_REF="${OPENELIS_DOCKER_REF:-cf6017cf41866941e5889b5f1c7090a98442b406}"
OPENELIS_COMMON_PROPS="${STATE_DIR}/openelis-common.properties"
SHR_INTERNAL_URL="http://shr-hapi:8080/fhir/"
SMOKE_RECEIPT="${SANDBOX_SMOKE_OUTPUT:-${STATE_DIR}/m1-smoke.json}"
SANDBOX_PIN_FILE="${SANDBOX_PIN_FILE:-${ROOT}/environments/clinical-sandbox/sandbox-baseline.json}"
SANDBOX_CORPUS_FULL_DIR="${SANDBOX_CORPUS_FULL_DIR:-${STATE_DIR}/corpus-full}"
SANDBOX_BASE_OPENMRS_DUMP="${SANDBOX_BASE_OPENMRS_DUMP:-${ROOT}/artifacts/hiv-baseline/openmrs.sql.gz}"
SANDBOX_EXPORT_DIR="${SANDBOX_EXPORT_DIR:-${STATE_DIR}/baseline-export}"

PROFILES=()
add_profile() {
  local candidate="$1" existing
  [[ -n "${candidate}" ]] || return 0
  for existing in ${PROFILES[@]+"${PROFILES[@]}"}; do
    [[ "${existing}" == "${candidate}" ]] && return 0
  done
  PROFILES+=("${candidate}")
}

if [[ -n "${SANDBOX_PROFILES:-}" ]]; then
  IFS=',' read -r -a raw_profiles <<< "${SANDBOX_PROFILES}"
  for p in ${raw_profiles[@]+"${raw_profiles[@]}"}; do
    add_profile "${p}"
  done
fi
if [[ "${SANDBOX_ALL:-0}" == "1" ]]; then
  add_profile "ips"
  add_profile "analytics"
fi

WITH_LLAMA="${WITH_LLAMA:-${SANDBOX_WITH_LLAMA:-1}}"
WITH_MEDLOG="${WITH_MEDLOG:-${SANDBOX_WITH_MEDLOG:-1}}"
PURGE="${SANDBOX_PURGE:-0}"
WAIT_TIMEOUT_SECONDS="${SANDBOX_WAIT_TIMEOUT_SECONDS:-900}"

usage() {
  cat >&2 <<'EOF'
Usage: scripts/clinical-sandbox.sh {up|down|status|reset|smoke|workflows-smoke|profiles-smoke|project-smoke|bake|baseline-export|baseline-publish} [options]

Options:
  --profile NAME       Enable opt-in compose profile (ips, analytics; repeatable)
  --all                Enable all opt-in profiles (ips + analytics) alongside llama-router & MedLog
  --with-llama         Manage host llama-router on :8077 (default)
  --no-llama           Skip starting/stopping host llama-router
  --with-medlog        Manage MedLog ClickStack/HyperDX telemetry stack (default)
  --no-medlog          Skip starting/stopping MedLog telemetry stack
  --volumes            Remove named volumes on `down` (same as SANDBOX_PURGE=1)
EOF
}

if (( $# < 1 )); then
  usage
  exit 2
fi

CMD="$1"
shift

while (( $# > 0 )); do
  case "$1" in
    --profile)
      if (( $# < 2 )); then
        usage
        exit 2
      fi
      add_profile "$2"
      shift 2
      ;;
    --profile=*)
      add_profile "${1#*=}"
      shift
      ;;
    --all)
      add_profile "ips"
      add_profile "analytics"
      shift
      ;;
    --with-llama)
      WITH_LLAMA=1
      shift
      ;;
    --no-llama|--without-llama)
      WITH_LLAMA=0
      shift
      ;;
    --with-medlog)
      WITH_MEDLOG=1
      shift
      ;;
    --no-medlog|--without-medlog)
      WITH_MEDLOG=0
      shift
      ;;
    --volumes)
      PURGE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: unknown argument: $1" >&2
      usage
      exit 2
      ;;
  esac
done

case "${CMD}" in
  up|down|status|reset|smoke|workflows-smoke|profiles-smoke|project-smoke|bake|baseline-export|baseline-publish) ;;
  *)
    usage
    exit 2
    ;;
esac

if [[ ( "${CMD}" == "up" || "${CMD}" == "reset" || "${CMD}" == "bake" ) && "$(id -u)" == "0" ]]; then
  echo "ERROR: clinical-sandbox.sh ${CMD} must run as a non-root host user." >&2
  exit 1
fi

ensure_openmrs_modules() {
  if [[ "${SANDBOX_SKIP_MODULE_BUILD:-0}" == "1" ]]; then
    return 0
  fi
  if ! compgen -G "${ROOT}/artifacts/openmrs/modules/querystore-*.omod" >/dev/null \
     || ! compgen -G "${ROOT}/artifacts/openmrs/modules/chartsearchai-*.omod" >/dev/null; then
    echo "==> Building pinned OpenMRS ChartSearchAI + QueryStore modules"
    make openmrs-source-pair-build
  fi
}

has_profile() {
  local target="$1"
  for p in ${PROFILES[@]+"${PROFILES[@]}"}; do
    if [[ "${p}" == "${target}" ]]; then
      return 0
    fi
  done
  return 1
}

ensure_analytics_warehouse_db() {
  if ! has_profile analytics; then
    return 0
  fi
  echo "==> Ensuring Spark ThriftServer Hive database 'openelis' exists"
  compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" spark-thriftserver
  for _ in $(seq 1 60); do
    if compose_cmd exec -T spark-thriftserver \
      beeline -u 'jdbc:hive2://localhost:10000' --silent=true \
      -e 'CREATE DATABASE IF NOT EXISTS openelis;' >/dev/null 2>&1; then
      echo "  OK: Hive database 'openelis' ready"
      return 0
    fi
    sleep 3
  done
  echo "ERROR: Spark ThriftServer did not become ready on port 10000 within 180s" >&2
  return 1
}

ensure_sandbox_images() {
  local backend_local_image="${SANDBOX_OPENMRS_LOCAL_BACKEND_IMAGE:-clinical-sandbox-openmrs-backend:dev}"
  local data_pipes_local_image="${SANDBOX_DATA_PIPES_LOCAL_IMAGE:-catalyst/fhir-data-pipes-controller:dev}"
  local superset_local_image="${SANDBOX_SUPERSET_LOCAL_IMAGE:-catalyst/superset:hive}"
  local gateway_local_image="${SANDBOX_CATALYST_GATEWAY_LOCAL_IMAGE:-clinical-sandbox-catalyst-gateway:dev}"
  local ui_local_image="${SANDBOX_CATALYST_UI_LOCAL_IMAGE:-clinical-sandbox-catalyst-ui:dev}"

  if [[ "${SANDBOX_BUILD:-0}" == "1" ]] || ! med_agent_hub_image_matches_pin; then
    echo "==> Building ${SANDBOX_HUB_LOCAL_IMAGE:-med-agent-hub:dev} at ${HUB_BUILD_REVISION}"
    compose_cmd build med-agent-hub
  fi
  if [[ "${SANDBOX_BUILD:-0}" == "1" ]] || ! docker image inspect "${backend_local_image}" >/dev/null 2>&1; then
    echo "==> Building OpenMRS backend image (${backend_local_image})"
    compose_cmd build backend
  fi
  if has_profile analytics; then
    if [[ "${SANDBOX_BUILD:-0}" == "1" ]] || ! docker image inspect "${data_pipes_local_image}" >/dev/null 2>&1; then
      echo "==> Building FHIR Data Pipes native controller image (${data_pipes_local_image})"
      compose_cmd build fhir-data-pipes
    fi
    if [[ "${SANDBOX_BUILD:-0}" == "1" ]] || ! docker image inspect "${superset_local_image}" >/dev/null 2>&1; then
      echo "==> Building Catalyst Superset image (${superset_local_image})"
      compose_cmd build superset
    fi
    if [[ "${SANDBOX_BUILD:-0}" == "1" ]] || ! docker image inspect "${gateway_local_image}" >/dev/null 2>&1; then
      echo "==> Building Catalyst Gateway image (${gateway_local_image})"
      compose_cmd build catalyst-gateway
    fi
    if [[ "${SANDBOX_BUILD:-0}" == "1" ]] || ! docker image inspect "${ui_local_image}" >/dev/null 2>&1; then
      echo "==> Building Catalyst UI image (${ui_local_image})"
      compose_cmd build catalyst-ui
    fi
  fi
}

ensure_llama_router() {
  if [[ "${WITH_LLAMA}" != "1" ]]; then
    echo "==> Skipping host llama-router (WITH_LLAMA=${WITH_LLAMA})"
    return 0
  fi
  local router_port="${LLAMA_ROUTER_PORT:-8077}"
  local llm_url="${MED_AGENT_LLM_BASE_URL:-http://host.docker.internal:${router_port}}"
  case "${llm_url}" in
    *":${router_port}"|*":${router_port}/"*) ;;
    *)
      echo "==> External LLM endpoint configured (${llm_url}); skipping local llama-router"
      return 0
      ;;
  esac
  if curl -fsS --max-time 3 "http://127.0.0.1:${router_port}/v1/models" >/dev/null 2>&1; then
    echo "==> Host llama-router already active on 127.0.0.1:${router_port}"
    return 0
  fi
  echo "==> Starting host llama-router daemon on 127.0.0.1:${router_port}"
  LLAMA_ROUTER_PORT="${router_port}" "${ROOT}/scripts/llama-router-up.sh" --daemon
}

ensure_medlog_stack() {
  if [[ "${WITH_MEDLOG}" != "1" ]]; then
    echo "==> Skipping MedLog telemetry stack (WITH_MEDLOG=${WITH_MEDLOG})"
    return 0
  fi
  echo "==> Ensuring MedLog telemetry stack on 127.0.0.1:${MEDLOG_RECEIVER_PORT:-15000} (HyperDX UI :${MEDLOG_HYPERDX_APP_PORT:-18080})"
  MEDLOG_API_KEY="${MEDLOG_API_KEY}" "${ROOT}/scripts/medlog-stack.sh" up
}

run_sandbox_reset() {
  sync_openelis_docker
  ensure_sandbox_env
  ensure_openmrs_modules
  compose_cmd config --quiet

  python3 "${ROOT}/scripts/sandbox-baseline.py" check
  ensure_sandbox_images
  ensure_llama_router
  ensure_medlog_stack

  echo "==> Preparing data and cert services for clean multi-store restore"
  compose_cmd stop proxy gateway backend shr-hapi fhir.openelis.org oe.openelis.org >/dev/null 2>&1 || true
  compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" \
    db elasticsearch shr-db db.openelis.org certs
  OMRS_CONFIG_CREATE_TABLES=false compose_cmd create --no-build backend >/dev/null

  echo "==> Restoring pre-baked multi-store baseline"
  python3 "${ROOT}/scripts/sandbox-baseline.py" restore

  ensure_analytics_warehouse_db

  echo "==> Starting clinical sandbox on restored baseline"
  OMRS_CONFIG_CREATE_TABLES=false compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}"

  echo "==> Verifying restored baseline across all 3 stores (0 re-embedding)"
  python3 "${ROOT}/scripts/sandbox-baseline.py" verify
  compose_cmd ps
  echo ""
  print_endpoints
}

sync_openelis_docker() {
  if [[ ! -d "${OPENELIS_DOCKER_DIR}/.git" && ! -f "${OPENELIS_DOCKER_DIR}/.git" ]]; then
    mkdir -p "${STATE_DIR}"
    git clone --filter=blob:none --no-checkout "${OPENELIS_DOCKER_REPO}" "${OPENELIS_DOCKER_DIR}"
    git -C "${OPENELIS_DOCKER_DIR}" fetch --depth 1 origin "${OPENELIS_DOCKER_REF}"
    git -C "${OPENELIS_DOCKER_DIR}" checkout --quiet --detach FETCH_HEAD
  fi

  local actual_sha
  actual_sha="$(git -C "${OPENELIS_DOCKER_DIR}" rev-parse HEAD)"
  if [[ "${actual_sha}" != "${OPENELIS_DOCKER_REF}" ]]; then
    git -C "${OPENELIS_DOCKER_DIR}" fetch --depth 1 origin "${OPENELIS_DOCKER_REF}"
    git -C "${OPENELIS_DOCKER_DIR}" checkout --quiet --detach FETCH_HEAD
  fi

  mkdir -p \
    "${OPENELIS_DOCKER_DIR}/configs/plugins" \
    "${OPENELIS_DOCKER_DIR}/configs/logs/oeLogs" \
    "${OPENELIS_DOCKER_DIR}/configs/logs/tomcatLogs" \
    "${OPENELIS_DOCKER_DIR}/configs/properties" \
    "${OPENELIS_DOCKER_DIR}/configs/programs" \
    "${OPENELIS_DOCKER_DIR}/configs/configuration" \
    "${OPENELIS_DOCKER_DIR}/configs/branding" \
    "${OPENELIS_DOCKER_DIR}/configs/nce-attachments" \
    "${OPENELIS_DOCKER_DIR}/configs/translation" \
    "${ROOT}/artifacts/openmrs/modules" \
    "${ROOT}/artifacts/openmrs/spa-custom" \
    "${ROOT}/artifacts/openmrs/backend-logs" \
    "${ROOT}/artifacts/hub-trace" \
    "${STATE_DIR}/superset/outbox" \
    "${STATE_DIR}/superset/receipts"

  python3 "${ROOT}/scripts/sandbox_openelis_properties.py" \
    --input "${OPENELIS_DOCKER_DIR}/configs/properties/common.properties" \
    --output "${OPENELIS_COMMON_PROPS}" \
    --shr-url "${SHR_INTERNAL_URL}"
}

med_agent_hub_image_matches_pin() {
  local current_rev hub_image="${SANDBOX_HUB_LOCAL_IMAGE:-med-agent-hub:dev}"
  current_rev="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "${hub_image}" 2>/dev/null || true)"
  [[ -n "${HUB_BUILD_REVISION:-}" && "${current_rev}" == "${HUB_BUILD_REVISION}" ]]
}

ensure_sandbox_env() {
  mkdir -p "${STATE_DIR}"
  python3 - "${SANDBOX_ENV_FILE}" <<'PY'
import os
from pathlib import Path
from secrets import token_hex
import sys

env_path = Path(sys.argv[1])
existing: dict[str, str] = {}
lines: list[str] = []
if env_path.is_file():
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        lines.append(raw)
        stripped = raw.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, v = stripped.split("=", 1)
            existing[k.strip()] = v.strip()

required = {
    "OMRS_DB_PASSWORD": token_hex(16),
    "MYSQL_ROOT_PASSWORD": token_hex(16),
    "SHR_DB_PASSWORD": token_hex(16),
    "OE_DB_PASSWORD": token_hex(16),
    "OPENELIS_DB_INIT_PASSWORD": token_hex(16),
    "OPENELIS_DB_SUPERUSER_PASSWORD": token_hex(16),
    "OPENELIS_DEFAULT_PW": f"Sandbox!{token_hex(8)}",
    "SSL_KEYSTORE_PASSWORD": token_hex(16),
    "SSL_TRUSTSTORE_PASSWORD": token_hex(16),
    "OE_ENCRYPTION_PASSWORD": token_hex(16),
    "SUPERSET_METADATA_PASSWORD": token_hex(16),
    "SUPERSET_SECRET_KEY": token_hex(24),
    "SUPERSET_ADMIN_PASSWORD": token_hex(16),
    "MEDLOG_API_KEY": f"medlog-{token_hex(16)}",
}
created = not env_path.is_file()
added = False
for k, val in required.items():
    if not existing.get(k):
        lines.append(f"{k}={val}")
        added = True

if created or added:
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(env_path, 0o600)
    if created:
        print(f"Generated sandbox runtime credentials at {env_path}")
PY

  load_env_file_defaults "${SANDBOX_ENV_FILE}"

  export MED_AGENT_HUB_UID="${MED_AGENT_HUB_UID:-$(id -u)}"
  export MED_AGENT_HUB_GID="${MED_AGENT_HUB_GID:-$(id -g)}"
  export QUERYSTORE_BASE_URL="${QUERYSTORE_BASE_URL:-http://backend:8080/openmrs}"
  export QUERYSTORE_USERNAME="${QUERYSTORE_USERNAME:-${CHARTSEARCH_ADMIN_USER:-admin}}"
  export QUERYSTORE_PASSWORD="${QUERYSTORE_PASSWORD:-${CHARTSEARCH_ADMIN_PASSWORD:-Admin123}}"
  export MEDLOG_API_KEY="${MEDLOG_API_KEY:-openclinai-medlog-local-dev}"
  if [[ -z "${HUB_BUILD_REVISION:-}" ]]; then
    HUB_BUILD_REVISION="$(git -C "${ROOT}/targets/med-agent-hub" rev-parse HEAD)"
    export HUB_BUILD_REVISION
  fi
}

compose_cmd() {
  local args=(docker compose --env-file "${SANDBOX_ENV_FILE}" -f "${COMPOSE_FILE}")
  for p in ${PROFILES[@]+"${PROFILES[@]}"}; do
    args+=(--profile "${p}")
  done
  "${args[@]}" "$@"
}

print_endpoints() {
  local router_port="${LLAMA_ROUTER_PORT:-8077}"
  cat <<EOF
Clinical sandbox endpoints (loopback only):
  OpenMRS 3 UI:      http://127.0.0.1:${SANDBOX_OPENMRS_PORT:-8088}/openmrs/spa
  OpenMRS FHIR2 R4:  http://127.0.0.1:${SANDBOX_OPENMRS_PORT:-8088}/openmrs/ws/fhir2/R4/
  Central SHR (R4):  http://127.0.0.1:${SHR_FHIR_PORT:-8090}/fhir/metadata
  OpenELIS 2 UI:     https://127.0.0.1:${SANDBOX_OPENELIS_HTTPS_PORT:-28443}/
  OpenELIS 2 App:    https://127.0.0.1:${SANDBOX_OPENELIS_APP_PORT:-28445}/OpenELIS-Global/
  Med Agent Hub:     http://127.0.0.1:${SANDBOX_HUB_PORT:-18081}/health
EOF
  if curl -fsS --max-time 2 "http://127.0.0.1:${router_port}/v1/models" >/dev/null 2>&1; then
    cat <<EOF
  llama-router:      http://127.0.0.1:${router_port}/v1/models
EOF
  fi
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -q "^${MEDLOG_COMPOSE_PROJECT:-openclinai-medlog}-"; then
    cat <<EOF
  MedLog Receiver:   http://127.0.0.1:${MEDLOG_RECEIVER_PORT:-15000}/docs
  MedLog HyperDX UI: http://127.0.0.1:${MEDLOG_HYPERDX_APP_PORT:-18080}/
  ClickHouse HTTP:   http://127.0.0.1:${HDX_DEV_CH_HTTP_PORT:-18123}/
EOF
  fi
  if has_profile ips || docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}-wahs-ips"; then
    cat <<EOF
  WAHS IPS Viewer:   http://127.0.0.1:${SANDBOX_IPS_PORT:-14000}/ips
EOF
  fi
  if has_profile analytics || docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}-catalyst-ui"; then
    cat <<EOF
  FHIR Data Pipes:   http://127.0.0.1:${SANDBOX_DATA_PIPES_PORT:-18090}/actuator/health
  Spark Thrift:      jdbc:hive2://127.0.0.1:${SANDBOX_SPARK_THRIFT_PORT:-10001}/openelis
  Superset UI:       http://127.0.0.1:${SANDBOX_SUPERSET_PORT:-18088}/
  Catalyst Gateway:  http://127.0.0.1:${SANDBOX_CATALYST_GATEWAY_PORT:-18000}/health
  Catalyst UI:       http://127.0.0.1:${SANDBOX_CATALYST_UI_PORT:-13000}/
EOF
  fi
}

case "${CMD}" in
  up)
    if [[ ! -f "${STATE_DIR}/corpus-provenance.json" \
       && "${SANDBOX_EMPTY:-0}" != "1" \
       && ( -n "${BASELINE:-}" || -n "${SANDBOX_BASELINE:-}" || -f "${SANDBOX_PIN_FILE}" ) ]]; then
      run_sandbox_reset
      exit 0
    fi

    sync_openelis_docker
    ensure_sandbox_env
    ensure_openmrs_modules
    compose_cmd config --quiet
    ensure_sandbox_images
    ensure_llama_router
    ensure_medlog_stack

    if [[ -f "${STATE_DIR}/corpus-provenance.json" ]]; then
      export OMRS_CONFIG_CREATE_TABLES=false
    fi

    ensure_analytics_warehouse_db

    echo "==> Starting clinical sandbox (wait timeout: ${WAIT_TIMEOUT_SECONDS}s)"
    compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}"
    compose_cmd ps
    echo ""
    print_endpoints
    ;;
  reset)
    run_sandbox_reset
    ;;
  workflows-smoke)
    sync_openelis_docker
    ensure_sandbox_env
    python3 "${ROOT}/scripts/sandbox-workflows-smoke.py" \
      --env-file "${SANDBOX_ENV_FILE}" \
      --compose-file "${COMPOSE_FILE}" \
      --output "${SANDBOX_WORKFLOWS_SMOKE_OUTPUT:-${STATE_DIR}/m4-workflows-smoke.json}"
    ;;
  profiles-smoke)
    sync_openelis_docker
    ensure_sandbox_env
    profile_list="ips,analytics"
    if (( ${#PROFILES[@]} > 0 )); then
      profile_list="$(IFS=,; echo "${PROFILES[*]}")"
    fi
    python3 "${ROOT}/scripts/sandbox-profiles-smoke.py" \
      --env-file "${SANDBOX_ENV_FILE}" \
      --compose-file "${COMPOSE_FILE}" \
      --profiles "${profile_list}" \
      --output "${SANDBOX_PROFILES_SMOKE_OUTPUT:-${STATE_DIR}/m5-profiles-smoke.json}"
    ;;
  bake)
    if [[ ! -f "${SANDBOX_CORPUS_FULL_DIR}/corpus-manifest.json" ]]; then
      echo "ERROR: full corpus missing ${SANDBOX_CORPUS_FULL_DIR}/corpus-manifest.json" >&2
      exit 1
    fi
    if [[ ! -f "${SANDBOX_BASE_OPENMRS_DUMP}" ]]; then
      echo "ERROR: base OpenMRS SQL dump missing at ${SANDBOX_BASE_OPENMRS_DUMP}" >&2
      echo "Set SANDBOX_BASE_OPENMRS_DUMP=/path/to/openmrs.sql.gz" >&2
      exit 1
    fi

    sync_openelis_docker
    ensure_sandbox_env
    ensure_openmrs_modules
    compose_cmd config --quiet

    echo "==> Resetting sandbox volumes for clean baseline bake"
    compose_cmd down --volumes --remove-orphans >/dev/null 2>&1 || true
    ensure_sandbox_images

    echo "==> Starting data and cert containers"
    compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" \
      db elasticsearch shr-db db.openelis.org certs

    echo "==> Loading base OpenMRS dictionary + full 5,404-patient overlay"
    # shellcheck disable=SC2016
    gunzip -c "${SANDBOX_BASE_OPENMRS_DUMP}" | compose_cmd exec -T db sh -c \
      'mariadb --user=root --password="$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 "${MYSQL_DATABASE:-openmrs}"'
    # shellcheck disable=SC2016
    compose_cmd exec -T db sh -c \
      'mariadb --user=root --password="$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 "${MYSQL_DATABASE:-openmrs}"' \
      < "${SANDBOX_CORPUS_FULL_DIR}/openmrs-sandbox.sql"
    # shellcheck disable=SC2016
    compose_cmd exec -T db sh -c \
      'mariadb --user=root --password="$MYSQL_ROOT_PASSWORD" "${MYSQL_DATABASE:-openmrs}" -e "
        DELETE FROM querystore_bootstrap_progress;
        INSERT INTO global_property (property, property_value, uuid) VALUES
          ('\''querystore.backend'\'', '\''elasticsearch'\'', UUID()),
          ('\''querystore.bootstrap.autostart'\'', '\''true'\'', UUID()),
          ('\''querystore.embedding.modelFilePath'\'', '\''chartsearchai/model.onnx'\'', UUID()),
          ('\''querystore.embedding.vocabFilePath'\'', '\''chartsearchai/vocab.txt'\'', UUID())
        ON DUPLICATE KEY UPDATE property_value=VALUES(property_value);"'

    echo "==> Starting OpenELIS and Central SHR to migrate schemas and load corpus"
    OMRS_CONFIG_CREATE_TABLES=false compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" \
      shr-hapi oe.openelis.org fhir.openelis.org
    compose_cmd stop oe.openelis.org fhir.openelis.org >/dev/null

    echo "==> Loading full 5,404-patient OpenELIS clinlims overlay"
    compose_cmd exec -T -e "PGPASSWORD=${OE_DB_PASSWORD}" db.openelis.org \
      psql --username clinlims --dbname clinlims --set=ON_ERROR_STOP=1 \
      < "${SANDBOX_CORPUS_FULL_DIR}/openelis-sandbox.sql" >/dev/null

    echo "==> Loading full 5,404-patient Central SHR NDJSON (workers=${SANDBOX_SHR_WORKERS:-8})"
    python3 "${ROOT}/scripts/build-sandbox-corpus.py" load-shr \
      --ndjson "${SANDBOX_CORPUS_FULL_DIR}/shr-transactions.ndjson" \
      --shr-url "http://127.0.0.1:${SHR_FHIR_PORT:-8090}/fhir" \
      --workers "${SANDBOX_SHR_WORKERS:-8}"
    compose_cmd stop shr-hapi >/dev/null

    echo "==> Starting OpenMRS backend to run QueryStore ONNX embedding & Lucene indexing"
    OMRS_CONFIG_CREATE_TABLES=false compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" \
      backend frontend gateway proxy

    OPENMRS_BASE="http://127.0.0.1:${SANDBOX_OPENMRS_PORT:-8088}/openmrs"
    OMRS_USER="${CHARTSEARCH_ADMIN_USER:-admin}"
    OMRS_PASS="${CHARTSEARCH_ADMIN_PASSWORD:-Admin123}"

    session_code="$(curl -s -o /dev/null -w "%{http_code}" -u "${OMRS_USER}:${OMRS_PASS}" "${OPENMRS_BASE}/ws/rest/v1/session" || true)"
    if [[ "${session_code}" != "200" ]]; then
      echo "==> Restarting OpenMRS backend once to exit first-boot initialsetup (got HTTP ${session_code})"
      compose_cmd restart backend >/dev/null
      compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" backend
      for _ in $(seq 1 60); do
        session_code="$(curl -s -o /dev/null -w "%{http_code}" -u "${OMRS_USER}:${OMRS_PASS}" "${OPENMRS_BASE}/ws/rest/v1/session" || true)"
        [[ "${session_code}" == "200" ]] && break
        sleep 5
      done
    fi

    echo "==> Provisioning eval-* accounts and configuring ChartSearchAI/QueryStore"
    CHARTSEARCH_BASE_URL="${OPENMRS_BASE}" \
    CHARTSEARCH_ADMIN_USER="${OMRS_USER}" \
    CHARTSEARCH_ADMIN_PASSWORD="${OMRS_PASS}" \
      python3 "${ROOT}/scripts/provision-evaluation-users.py"
    CHARTSEARCH_BASE_URL="${OPENMRS_BASE}" \
    CHARTSEARCH_ADMIN_USER="${OMRS_USER}" \
    CHARTSEARCH_ADMIN_PASSWORD="${OMRS_PASS}" \
      "${ROOT}/scripts/querystore-configure.sh"

    echo "==> Triggering OpenMRS Lucene searchindexupdate"
    curl -fsS -u "${OMRS_USER}:${OMRS_PASS}" -X POST "${OPENMRS_BASE}/ws/rest/v1/searchindexupdate" >/dev/null

    echo "==> Waiting for full QueryStore ONNX index completion and drift check"
    OPENMRS_BASE="${OPENMRS_BASE}" OMRS_USER="${OMRS_USER}" OMRS_PASS="${OMRS_PASS}" \
      python3 - <<'PY'
import base64, json, os, sys, time, urllib.request
base = os.environ["OPENMRS_BASE"]
auth = "Basic " + base64.b64encode(f"{os.environ['OMRS_USER']}:{os.environ['OMRS_PASS']}".encode()).decode()
def get_json(path):
    req = urllib.request.Request(f"{base}/ws/rest/v1/{path}", headers={"Authorization": auth})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())
deadline = time.monotonic() + 14400
attempt = 0
while time.monotonic() < deadline:
    attempt += 1
    try:
        st = get_json("querystore/indexingstatus")
    except Exception as exc:
        print(f"  [{attempt}] indexingstatus error: {exc}", flush=True)
        time.sleep(15)
        continue
    rows = st.get("types") or []
    failed = [row for row in rows if row.get("status") == "FAILED"]
    if failed:
        for row in failed:
            print(f"ERROR: {row.get('resourceType')} FAILED: {row.get('failureMessage')}", file=sys.stderr)
        raise SystemExit(1)
    if st.get("complete") is True:
        print("  QueryStore indexing complete!", flush=True)
        break
    if attempt == 1 or attempt % 4 == 0:
        summary = ", ".join(f"{r.get('resourceType')}:{r.get('status')}({r.get('documentsIndexed', 0)})" for r in rows)
        print(f"  [{attempt}] {summary}", flush=True)
    time.sleep(15)
else:
    raise SystemExit("ERROR: QueryStore indexing timed out after 4 hours")
PY

    drift_report="$(mktemp)"
    if curl -fsS --max-time 60 -u "${OMRS_USER}:${OMRS_PASS}" "${OPENMRS_BASE}/ws/rest/v1/querystore/drift" \
        | python3 "${ROOT}/scripts/check-querystore-drift.py" > "${drift_report}"; then
      cat "${drift_report}"
    else
      cat "${drift_report}" >&2 || true
      rm -f "${drift_report}"
      exit 1
    fi
    rm -f "${drift_report}"

    echo "==> Starting SHR briefly for export counts and exporting sandbox-baseline:local"
    compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" shr-hapi
    python3 "${ROOT}/scripts/sandbox-baseline.py" export \
      --output "${SANDBOX_EXPORT_DIR}" \
      --launchpad "${SANDBOX_CORPUS_FULL_DIR}/sandbox.html" \
      --corpus-manifest "${SANDBOX_CORPUS_FULL_DIR}/corpus-manifest.json" \
      --leave-stopped
    ;;
  baseline-export)
    ensure_sandbox_env
    python3 "${ROOT}/scripts/sandbox-baseline.py" export \
      --output "${SANDBOX_EXPORT_DIR}" \
      --launchpad "${SANDBOX_CORPUS_FULL_DIR}/sandbox.html" \
      --corpus-manifest "${SANDBOX_CORPUS_FULL_DIR}/corpus-manifest.json"
    ;;
  baseline-publish)
    python3 "${ROOT}/scripts/sandbox-baseline.py" publish \
      --output "${SANDBOX_EXPORT_DIR}" \
      ${NAME:+--name "${NAME}"}
    ;;
  down)
    if [[ -f "${SANDBOX_ENV_FILE}" ]]; then
      ensure_sandbox_env
      if (( ${#PROFILES[@]} == 0 )); then
        PROFILES=(analytics ips)
      fi
      if [[ "${PURGE}" == "1" ]]; then
        compose_cmd down --volumes --remove-orphans
        rm -f "${STATE_DIR}/corpus-provenance.json"
      else
        compose_cmd down --remove-orphans
      fi
    else
      echo "Sandbox env file not present (${SANDBOX_ENV_FILE}); skipping core sandbox compose down."
    fi
    if [[ "${WITH_MEDLOG}" == "1" ]]; then
      MEDLOG_PURGE="${PURGE}" "${ROOT}/scripts/medlog-stack.sh" down
    fi
    if [[ "${WITH_LLAMA}" == "1" ]]; then
      "${ROOT}/scripts/llama-router-down.sh"
    fi
    ;;
  status)
    if [[ ! -f "${SANDBOX_ENV_FILE}" ]]; then
      echo "Sandbox is not initialized (${SANDBOX_ENV_FILE} missing)."
    else
      ensure_sandbox_env
      compose_cmd ps
    fi
    echo ""
    router_port="${LLAMA_ROUTER_PORT:-8077}"
    if router_models="$(curl -fsS --max-time 3 "http://127.0.0.1:${router_port}/v1/models" 2>/dev/null)"; then
      echo "Host llama-router (127.0.0.1:${router_port}):"
      ROUTER_MODELS="${router_models}" python3 - <<'PY'
import json, os
items = json.loads(os.environ["ROUTER_MODELS"]).get("data") or []
loaded = [m.get("id") for m in items if (m.get("status") or {}).get("value") == "loaded"]
print(f"  active ({len(items)} models configured, {len(loaded)} currently loaded: {', '.join(loaded) if loaded else 'none — lazy load on demand'})")
PY
    else
      echo "Host llama-router (127.0.0.1:${router_port}): stopped"
    fi
    echo ""
    if docker ps --format '{{.Names}}' 2>/dev/null | grep -q "^${MEDLOG_COMPOSE_PROJECT:-openclinai-medlog}-"; then
      echo "MedLog telemetry (${MEDLOG_COMPOSE_PROJECT:-openclinai-medlog}):"
      "${ROOT}/scripts/medlog-stack.sh" status
    else
      echo "MedLog telemetry (${MEDLOG_COMPOSE_PROJECT:-openclinai-medlog}): stopped"
    fi
    if [[ -f "${SANDBOX_ENV_FILE}" ]]; then
      echo ""
      print_endpoints
    fi
    ;;
  project-smoke)
    ensure_sandbox_env
    CORPUS_DIR="${SANDBOX_CORPUS_DIR:-${STATE_DIR}/corpus-smoke-20}"
    if [[ ! -f "${CORPUS_DIR}/corpus-manifest.json" ]]; then
      echo "ERROR: corpus directory missing ${CORPUS_DIR}/corpus-manifest.json" >&2
      echo "Run scripts/build-sandbox-corpus.py build --stratified-smoke-20 ... --output-dir ${CORPUS_DIR} first." >&2
      exit 1
    fi

    echo "==> Loading projected OpenMRS overlay into quiescent MariaDB"
    compose_cmd stop backend >/dev/null
    # shellcheck disable=SC2016
    compose_cmd exec -T db sh -c \
      'mariadb --user=root --password="$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 "${MYSQL_DATABASE:-openmrs}"' \
      < "${CORPUS_DIR}/openmrs-sandbox.sql"
    compose_cmd start backend >/dev/null
    compose_cmd up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT_SECONDS}" backend

    echo "==> Loading projected OpenELIS clinlims overlay"
    compose_cmd exec -T -e "PGPASSWORD=${OE_DB_PASSWORD}" db.openelis.org \
      psql --username clinlims --dbname clinlims --set=ON_ERROR_STOP=1 \
      < "${CORPUS_DIR}/openelis-sandbox.sql" >/dev/null

    echo "==> Loading projected SHR transaction bundles"
    python3 "${ROOT}/scripts/build-sandbox-corpus.py" load-shr \
      --ndjson "${CORPUS_DIR}/shr-transactions.ndjson" \
      --shr-url "http://127.0.0.1:${SHR_FHIR_PORT:-8090}/fhir"

    echo "==> Verifying live three-way projection invariants"
    python3 "${ROOT}/scripts/build-sandbox-corpus.py" verify-live \
      --corpus-dir "${CORPUS_DIR}" \
      --openmrs-db-container "${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}-openmrs-db" \
      --openmrs-db-name "${OMRS_DB_NAME:-openmrs}" \
      --openelis-db-container "${SANDBOX_CONTAINER_PREFIX:-clinical-sandbox}-openelis-db" \
      --openmrs-base-url "http://127.0.0.1:${SANDBOX_OPENMRS_PORT:-8088}/openmrs" \
      --shr-base-url "http://127.0.0.1:${SHR_FHIR_PORT:-8090}/fhir" \
      --openmrs-user "${CHARTSEARCH_ADMIN_USER:-admin}" \
      --openmrs-password "${CHARTSEARCH_ADMIN_PASSWORD:-Admin123}" \
      --receipt "${STATE_DIR}/m2-projection-smoke.json"
    ;;
  smoke)
    sync_openelis_docker
    ensure_sandbox_env

    echo "==> Validating opt-in analytics and ips profiles resolve cleanly"
    docker compose --env-file "${SANDBOX_ENV_FILE}" -f "${COMPOSE_FILE}" \
      --profile analytics --profile ips config --quiet

    echo "==> Verifying OpenELIS mounted /run/secrets/common.properties"
    compose_cmd exec -T oe.openelis.org cat /run/secrets/common.properties \
      | python3 "${ROOT}/scripts/sandbox_openelis_properties.py" --verify - --shr-url "${SHR_INTERNAL_URL}"

    echo "==> Running integrated sandbox live smoke checks"
    SANDBOX_PROJECT="${SANDBOX_PROJECT_NAME:-clinical-sandbox}" \
    SHR_PORT="${SHR_FHIR_PORT:-8090}" \
    OPENMRS_PORT="${SANDBOX_OPENMRS_PORT:-8088}" \
    OPENELIS_HTTPS_PORT="${SANDBOX_OPENELIS_HTTPS_PORT:-28443}" \
    OPENELIS_APP_PORT="${SANDBOX_OPENELIS_APP_PORT:-28445}" \
    HUB_PORT="${SANDBOX_HUB_PORT:-18081}" \
    SSL_KEYSTORE_PASSWORD="${SSL_KEYSTORE_PASSWORD}" \
    SANDBOX_ENV_FILE="${SANDBOX_ENV_FILE}" \
    COMPOSE_FILE="${COMPOSE_FILE}" \
    SMOKE_RECEIPT="${SMOKE_RECEIPT}" \
    python3 - <<'PY'
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import ssl
import subprocess
import urllib.error
import urllib.request

env_file = os.environ["SANDBOX_ENV_FILE"]
compose_file = os.environ["COMPOSE_FILE"]
shr_base = f"http://127.0.0.1:{os.environ['SHR_PORT']}/fhir"
openmrs_base = f"http://127.0.0.1:{os.environ['OPENMRS_PORT']}"
openelis_ui_url = f"https://127.0.0.1:{os.environ['OPENELIS_HTTPS_PORT']}/"
openelis_app_url = f"https://127.0.0.1:{os.environ['OPENELIS_APP_PORT']}/OpenELIS-Global/"
hub_base = f"http://127.0.0.1:{os.environ['HUB_PORT']}"
receipt_path = Path(os.environ["SMOKE_RECEIPT"])
keystore_pw = os.environ["SSL_KEYSTORE_PASSWORD"]

compose = ["docker", "compose", "--env-file", env_file, "-f", compose_file]
insecure_ssl = ssl._create_unverified_context()


def http_request(url, method="GET", body=None, headers=None, context=None, timeout=30):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/fhir+json, application/json, */*"}
    if body is not None:
        req_headers["Content-Type"] = "application/fhir+json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, context=context, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


# 1. Running containers: loopback-only published ports & no profile-gated services
ps_raw = subprocess.check_output([*compose, "ps", "--format", "json"], text=True)
running_services = []
for line in ps_raw.splitlines():
    line = line.strip()
    if not line:
        continue
    row = json.loads(line)
    running_services.append(row)

service_names = sorted({row.get("Service", "") for row in running_services})
forbidden_default = {
    "spark-thriftserver",
    "fhir-data-pipes",
    "superset-metadata-db",
    "superset-init",
    "superset",
    "catalyst-gateway",
    "catalyst-ui",
    "wahs-ips",
}
leaked = sorted(forbidden_default & set(service_names))
assert not leaked, f"Profile-gated services running by default: {leaked}"

non_loopback = []
for row in running_services:
    for pub in row.get("Publishers") or []:
        url = pub.get("URL") or ""
        published = pub.get("PublishedPort") or 0
        if published and url != "127.0.0.1":
            non_loopback.append((row.get("Service"), url, published))
assert not non_loopback, f"Non-loopback published ports detected: {non_loopback}"

# 2. Central HAPI FHIR v8 SHR CapabilityStatement & live round-trips
status, meta_raw = http_request(f"{shr_base}/metadata")
assert status == 200, f"SHR metadata returned {status}"
meta = json.loads(meta_raw)
assert meta.get("resourceType") == "CapabilityStatement"
assert meta.get("fhirVersion") == "4.0.1", meta.get("fhirVersion")

server_ops = set()
resource_types = set()
patient_ops = set()
all_ops = set()
for rest in meta.get("rest", []):
    for op in rest.get("operation", []):
        server_ops.add(op.get("name"))
        all_ops.add(op.get("name"))
    for res in rest.get("resource", []):
        rtype = res.get("type")
        resource_types.add(rtype)
        for op in res.get("operation", []):
            all_ops.add(op.get("name"))
            if rtype == "Patient":
                patient_ops.add(op.get("name"))

assert "summary" in patient_ops, f"IPS $summary missing from Patient ops: {sorted(patient_ops)}"
assert "Subscription" in resource_types, "Subscription resource missing from SHR CapabilityStatement"
cr_candidates = {"evaluate-measure", "care-gaps", "apply", "evaluate", "data-requirements", "package"}
cr_ops_found = sorted(cr_candidates & all_ops)
assert cr_ops_found, f"CR/CQL operations missing from SHR CapabilityStatement; saw {sorted(all_ops)}"

# Live client_id_strategy=ANY + IPS $summary round-trip
test_patient_id = "sandbox-smoke-uuidv5-check"
test_sub_id = "sandbox-smoke-resthook"
patient_payload = {
    "resourceType": "Patient",
    "id": test_patient_id,
    "active": True,
    "name": [{"family": "Smoke", "given": ["Sandbox"]}],
    "gender": "female",
    "birthDate": "1990-01-15",
}
try:
    p_status, p_body = http_request(f"{shr_base}/Patient/{test_patient_id}", method="PUT", body=patient_payload)
    assert p_status in (200, 201), f"PUT Patient returned {p_status}: {p_body}"
    p_json = json.loads(p_body)
    assert p_json.get("id") == test_patient_id, f"Expected client-assigned id {test_patient_id}, got {p_json.get('id')}"

    s_status, s_body = http_request(f"{shr_base}/Patient/{test_patient_id}/$summary", timeout=60)
    assert s_status == 200, f"$summary returned {s_status}: {s_body}"
    s_json = json.loads(s_body)
    assert s_json.get("resourceType") == "Bundle" and s_json.get("type") == "document", s_json.get("type")
    first_type = (s_json.get("entry") or [{}])[0].get("resource", {}).get("resourceType")
    assert first_type == "Composition", f"Expected Composition entry first in IPS Bundle, got {first_type}"

    sub_payload = {
        "resourceType": "Subscription",
        "id": test_sub_id,
        "status": "requested",
        "reason": "Clinical sandbox M1 REST-hook capability smoke",
        "criteria": "Observation?code=http://loinc.org|25836-8",
        "channel": {
            "type": "rest-hook",
            "endpoint": "http://med-agent-hub:8080/health",
            "payload": "application/fhir+json",
        },
    }
    sub_status, sub_body = http_request(f"{shr_base}/Subscription/{test_sub_id}", method="PUT", body=sub_payload)
    assert sub_status in (200, 201), f"PUT Subscription returned {sub_status}: {sub_body}"
finally:
    for path in (f"Subscription/{test_sub_id}", f"Patient/{test_patient_id}"):
        try:
            http_request(f"{shr_base}/{path}", method="DELETE")
        except urllib.error.HTTPError:
            pass

# 3. Stock OpenELIS HTTPS UI + Tomcat + internal private sidecar & SHR reachability
oe_ui_status, _ = http_request(openelis_ui_url, context=insecure_ssl)
assert oe_ui_status == 200, f"OpenELIS UI returned {oe_ui_status}"
oe_app_status, _ = http_request(openelis_app_url, context=insecure_ssl)
assert oe_app_status in (200, 302), f"OpenELIS app returned {oe_app_status}"

oe_shr_status = subprocess.check_output(
    [
        *compose,
        "exec",
        "-T",
        "oe.openelis.org",
        "curl",
        "-fsS",
        "-o",
        "/dev/null",
        "-w",
        "%{http_code}",
        "http://shr-hapi:8080/fhir/metadata",
    ],
    text=True,
).strip()
assert oe_shr_status == "200", f"OpenELIS -> shr-hapi returned {oe_shr_status}"

oe_sidecar_status = subprocess.check_output(
    [
        *compose,
        "exec",
        "-T",
        "-e",
        f"KEYSTORE_PW={keystore_pw}",
        "oe.openelis.org",
        "sh",
        "-ec",
        (
            "openssl pkcs12 -legacy -in /etc/openelis-global/client_facing_keystore "
            "-out /tmp/oe-sidecar-client.pem -nodes -passin env:KEYSTORE_PW >/dev/null 2>&1 "
            "&& trap 'rm -f /tmp/oe-sidecar-client.pem' EXIT "
            "&& curl -kfsS --cert /tmp/oe-sidecar-client.pem -o /dev/null -w '%{http_code}' "
            "https://fhir.openelis.org:8443/fhir/metadata"
        ),
    ],
    text=True,
).strip()
assert oe_sidecar_status == "200", f"OpenELIS -> private fhir.openelis.org returned {oe_sidecar_status}"

# 4. Shared Med Agent Hub: reaches shr-hapi & OpenMRS backend, CANNOT resolve private fhir.openelis.org
hub_health_status, _ = http_request(f"{hub_base}/health")
assert hub_health_status == 200, f"Hub health returned {hub_health_status}"

hub_probe_raw = subprocess.check_output(
    [
        *compose,
        "exec",
        "-T",
        "med-agent-hub",
        "python",
        "-c",
        (
            "import json, socket, urllib.request\n"
            "res = {}\n"
            "with urllib.request.urlopen('http://shr-hapi:8080/fhir/metadata', timeout=10) as r:\n"
            "    res['shr_status'] = r.status\n"
            "with urllib.request.urlopen('http://backend:8080/openmrs', timeout=10) as r:\n"
            "    res['openmrs_status'] = r.status\n"
            "try:\n"
            "    socket.getaddrinfo('fhir.openelis.org', 8443)\n"
            "    res['sidecar_dns_blocked'] = False\n"
            "except socket.gaierror:\n"
            "    res['sidecar_dns_blocked'] = True\n"
            "print(json.dumps(res))\n"
        ),
    ],
    text=True,
).strip()
hub_probe = json.loads(hub_probe_raw)
assert hub_probe["shr_status"] == 200, hub_probe
assert hub_probe["openmrs_status"] in (200, 302), hub_probe
assert hub_probe["sidecar_dns_blocked"] is True, f"med-agent-hub unexpectedly resolved private fhir.openelis.org: {hub_probe}"

# 5. OpenMRS proxy & FHIR2
omrs_proxy_status, _ = http_request(f"{openmrs_base}/__proxy_health")
assert omrs_proxy_status == 200, f"OpenMRS proxy health returned {omrs_proxy_status}"
try:
    omrs_fhir_status, _ = http_request(f"{openmrs_base}/openmrs/ws/fhir2/R4/metadata", timeout=30)
except urllib.error.HTTPError as exc:
    omrs_fhir_status = exc.code
assert omrs_fhir_status == 200, f"OpenMRS FHIR2 metadata returned {omrs_fhir_status}"

receipt = {
    "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "result": "pass",
    "running_services": service_names,
    "leaked_profile_services": leaked,
    "non_loopback_ports": non_loopback,
    "shr": {
        "fhir_version": meta.get("fhirVersion"),
        "software": meta.get("software", {}),
        "patient_summary_op": "summary" in patient_ops,
        "cr_ops_found": cr_ops_found,
        "subscription_resource": "Subscription" in resource_types,
        "client_id_any_put_status": p_status,
        "ips_summary_bundle_type": s_json.get("type"),
        "ips_summary_first_entry": first_type,
        "resthook_subscription_put_status": sub_status,
    },
    "openelis": {
        "ui_status": oe_ui_status,
        "app_status": oe_app_status,
        "shr_internal_status": int(oe_shr_status),
        "private_sidecar_mtls_status": int(oe_sidecar_status),
    },
    "med_agent_hub": {
        "health_status": hub_health_status,
        **hub_probe,
    },
    "openmrs": {
        "proxy_health_status": omrs_proxy_status,
        "fhir2_metadata_status": omrs_fhir_status,
    },
}
receipt_path.parent.mkdir(parents=True, exist_ok=True)
receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(json.dumps(receipt, indent=2))
print(f"OK: clinical sandbox smoke passed (receipt: {receipt_path})")
PY
    ;;
esac
