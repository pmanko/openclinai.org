# Clinical sandbox Checkpoint 1 verification: dedicated Central HAPI v8 SHR and lean compose topology

**Date:** 2026-12-20 ·
**Branch / PR:** `s1/sandbox-shr-compose` (`pmanko/openclinai.org#86`) ·
**Spec:** [../../environments/README.md](../../environments/README.md) (consolidated from `clinical-sandbox.md`) ·
**Result:** pass

## Scope verified

Checkpoint 1 of the integrated clinical sandbox:

1. Isolated `compose/clinical-sandbox.yml` launching OpenMRS 3 + QueryStore, stock OpenELIS Global 2 (with private `fhir.openelis.org` sidecar and `clinlims` database restricted to `openelis-internal`), a dedicated `hapiproject/hapi:v8.0.0` Consolidated SHR (`shr-hapi` + `shr-db`), and one shared `med-agent-hub`.
2. Central SHR capabilities: `client_id_strategy: ANY`, HL7 IPS (`$summary`), Clinical Reasoning / CQL (`cr`), and REST-hook `Subscription`s.
3. OpenELIS isolation: `org.openelisglobal.fhirstore.uri` preserved at `https://fhir.openelis.org:8443/fhir/` while `remote.source.uri` and `fhir.subscriber` point at `http://shr-hapi:8080/fhir/`.
4. Profile gating: heavy analytics services behind `--profile analytics` and `wahs-ips` behind `--profile ips`, with every host port bound strictly to `127.0.0.1`.

## Pinned key images

| Service | Pinned image digest |
| --- | --- |
| `shr-hapi` | `hapiproject/hapi:v8.0.0@sha256:bf6ecbb4492361ae258a2bde6d4daf4c505b1a98e0925745aa0689e95b2d157e` |
| `shr-db` | `postgres:16.9-alpine3.22@sha256:7c688148e5e156d0e86df7ba8ae5a05a2386aaec1e2ad8e6d11bdf10504b1fb7` |
| `oe.openelis.org` | `itechuw/openelis-global-2@sha256:b69b2cb7f75642f6be97896ad368767ac5c6383d718a3189be0580eeb2b5171e` |
| `fhir.openelis.org` | `itechuw/openelis-global-2-fhir@sha256:d224b8dec7f3bfa5d176b1409e9d4d24025356a82069eaa5adbd3cf966411b95` |
| `openelis-proxy` | `itechuw/openelis-global-2-proxy:3.3.0@sha256:1cdb0a5aa8529c6ddb88ff5fe634c3ca206c9599deb7a0a4decb8d1d6d33185a` |
| `proxy` (OpenMRS) | `caddy:2.8-alpine@sha256:af32e97399febea808609119bb21544d0265c58a02836576e32a2d082c262c17` |

## Commands and results

### Offline and CI checks

- ShellCheck (`koalaman/shellcheck:v0.11.0`): pass on `scripts/clinical-sandbox.sh`.
- `python3 -m unittest discover -s tests -v`: 19/19 passed.
- `pytest tests/operations/test_clinical_sandbox.py tests/operations/test_product_compose.py`: 12/12 passed.
- `python3 scripts/check_workspace.py`: pass.
- GitHub Actions on PR `#86` commit `c600090`: `operations/operational-tests` (pass), `operations/openmrs-integration-source` (pass), `Workspace/workspace` push & PR (pass).

### Live Docker bring-up and smoke

Commands:

```bash
make sandbox-up
make sandbox-smoke
```

Smoke receipt (`artifacts/clinical-sandbox/m1-smoke.json`, `2026-12-21T02:56:24.753353Z`):

- **Runtime footprint:** 14 running services (`backend`, `db`, `db.openelis.org`, `elasticsearch`, `fhir.openelis.org`, `frontend`, `frontend.openelis.org`, `gateway`, `med-agent-hub`, `oe.openelis.org`, `openelis-proxy`, `proxy`, `shr-db`, `shr-hapi`), plus one-shot `openelis-certs` exited `0`. Zero leaked profile services (`[]`). Zero non-loopback published ports (`[]`).
- **Opt-in profiles:** `docker compose --profile analytics --profile ips config --quiet` passed.
- **Central HAPI FHIR v8 SHR (`http://127.0.0.1:8090/fhir`):**
  - `fhirVersion`: `4.0.1`, `HAPI FHIR Server 8.0.0`.
  - `Patient/$summary` advertised and verified live (`Bundle` type `document`, first entry `Composition`).
  - Clinical Reasoning / CQL operations advertised: `apply`, `care-gaps`, `data-requirements`, `evaluate`, `evaluate-measure`, `package`.
  - `Subscription` resource advertised and `rest-hook` `Subscription` `PUT` returned `201` (with `SubscriptionSubmitInterceptorLoader` and `subscription-matching` registered in server logs).
  - Client-assigned ID `PUT /fhir/Patient/sandbox-smoke-uuidv5-check` returned `201` (confirming `client_id_strategy: ANY`); smoke resources deleted afterward.
- **Stock OpenELIS isolation (`https://127.0.0.1:28443/`, `https://127.0.0.1:28445/OpenELIS-Global/`):**
  - In-container `/run/secrets/common.properties` verified by `scripts/sandbox_openelis_properties.py --verify -`: `org.openelisglobal.fhirstore.uri` stayed `https://fhir.openelis.org:8443/fhir/`, `remote.source.uri` and `fhir.subscriber` set to `http://shr-hapi:8080/fhir/`, `updateStatus=true`, `allowHTTP=true`.
  - UI HTTP `200`, app HTTP `200`, `oe.openelis.org -> http://shr-hapi:8080/fhir/metadata` HTTP `200`, `oe.openelis.org -> https://fhir.openelis.org:8443/fhir/metadata` (PKCS#12 mTLS) HTTP `200`.
  - `shr-hapi` access logs confirmed live OpenELIS (`HAPI-FHIR/7.0.2`) startup traffic: `metadata`, `update Organization/edcd4bb6-0d0f-4cec-9330-0e25232bf890`, and `search-type DiagnosticReport`.
  - `fhir.openelis.org` logs confirmed concurrent private sidecar polling (`Patient`, `ServiceRequest`, `DiagnosticReport`, `Observation`, `Specimen`, `Practitioner`, `Encounter`) on `openelis-internal`.
- **Shared Med Agent Hub (`http://127.0.0.1:18081/health`) and OpenMRS (`http://127.0.0.1:8088`):**
  - Hub `/health` HTTP `200`, `hub -> shr-hapi` HTTP `200`, `hub -> backend:8080/openmrs` HTTP `200`.
  - DNS lookup of `fhir.openelis.org` from `med-agent-hub` failed with `socket.gaierror` (`sidecar_dns_blocked: true`), confirming network-level isolation of OpenELIS's private FHIR mirror.
  - OpenMRS Caddy `/__proxy_health` HTTP `200` and `/openmrs/ws/fhir2/R4/metadata` HTTP `200`.

### Notes

- First-boot initialization of stock OpenELIS (`linux/amd64` emulation on Apple Silicon) took ~10 minutes total including image pulls and Tomcat warm-up; subsequent pre-baked baseline boots (`Checkpoint 3`) avoid cold initialization.
- Temporary sandbox containers and volumes were removed via `SANDBOX_PURGE=1 ./scripts/clinical-sandbox.sh down` after recording the receipt. Pre-existing host stacks (`harness-*`, `oe2-multiple-bridges-*`, `csim-client-*`, `emr-3-ai-hub-*`) remained running untouched.
