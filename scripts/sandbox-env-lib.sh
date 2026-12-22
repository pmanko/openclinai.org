#!/usr/bin/env bash
# scripts/sandbox-env-lib.sh
# Shared configuration loader for the Integrated Clinical Sandbox.
# Precedence (highest to lowest):
#   1. Process environment variables explicitly set by the caller
#   2. Optional local override file (.env.sandbox, gitignored)
#   3. Generated runtime secrets (artifacts/clinical-sandbox/sandbox.env)
#   4. Tracked canonical defaults (environments/clinical-sandbox/defaults.env)

load_env_file_defaults() {
  local file="$1" line key val
  [[ -f "${file}" ]] || return 0
  while IFS= read -r line || [[ -n "${line}" ]]; do
    line="${line#"${line%%[![:space:]]*}"}"
    [[ -z "${line}" || "${line}" == \#* || "${line}" != *=* ]] && continue
    key="${line%%=*}"
    val="${line#*=}"
    key="${key%"${key##*[![:space:]]}"}"
    [[ "${key}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    if [[ "${val}" == \"*\" && "${val}" == *\" && ${#val} -ge 2 ]]; then
      val="${val:1:${#val}-2}"
    elif [[ "${val}" == \'*\' && "${val}" == *\' && ${#val} -ge 2 ]]; then
      val="${val:1:${#val}-2}"
    fi
    if [[ -z "${!key+x}" ]]; then
      export "${key}=${val}"
    fi
  done < "${file}"
}

load_sandbox_env() {
  local root="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
  local local_override="${SANDBOX_LOCAL_OVERRIDE_FILE:-${root}/.env.sandbox}"
  local runtime_env="${SANDBOX_ENV_FILE:-${root}/artifacts/clinical-sandbox/sandbox.env}"
  local defaults_env="${SANDBOX_DEFAULTS_FILE:-${root}/environments/clinical-sandbox/defaults.env}"

  load_env_file_defaults "${local_override}"
  load_env_file_defaults "${runtime_env}"
  load_env_file_defaults "${defaults_env}"
}
