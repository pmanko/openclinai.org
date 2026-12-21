# Clinical sandbox Checkpoint 5 verification: opt-in profiles, setup guide, and acceptance

- **Date:** 2026-12-21
- **Spec:** [../../environments/README.md](../../environments/README.md) (consolidated from `clinical-sandbox.md`)
- **Branch / PR:** `s1/sandbox-acceptance` (`pmanko/openclinai.org#90`)
- **Baseline Image:** `ghcr.io/pmanko/sandbox-baseline@sha256:003e7aea3da965cbed131a87fbaf22c7b44b0e69025c6ad1e495e8b445882276`

## Summary

Checkpoint 5 completes the integrated clinical sandbox by verifying both opt-in overlays (`--profile ips` and `--profile analytics`) against the dedicated Central HAPI FHIR v8 SHR (`shr-hapi`, `:8090`), confirming zero regression on the default 14-service lean startup, and documenting commands, ports, runtime credentials, and verification smokes in [../../environments/README.md](../../environments/README.md).

## What changed

1. **Opt-in overlay wiring in [../../compose/clinical-sandbox.yml](../../compose/clinical-sandbox.yml):**
   - Enabled loopback-safe CORS on `shr-hapi` (`hapi.fhir.cors.allow_credentials: "false"`, `hapi.fhir.cors.allowed_origin: "*"`) so the browser-based WAHS IPS viewer can fetch `Patient/$summary`.
   - Overrode `FHIRDATA_FHIRSERVERURL` to `http://shr-hapi:8080/fhir` and exposed `FHIRDATA_RESOURCELIST` (`SANDBOX_DATA_PIPES_RESOURCES`) on `fhir-data-pipes` while keeping `../targets/catalyst/analytics/config` mounted read-only.
   - Added explicit local tags (`clinical-sandbox-catalyst-gateway:dev` and `clinical-sandbox-catalyst-ui:dev`) so startup can inspect and build missing analytics images cleanly.
   - Configured `wahs-ips` with `VITE_INSTANCE_ID: "WAHealthSummary"`, `VITE_SYSTEM_URL`, `VITE_VIEWER_BASE`, `VITE_SHOW_VIEWER_DEMO`, and a startup healthcheck sized for `prod-dynamic` builds.
2. **Lifecycle and bootstrap helpers in [../../scripts/clinical-sandbox.sh](../../scripts/clinical-sandbox.sh):**
   - Added `has_profile`, conditional analytics image builds inside `ensure_sandbox_images`, and `ensure_analytics_warehouse_db` to create the `openelis` Hive database in Spark ThriftServer before `fhir-data-pipes` starts.
   - Updated `down` to include `analytics` and `ips` profiles when none are specified so `make sandbox-down` removes opt-in containers cleanly.
   - Added `profiles-smoke` (`make sandbox-profiles-smoke`) and profile-aware endpoint output in `print_endpoints`.
3. **Profile verifier and docs:**
   - Added [../../scripts/sandbox-profiles-smoke.py](../../scripts/sandbox-profiles-smoke.py) verifying loopback-only binding, `openelis-internal` DNS isolation, IPS `$summary` CORS, `fhir-data-pipes` sync into Spark, Superset health, Catalyst Gateway readiness, and Catalyst UI proxying.
   - Added the Integrated Clinical Sandbox guide to [../../environments/README.md](../../environments/README.md).
   - Added unit coverage for profile wiring, CORS, `VITE_INSTANCE_ID`, and smoke script syntax in [../../tests/operations/test_clinical_sandbox.py](../../tests/operations/test_clinical_sandbox.py).

## Live verification results

| Mode / Check | Observed Result |
| --- | --- |
| Default lean boot (`make sandbox-up`) | Restored `516,038` QueryStore docs, `27,075` OpenELIS samples, `5,404` SHR patients; `0` documents re-embedded |
| Default lean smoke (`make sandbox-smoke`) | Pass: `14` core services, `0` leaked profile services, `0` non-loopback ports, `sidecar_dns_blocked: true` |
| `--profile ips` (`m5-ips-smoke.json`) | Pass: `wahs-ips` healthy on `:14000`, `/ips` HTTP `200`, `http://127.0.0.1:8090/fhir` verified via `vite_build_inline` |
| `--profile ips` CORS & `$summary` | `Patient/dd66e09a-1691-11df-97a5-7038c432aabf/$summary` HTTP `200`, `27` entries, `Access-Control-Allow-Origin: http://127.0.0.1:14000` |
| `--profile ips` sidecar isolation | `wahs-ips` reached `http://shr-hapi:8080/fhir/metadata` (`200`); `fhir.openelis.org` DNS blocked |
| `--profile analytics --profile ips` (`m5-profiles-smoke.json`) | Pass: `21` running services, `2` exited-`0` init containers, `0` non-loopback ports |
| `fhir-data-pipes` → Spark sync | `Patient,ServiceRequest,DiagnosticReport` synced from `http://shr-hapi:8080/fhir` in `15.03 s`; `fhir.openelis.org` DNS blocked |
| Spark views & row parity | `6` views registered (`diagnostic_report_flat`, `diagnosticreport`, `patient`, `patient_flat`, `service_request_flat`, `servicerequest`); `32,495` flattened rows and `5,404` distinct IDs in `openelis.patient_flat` |
| Superset | `/health` HTTP `200`; `superset-init` exited `0` |
| Catalyst Gateway | `/health` HTTP `200`; `catalyst`, `hub`, `analytics` (`openelis`/`spark`), `execution`, and `workbench` all `ready: true` (`modelRouter` and `queryProfile` reported `false` without host `llama-router`) |
| Catalyst UI | `/`, `/health`, and proxied `/v1/catalyst/query-options` all HTTP `200` |
| Hardened verifier (`--skip-data-pipes-run`) | Pass (`m5-profiles-smoke-verify.json`) asserting all non-LLM Catalyst Gateway readiness checks |
| Profile-inclusive teardown | `SANDBOX_PURGE=1 ./scripts/clinical-sandbox.sh down` with no `--profile` flags left `0` `clinical-sandbox*` containers |

## Live-verification fixes folded into PR `#90`

1. **`ghcr.io/uwcirg/shl-ips:main` runtime target:** The pinned image uses the `prod-dynamic` target, which runs `npm run build && npm run start` on container boot, omits `/window.env.js`, and requires an existing `config_<ID>.ts` file. Updated `VITE_INSTANCE_ID` from `ClinicalSandboxIPS` to `WAHealthSummary`, raised healthcheck `start_period` to `180s` (`retries: 20`), and updated `sandbox-profiles-smoke.py` to check `/opt/app/build/client` when `/window.env.js` returns `404`.
2. **Unnested `openelis.patient_flat` cardinality:** `patient_flat` emits one row per patient identifier (`32,495` rows across `5,404` unique patients). Updated `sandbox-profiles-smoke.py` to assert `count(DISTINCT id) == 5404` and record both counts.
3. **Catalyst Gateway readiness assertion:** Tightened `sandbox-profiles-smoke.py` to require `ready: true` on `catalyst`, `hub`, `analytics`, and `execution` while tolerating `modelRouter: false` when `llama-router` is stopped.

## Cleanup

All temporary sandbox containers, networks, and volumes were removed via `SANDBOX_PURGE=1 ./scripts/clinical-sandbox.sh down` (`95 GiB` free on `/`). Pre-existing host containers (`bridge-*`, `csim-client-*`, `emr-3-ai-hub-*`, `harness-*`, `oe-remote-proof-*`, `oe2-multiple-bridges-*`) remained running untouched.
