# Local Environments

OpenClinAI maintains one default local testbed—the **Integrated Clinical Sandbox** (`make sandbox-up`)—plus an optional **MedLog telemetry stack** (`make medlog-up`) and legacy standalone stacks for isolated component development.

Every local environment runs on loopback (`127.0.0.1`). The Validation Harness runs experiments against whichever stack is running; it does not install or manage containers.

---

## 1. Integrated Clinical Sandbox (Default)

The clinical sandbox runs all 5,404 `datasets-v0.2.0` HIV patients (5,284 upgraded OpenMRS/AMPATH charts + 120 Kenyan Synthea validation charts, 15,722 clinic visit notes) across **OpenMRS 3**, stock **OpenELIS Global 2**, and a dedicated **Central HAPI FHIR v8 Shared Health Record (SHR)**, served by one shared **Med Agent Hub**.

For the architecture overview, see [openclinai.org/architecture/sandbox/](https://openclinai.org/architecture/sandbox/) and the M5 acceptance record ([`specs/reviews/2026-12-21-clinical-sandbox-m5-acceptance.md`](../specs/reviews/2026-12-21-clinical-sandbox-m5-acceptance.md)).

### Quickstart

```sh
make sandbox-up
```

On first boot, `make sandbox-up` pulls the public digest-pinned `ghcr.io/pmanko/sandbox-baseline:v0.2.0` image and restores MariaDB, OpenELIS, the Central SHR, Lucene indexes, and QueryStore ONNX vectors with zero re-embedding. Later starts keep local changes intact.

| Task | Command |
| --- | --- |
| Start or resume default stack | `make sandbox-up` |
| Check container status and URLs | `make sandbox-status` |
| Reset to clean pre-baked baseline | `make sandbox-reset` |
| Stop stack and keep volumes | `make sandbox-down` |
| Stop stack and delete volumes | `SANDBOX_PURGE=1 ./scripts/clinical-sandbox.sh down` |

### Opt-In Profiles

Heavy analytics services and the WAHS IPS viewer stay off by default. Pass one or both profiles to `./scripts/clinical-sandbox.sh up`:

```sh
./scripts/clinical-sandbox.sh up --profile ips
./scripts/clinical-sandbox.sh up --profile analytics
./scripts/clinical-sandbox.sh up --profile ips --profile analytics
```

Set `SANDBOX_DATA_PIPES_RESOURCES=Patient,ServiceRequest,DiagnosticReport` for a 15-second smoke sync instead of scanning all 423,942 `Observation` resources. Running `make sandbox-down` stops both default and opt-in profile containers.

### Loopback Endpoints and Ports

Every published port binds strictly to `127.0.0.1`. OpenELIS's co-resident `fhir.openelis.org` sidecar and `db.openelis.org` stay unpublished on the internal `openelis-internal` Docker network.

| Service | Profile | Endpoint |
| --- | --- | --- |
| OpenMRS 3 UI | default | <http://127.0.0.1:8088/openmrs/spa> |
| OpenMRS FHIR2 R4 | default | <http://127.0.0.1:8088/openmrs/ws/fhir2/R4/> |
| Central HAPI FHIR v8 SHR | default | <http://127.0.0.1:8090/fhir/metadata> |
| OpenELIS 2 UI | default | <https://127.0.0.1:28443/> |
| OpenELIS 2 App | default | <https://127.0.0.1:28445/OpenELIS-Global/> |
| Med Agent Hub | default | <http://127.0.0.1:18081/health> |
| WAHS IPS Viewer | `ips` | <http://127.0.0.1:14000/ips> |
| FHIR Data Pipes | `analytics` | <http://127.0.0.1:18090/actuator/health> |
| Spark ThriftServer | `analytics` | `jdbc:hive2://127.0.0.1:10001/openelis` |
| Superset UI | `analytics` | <http://127.0.0.1:18088/> |
| Catalyst Gateway | `analytics` | <http://127.0.0.1:18000/health> |
| Catalyst UI | `analytics` | <http://127.0.0.1:13000/> |

### Login Accounts and Runtime Credentials

Runtime passwords for OpenELIS, Superset, and sandbox databases are generated on first boot into `artifacts/clinical-sandbox/sandbox.env` with mode `0600`.

| System | Username | Password |
| --- | --- | --- |
| OpenMRS 3 | `admin` | `Admin123` |
| OpenMRS 3 | `eval-doctor`, `eval-clinical-officer`, `eval-nurse`, `eval-pharmacy`, `eval-counsellor`, `eval-records`, `eval-peer` | `Admin123` |
| OpenELIS 2 | `admin` | `OPENELIS_DEFAULT_PW` in `artifacts/clinical-sandbox/sandbox.env` |
| Superset | `admin` | `SUPERSET_ADMIN_PASSWORD` in `artifacts/clinical-sandbox/sandbox.env` |
| Central SHR | none | Loopback-only sandbox endpoint |
| WAHS IPS Viewer | none | Loopback-only sandbox endpoint |

### Patient Launchpad & Verification Smokes

Restoring the baseline writes a static launchpad to `artifacts/clinical-sandbox/sandbox.html`. Open it in a browser to filter all 5,404 patients by clinical pathway, inspect withheld ground-truth facts, and deep-link into OpenMRS, OpenELIS, and the Central SHR.

| Check | Command | Prerequisites |
| --- | --- | --- |
| Core topology, SHR ops, and sidecar isolation | `make sandbox-smoke` | Default stack running |
| Loops A, B, and C AI workflows + MedLog | `make sandbox-workflows-smoke` | Default stack, `llama-router`, and `MedLog` |
| Opt-in `ips` and `analytics` overlays | `make sandbox-profiles-smoke` | Stack running with `--profile ips --profile analytics` |

---

## 2. MedLog Telemetry Stack (Optional)

Run `make medlog-up`, `make medlog-smoke`, `make medlog-status`, and `make medlog-down` to manage a pinned local [`mims-harvard/MedLog-system`](https://github.com/mims-harvard/MedLog-system) audit stack (`event-receiver`, `medlog-otelcol`, ClickHouse `medlog` tables, and HyperDX).

[`compose/medlog.override.yml`](../compose/medlog.override.yml) and [`scripts/medlog-stack.sh`](../scripts/medlog-stack.sh) bind loopback ports:

- `http://127.0.0.1:15000` — MedLog `event-receiver` (`MEDLOG_RECEIVER_PORT`, avoids macOS `:5000`)
- `http://127.0.0.1:18123` — ClickHouse HTTP (`HDX_DEV_CH_HTTP_PORT`, native TCP `19000`)
- `http://127.0.0.1:18080` — HyperDX UI (`HYPERDX_APP_PORT`, API on `18000`)

---

## 3. Port Isolation and Mutual Exclusion

Do not run the Clinical Sandbox at the same time as the legacy standalone stacks, and do not enable `--profile analytics` at the same time as `make medlog-up`:

| Colliding Port | Clinical Sandbox | Other Stack | Rule |
| --- | --- | --- | --- |
| `8088`, `18081` | OpenMRS 3, Med Agent Hub | Legacy `make local-stack-up` | Stop one stack (`make sandbox-down` or `make local-stack-down`) before starting the other |
| `13000`, `18088` | `--profile analytics` (Catalyst UI, Superset) | Legacy `make catalyst-mvp-up` | Run one analytics stack at a time |
| `18000` | `--profile analytics` (Catalyst Gateway) | `make medlog-up` (HyperDX API) | Run `make medlog-up` alongside the default lean sandbox (Loops A–C), not with `--profile analytics` |

---

## 4. Model Router (`llama-router`)

Local stacks share the host `llama-server` model router on port `8077` (`make llama-router-up`).

Download [`gemma-4-12b-it-Q8_0.gguf`](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF/resolve/fc034cfff751157913579611efad8462ac1be606/gemma-4-12b-it-Q8_0.gguf) (`SHA-256: f20e7ff1be28c283eeeb18fc895733791c56a5851d5cd3fe9691b7f7d12afa72`) and save it as `~/.cache/llama-router-models/gemma-4-12b.gguf` (or set `LLAMA_MODEL_DIR` in an ignored `.env.chartsearch` file). Additional comparison models are pinned in `scripts/llama-router.models.tsv`.

---

## 5. Legacy Standalone Stacks (Component Development)

For isolated module-pin development outside the integrated sandbox (building local OpenMRS `chartsearchai` / `querystore` / ESM source checkouts or standalone Catalyst MVP):

Prerequisites: Docker with Compose, Java 21+ with Maven, Python 3.11+, Node.js 18+, Yarn 4, and `llama-server` on `PATH`.

| Mode | First Setup / Reset | Later Starts | Stop | Smoke |
| --- | --- | --- | --- | --- |
| ChartSearchAI (OpenMRS-only HIV baseline) | `make chartsearch-research-setup` | `make local-stack-up` | `make local-stack-down` | `make chartsearch-smoke` |
| Catalyst alone (OpenELIS 3.3.0 + Hub `:18082`) | `make catalyst-mvp-external` | `make catalyst-mvp-up` | `make catalyst-mvp-down` | `make catalyst-smoke` |
| Together on one Hub (`:18081`) | `make local-stack-up`, then `CATALYST_HUB=shared make catalyst-mvp-external` | `make local-stack-up`, then `CATALYST_HUB=shared make catalyst-mvp-up` | `make catalyst-mvp-down` + `make local-stack-down` | `make chartsearch-smoke` and `CATALYST_HUB=shared make catalyst-smoke` |

- `make chartsearch-research-setup` replaces the local OpenMRS database and restores the pinned legacy HIV baseline (`chartsearch-research/hiv-baseline.json`) plus the seven evaluation accounts (`Admin123`, sample chart `/openmrs/spa/patient/dd75c020-1691-11df-97a5-7038c432aabf/chart/Patient%20Summary`).
- For a standalone Hub using inline chart context only, export `QUERYSTORE_BASE_URL`, `QUERYSTORE_USERNAME`, and `QUERYSTORE_PASSWORD` as empty before `make med-agent-hub-up`.
- Baseline export/publish for the legacy OpenMRS stack: `make hiv-baseline-export`, `make hiv-baseline-publish [NAME=<name>]`, or `make chartsearch-research-setup REBUILD_BASELINE=1`.

### Troubleshooting

- Empty submodule directory (e.g., `targets/chartsearchai`): run `git submodule update --init --recursive --checkout --force`.
- Port `8088` already in use: check `docker ps --filter publish=8088` (stop another OpenClinAI stack or Docker Desktop's `welcome-to-docker` container).
- Container or router logs: `make sandbox-status`, `make logs`, `make med-agent-hub-logs`, or `artifacts/llama-router/router.log`.
- Do not rerun `make sandbox-reset` or `make chartsearch-research-setup` to recover from an ordinary startup error — both discard local database edits.
