# Clinical sandbox Checkpoint 4 review: live clinic-SHR-lab exchange and Hub workflow loops

- **Date:** 2026-12-21
- **Spec:** [../../environments/README.md](../../environments/README.md) (consolidated from `clinical-sandbox.md`)
- **Umbrella PR:** `pmanko/openclinai.org#89`
- **Hub PR:** `pmanko/med-agent-hub#76` (`337823b8bc850925db89b42c35b721ff6dac20fa`)
- **Baseline Image:** `ghcr.io/pmanko/sandbox-baseline@sha256:003e7aea3da965cbed131a87fbaf22c7b44b0e69025c6ad1e495e8b445882276`

## Summary

Checkpoint 4 connects OpenMRS 3, stock OpenELIS Global 2, Central HAPI FHIR v8, and the shared `med-agent-hub` across all three workflow loops without forking either clinical application or exposing OpenELIS's private `fhir.openelis.org` sidecar. All three loops passed live end-to-end verification against the restored 5,404-patient `v0.2.0` baseline using local `gemma-e4b` on `llama-router` and `MedLog-system` ClickHouse.

## What changed

1. **Hub Central SHR source and subscription receiver:** `pmanko/med-agent-hub#76` added `ShrFhirClient` and `ShrFhirSource` (`priority = 50`, below `QueryStoreSource` at `100`) to read FHIR `Task` status, IPS `Patient/$summary` bundles, and WHO SMART `L3` CQL `PlanDefinition/$apply` outputs from `SHR_FHIR_BASE_URL`. It also added `/v1/fhir/subscriptions/lab-triage` (`POST` and typed `PUT`/`POST`), `/v1/fhir/alerts`, and correlated `MedLog v0.1` `TurnTrace` emission to `trace.jsonl` and `MedLogHttpSink`.
2. **WHO SMART HIV `L3` CQL bundle:** [../../environments/clinical-sandbox/fhir/who-smart-hiv-viral-load-l3.json](../../environments/clinical-sandbox/fhir/who-smart-hiv-viral-load-l3.json) packages `Library/WHOSMARTHIVViralLoadL3` (`0.2.0`) and `PlanDefinition/who-smart-hiv-viral-load-l3` evaluating unsuppressed viral load at or above 1,000 copies/mL, low-level viremia between 200 and 999 copies/mL, and active pending laboratory `Task` resources.
3. **Central SHR CQL and OpenELIS subscriber configuration:** [../../compose/clinical-sandbox.yml](../../compose/clinical-sandbox.yml) sets `hapi.fhir.cr.cql.data.search_parameter_mode: AUTO` and `hapi.fhir.cr.cql.data.profile_mode: "OFF"` on `shr-hapi` so CQL retrieves match base R4 resources without requiring explicit `_profile` tags, and probes TCP loopback in Postgres `pg_isready` healthchecks. [../../scripts/sandbox_openelis_properties.py](../../scripts/sandbox_openelis_properties.py) sets `org.openelisglobal.fhir.subscriber.backup.interval=1` while keeping `org.openelisglobal.fhirstore.uri` on `https://fhir.openelis.org:8443/fhir/`.
4. **Live workflow verifier:** [../../scripts/sandbox-workflows-smoke.py](../../scripts/sandbox-workflows-smoke.py) (`make sandbox-workflows-smoke`) configures ChartSearchAI, loads the CQL bundle and REST-hook `Subscription/sandbox-lab-triage`, and verifies Loops A, B, and C end to end.

## End-to-end verification results

| Check | Target | Observed Result |
| --- | --- | --- |
| Private sidecar isolation | `med-agent-hub` DNS lookup of `fhir.openelis.org` | Blocked (`gaierror`), `shr-hapi` and `backend` `200` |
| Loop A1 · Clinic notes | Patient `65db54ff-230f-5e0b-9db6-6493aced64b6` | `CIEL:162169` visit note retrieved via `QueryStore`, resolved citation, 17.98 s |
| Loop A2 · Lab-lag abstention | Patient `dd557c29-1691-11df-97a5-7038c432aabf` | Reported specimen awaiting reference lab results, zero leak of withheld value `107854`, 10.46 s |
| Loop B1 · CQL & pending `Task` | Patient `dd66d82f-1691-11df-97a5-7038c432aabf` | `PlanDefinition/$apply` emitted 2 recommendations; Hub cited `QueryStore` VL `40635` and SHR `Task` |
| Loop B2 · IPS transfer-in | Patient `dd66e09a-1691-11df-97a5-7038c432aabf` | `Patient/$summary` returned 27 entries including 2 outside-facility baseline observations |
| Loop C · Lab release & triage | Accession `M4VL97879006` on `dd66d82f-1691-11df-97a5-7038c432aabf` | OpenELIS release of `18500` copies/mL exported to `shr-hapi`, delivered via REST-hook, screened in 0.433 ms |
| Loop C · `MedLog v0.1` correlation | Run `6a2e6b3f-5957-486e-a56f-3ec0ed929340` | Verified in `trace.jsonl` and ClickHouse `medlog.medlog_events` across all 3 event types |

### Loop details

- **Loop A (`ChartSearchAI` → `med-agent-hub` → OpenMRS `QueryStore`):** Streaming chat turns over `/ws/rest/v1/chartsearchai/chat/stream` (`provider="hub"`, `profile="gemma-e4b"`) cited `CIEL:162169` encounter notes on `65db54ff-230f-5e0b-9db6-6493aced64b6` and reported the open `IN_PROGRESS` viral load order on `dd557c29-1691-11df-97a5-7038c432aabf` without leaking the unreturned OpenELIS result (`SBX000000125`, `107854` copies/mL). Because `ShrFhirSource` sits at priority `50` below `QueryStoreSource` (`100`), default EMR turns preserve local clinic blind spots.
- **Loop B (`med-agent-hub` → `QueryStore` + Central HAPI v8):** `PlanDefinition/who-smart-hiv-viral-load-l3/$apply` on `dd66d82f-1691-11df-97a5-7038c432aabf` returned a `CarePlan` containing `unsuppressed-vl-eac` and `pending-lab-task`. Combined `sources: ["querystore", "shr"]` synthesis cited both the historical local viral load (`40635` copies/mL) and the active pending regional lab `Task` (`e28826ed-2682-5515-83c5-7e8ca3e269c9`) with `MedLog v0.1` run `d12ec8dd-b11b-4475-8427-09e34d726e0b`. On transfer-in chart `dd66e09a-1691-11df-97a5-7038c432aabf`, `ShrFhirSource` reconciled two `Outside Referring CCC Facility` baseline observations from `Patient/$summary` alongside one pending `Task`.
- **Loop C (OpenELIS release → `fhir.subscriber` → `shr-hapi` → REST-hook `Subscription` → `med-agent-hub` → `MedLog v0.1`):** Entering and validating `18500` copies/mL on analysis `27077` (`M4VL97879006`) through OpenELIS `/rest/results-entry/analysis/27077/result` and `/rest/AccessionValidation/analysis/27077/release` persisted `Observation/c78743f7-365f-4f81-be72-fdb07e94eeb9` (`status="final"`) into `fhir.openelis.org`, exported it to `shr-hapi` via `/OpenELIS-Global/dataexport/fhir`, and triggered `Subscription/sandbox-lab-triage`. `med-agent-hub` classified `virologic_failure_suspect` (`severity="high"`) in `0.433 ms`, persisted alert `2721cdd9-303b-40e0-b78e-1d0afce106f8`, and wrote `MedLog v0.1` run `6a2e6b3f-5957-486e-a56f-3ec0ed929340` (`traceparent` `00-2939ab350f1f4bd8be75be3e8520d9b7-112b272a4b774ffd-01`) to `trace.jsonl` and ClickHouse (`inference-start`, `internal-artifact`, `human-output`).
