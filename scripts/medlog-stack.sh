#!/usr/bin/env bash
# scripts/medlog-stack.sh
# Manage a pinned local MedLog-system stack (event-receiver, medlog-otelcol, ClickHouse, HyperDX)
# on non-colliding loopback ports alongside OpenClinAI stacks.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

MEDLOG_DIR="${MEDLOG_DIR:-${ROOT}/artifacts/medlog-system}"
MEDLOG_PROJECT="${MEDLOG_COMPOSE_PROJECT:-openclinai-medlog}"

MEDLOG_SYSTEM_REPO="https://github.com/mims-harvard/MedLog-system.git"
MEDLOG_SYSTEM_SHA="ece10656b0a23de4a06caf6d774a9da0c3990c92"
MEDLOG_SPEC_REPO="https://github.com/mims-harvard/medlog-spec.git"
MEDLOG_SPEC_SHA="714b0705e947dd162db747de9314b18806ce831e"
CLICKSTACK_REPO="https://github.com/ClickHouse/ClickStack.git"
CLICKSTACK_SHA="7327754616c811bd01d0407a2430c9ad39fc047c"

# Non-colliding loopback ports (avoiding macOS AirPlay :5000 and OpenMRS :8080/:8000).
export MEDLOG_RECEIVER_PORT="${MEDLOG_RECEIVER_PORT:-15000}"
export HDX_DEV_CH_HTTP_PORT="${HDX_DEV_CH_HTTP_PORT:-18123}"
export HDX_DEV_CH_NATIVE_PORT="${HDX_DEV_CH_NATIVE_PORT:-19000}"
export HYPERDX_APP_PORT="${HYPERDX_APP_PORT:-18080}"
export HYPERDX_API_PORT="${HYPERDX_API_PORT:-18000}"
export HYPERDX_OPAMP_PORT="${HYPERDX_OPAMP_PORT:-14320}"
export HYPERDX_APP_URL="${HYPERDX_APP_URL:-http://127.0.0.1}"
export MEDLOG_API_KEY="${MEDLOG_API_KEY:-openclinai-medlog-local-dev}"

sync_pinned_repo() {
  local repo_url="$1"
  local target_dir="$2"
  local target_sha="$3"

  if [[ ! -d "${target_dir}/.git" && ! -f "${target_dir}/.git" ]]; then
    mkdir -p "$(dirname "${target_dir}")"
    git -c url."https://github.com/".insteadOf="git@github.com:" clone --no-checkout "${repo_url}" "${target_dir}"
  fi
  local current_sha=""
  current_sha="$(git -C "${target_dir}" rev-parse HEAD 2>/dev/null || true)"
  if [[ "${current_sha}" != "${target_sha}" ]]; then
    git -c url."https://github.com/".insteadOf="git@github.com:" -C "${target_dir}" fetch --quiet origin
  fi
  git -C "${target_dir}" checkout --quiet --detach --force "${target_sha}"
}

ensure_sources() {
  sync_pinned_repo "${MEDLOG_SYSTEM_REPO}" "${MEDLOG_DIR}" "${MEDLOG_SYSTEM_SHA}"
  sync_pinned_repo "${MEDLOG_SPEC_REPO}" "${MEDLOG_DIR}/spec" "${MEDLOG_SPEC_SHA}"
  sync_pinned_repo "${CLICKSTACK_REPO}" "${MEDLOG_DIR}/ClickStack" "${CLICKSTACK_SHA}"
}

compose_cmd() {
  docker compose \
    -p "${MEDLOG_PROJECT}" \
    --env-file "${MEDLOG_DIR}/ClickStack/.env" \
    -f "${MEDLOG_DIR}/ClickStack/docker-compose.yml" \
    -f "${MEDLOG_DIR}/docker-compose.yml" \
    -f "${ROOT}/compose/medlog.override.yml" \
    "$@"
}

wait_for_stack() {
  local ready=0
  for _ in $(seq 1 90); do
    local ch_ok=""
    ch_ok="$(curl -fsS --get \
      --data-urlencode "query=SELECT count() FROM system.tables WHERE database='medlog' AND name='medlog_events'" \
      "http://127.0.0.1:${HDX_DEV_CH_HTTP_PORT}/" 2>/dev/null || true)"
    local rec_code=""
    rec_code="$(curl -s -o /dev/null -w '%{http_code}' \
      -H "X-API-Key: ${MEDLOG_API_KEY}" \
      "http://127.0.0.1:${MEDLOG_RECEIVER_PORT}/docs" 2>/dev/null || true)"
    if [[ "${ch_ok}" == "1" && "${rec_code}" == "200" ]]; then
      ready=1
      break
    fi
    sleep 2
  done
  if [[ "${ready}" != "1" ]]; then
    echo "ERROR: MedLog-system stack did not become ready within 180s" >&2
    compose_cmd ps >&2 || true
    compose_cmd logs --tail=60 event-receiver medlog-otelcol ch-ddl-init >&2 || true
    exit 1
  fi
}

cmd="${1:-}"
case "${cmd}" in
  up)
    ensure_sources
    compose_cmd up -d --build
    wait_for_stack
    echo "MedLog-system ready:"
    echo "  event-receiver:   http://127.0.0.1:${MEDLOG_RECEIVER_PORT}"
    echo "  ClickHouse HTTP:  http://127.0.0.1:${HDX_DEV_CH_HTTP_PORT}"
    echo "  HyperDX UI:       http://127.0.0.1:${HYPERDX_APP_PORT}"
    ;;
  down)
    if [[ ! -d "${MEDLOG_DIR}/ClickStack" ]]; then
      echo "MedLog-system staging directory not present (${MEDLOG_DIR}); nothing to stop."
      exit 0
    fi
    if [[ "${MEDLOG_PURGE:-0}" == "1" ]]; then
      compose_cmd down -v
    else
      compose_cmd down
    fi
    ;;
  status)
    ensure_sources
    compose_cmd ps
    echo ""
    echo "ClickHouse medlog.medlog_events counts:"
    curl -fsS --get \
      --data-urlencode "query=SELECT EventType, count() AS events, uniqExact(RunId) AS runs FROM medlog.medlog_events GROUP BY EventType ORDER BY EventType FORMAT PrettyCompact" \
      "http://127.0.0.1:${HDX_DEV_CH_HTTP_PORT}/" || true
    ;;
  smoke)
    ensure_sources
    wait_for_stack
    python3 - <<'PY'
import json
import os
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

medlog_dir = Path(os.environ.get("MEDLOG_DIR", "artifacts/medlog-system"))
receiver_port = os.environ["MEDLOG_RECEIVER_PORT"]
ch_port = os.environ["HDX_DEV_CH_HTTP_PORT"]
api_key = os.environ["MEDLOG_API_KEY"]

example = json.loads((medlog_dir / "docs/examples/semantic-inference.json").read_text(encoding="utf-8"))
run_id = str(uuid.uuid4())
event_id = str(uuid.uuid4())
now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
example["event_id"] = event_id
example["run_id"] = run_id
example["timestamp"] = now_iso
example.setdefault("semantic_context", {}).setdefault("lineage", {})["run_id"] = str(uuid.uuid4())

req = urllib.request.Request(
    f"http://127.0.0.1:{receiver_port}/event/inference-start",
    data=json.dumps(example).encode("utf-8"),
    headers={"Content-Type": "application/json", "X-API-Key": api_key},
    method="POST",
)
with urllib.request.urlopen(req, timeout=10) as resp:
    assert resp.status == 201, f"Expected HTTP 201, got {resp.status}"
    body = json.loads(resp.read().decode("utf-8"))
print(f"Smoke POST /event/inference-start -> 201 (event_id={body.get('event_id')}, run_id={run_id})")

q = urllib.parse.urlencode({"query": f"SELECT count() FROM medlog.medlog_events WHERE RunId = '{run_id}'"})
ch_url = f"http://127.0.0.1:{ch_port}/?{q}"
for attempt in range(25):
    try:
        with urllib.request.urlopen(ch_url, timeout=5) as resp:
            cnt = int(resp.read().decode("utf-8").strip() or "0")
            if cnt >= 1:
                print(f"ClickHouse verified: {cnt} row(s) in medlog.medlog_events for RunId={run_id} (after {attempt}s)")
                raise SystemExit(0)
    except Exception:
        pass
    time.sleep(1)

raise SystemExit(f"Timed out waiting for ClickHouse flush of RunId={run_id}")
PY
    ;;
  *)
    echo "usage: $(basename "$0") {up|down|status|smoke}" >&2
    exit 2
    ;;
esac
