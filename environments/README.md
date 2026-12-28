# Local Environment

OpenClinAI maintains a single local clinical testbed—the **Integrated Clinical Sandbox** (`make sandbox-up`). Every service binds strictly to loopback (`127.0.0.1`), and the Validation Harness runs experiments directly against the running sandbox without managing containers.

For the public architecture overview, see [openclinai.org/architecture/sandbox/](https://openclinai.org/architecture/sandbox/) and the M5 acceptance record ([`specs/reviews/2026-12-21-clinical-sandbox-m5-acceptance.md`](../specs/reviews/2026-12-21-clinical-sandbox-m5-acceptance.md)).

---

## 1. Integrated Clinical Sandbox (`make sandbox-up`)

By default, `make sandbox-up` boots the complete working clinical AI environment:

1. **Clinical systems & data:** All 5,404 `datasets-v0.2.0` HIV patients (5,284 upgraded OpenMRS/AMPATH charts + 120 Kenyan Synthea validation charts, 15,722 clinic visit notes) across **OpenMRS 3 + QueryStore**, stock **OpenELIS Global 2**, and a dedicated **Central HAPI FHIR v8 Shared Health Record (SHR)**, served by one shared **Med Agent Hub**.
2. **Host model router (`llama-router`):** Native `llama-server` daemon on `127.0.0.1:8077` for Apple Silicon Metal GPU inference (lazy-loading GGUF models on demand and sleeping after 10 minutes idle).
3. **MedLog telemetry (`openclinai-medlog`):** Pinned [`mims-harvard/MedLog-system`](https://github.com/mims-harvard/MedLog-system) audit stack (`event-receiver` on `:15000`, `medlog-otelcol`, ClickHouse on `:18123`, and HyperDX UI on `:18080` / API on `:18082`).

On first boot, `make sandbox-up` pulls the public digest-pinned baseline image (`environments/clinical-sandbox/sandbox-baseline.json`) and restores MariaDB, OpenELIS, the Central SHR, Lucene indexes, and QueryStore ONNX vectors with zero re-embedding. Later starts keep local edits intact.

### Lifecycle Commands & Options

```sh
# Start or resume the default stack (core clinical systems + llama-router + MedLog)
make sandbox-up

# Boot everything including optional WAHS IPS viewer and analytics warehouse (Data Pipes + Spark + Superset + Catalyst)
make sandbox-up ALL=1

# Selective options via Make variables or CLI flags (`ARGS="..."`)
make sandbox-up PROFILES=ips
make sandbox-up PROFILES=analytics SANDBOX_DATA_PIPES_RESOURCES=Patient,ServiceRequest,DiagnosticReport
make sandbox-up WITH_LLAMA=0 WITH_MEDLOG=0
```

| Task | Command |
| --- | --- |
| Start or resume default stack | `make sandbox-up` (alias: `make up`) |
| Start with all optional profiles (`ips` + `analytics`) | `make sandbox-up ALL=1` |
| Skip local `llama-router` (e.g., cloud API / remote GPU) | `make sandbox-up WITH_LLAMA=0` |
| Skip MedLog ClickStack/HyperDX containers | `make sandbox-up WITH_MEDLOG=0` |
| Check container, router, and MedLog status | `make sandbox-status` (alias: `make status`) |
| Reset databases and indexes to clean pre-baked baseline | `make sandbox-reset` (alias: `make reset`) |
| Stop stack, MedLog, and router while keeping volumes | `make sandbox-down` (alias: `make down`) |
| Stop stack and delete volumes | `make sandbox-down ARGS="--volumes"` |

---

## 2. Configuration & Version Pins

Non-secret defaults—including digest-pinned container images, ports, upstream Git refs, and subsystem toggles—live in [`environments/clinical-sandbox/defaults.env`](clinical-sandbox/defaults.env) rather than being hardcoded in scripts.

- **Local overrides:** Create an untracked `.env.sandbox` file at the repository root (or pass environment variables directly) to override any port, image tag/digest, model path (`LLAMA_MODEL_DIR`), or external LLM endpoint (`MED_AGENT_LLM_BASE_URL`).
- **Generated runtime credentials:** Passwords and API tokens for OpenMRS DB, OpenELIS, SHR DB, Superset, and MedLog are generated automatically on first boot into `artifacts/clinical-sandbox/sandbox.env` with mode `0600`.
- **Local GGUF models:** Save pinned models (such as [`gemma-4-12b-it-Q8_0.gguf`](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF/resolve/fc034cfff751157913579611efad8462ac1be606/gemma-4-12b-it-Q8_0.gguf)) under `~/.cache/llama-router-models/` (`LLAMA_MODEL_DIR`), or run `./scripts/llama-router-up.sh --fetch <alias>` against [`scripts/llama-router.models.tsv`](../scripts/llama-router.models.tsv).

---

## 3. Loopback Endpoints & Accounts

Every published port binds strictly to `127.0.0.1` with zero port collisions across default and opt-in profiles. OpenELIS's co-resident `fhir.openelis.org` sidecar and `db.openelis.org` remain unpublished on the internal `openelis-internal` Docker network.

| Service | Layer / Profile | Endpoint |
| --- | --- | --- |
| OpenMRS 3 UI | default | <http://127.0.0.1:8088/openmrs/spa> |
| OpenMRS FHIR2 R4 | default | <http://127.0.0.1:8088/openmrs/ws/fhir2/R4/> |
| Central HAPI FHIR v8 SHR | default | <http://127.0.0.1:8090/fhir/metadata> |
| OpenELIS 2 UI | default | <https://127.0.0.1:28443/> |
| OpenELIS 2 App | default | <https://127.0.0.1:28445/OpenELIS-Global/> |
| Med Agent Hub | default | <http://127.0.0.1:18081/health> |
| Host `llama-router` | default (`WITH_LLAMA=1`) | <http://127.0.0.1:8077/v1/models> |
| MedLog `event-receiver` | default (`WITH_MEDLOG=1`) | <http://127.0.0.1:15000/docs> |
| MedLog HyperDX UI | default (`WITH_MEDLOG=1`) | <http://127.0.0.1:18080/> (API `:18082`) |
| MedLog ClickHouse HTTP | default (`WITH_MEDLOG=1`) | <http://127.0.0.1:18123/> (native `:19000`) |
| WAHS IPS Viewer | `PROFILES=ips` / `ALL=1` | <http://127.0.0.1:14000/ips> |
| FHIR Data Pipes | `PROFILES=analytics` / `ALL=1` | <http://127.0.0.1:18090/actuator/health> |
| Spark ThriftServer | `PROFILES=analytics` / `ALL=1` | `jdbc:hive2://127.0.0.1:10001/openelis` |
| Superset UI | `PROFILES=analytics` / `ALL=1` | <http://127.0.0.1:18088/> |
| Catalyst Gateway | `PROFILES=analytics` / `ALL=1` | <http://127.0.0.1:18000/health> |
| Catalyst UI | `PROFILES=analytics` / `ALL=1` | <http://127.0.0.1:13000/> |

| System | Username | Password |
| --- | --- | --- |
| OpenMRS 3 | `admin` | `Admin123` |
| OpenMRS 3 | `eval-doctor`, `eval-clinical-officer`, `eval-nurse`, `eval-pharmacy`, `eval-counsellor`, `eval-records`, `eval-peer` | `Admin123` |
| OpenELIS 2 | `admin` | `OPENELIS_DEFAULT_PW` in `artifacts/clinical-sandbox/sandbox.env` |
| Superset | `admin` | `SUPERSET_ADMIN_PASSWORD` in `artifacts/clinical-sandbox/sandbox.env` |
| Central SHR / WAHS IPS | none | Loopback-only sandbox endpoints |

---

## 4. Patient Launchpad, Component Dev & Verification Smokes

- **Patient launchpad:** Restoring the baseline writes `artifacts/clinical-sandbox/sandbox.html`. Open it in a browser to filter all 5,404 patients by clinical pathway, inspect withheld ground-truth facts, and deep-link into OpenMRS, OpenELIS, and the Central SHR.
- **Loading another cohort alongside an overlay.** Use `scripts/build-sandbox-corpus.py build --overlay --overlay-offset N` with the normal patient inputs and output directory. Choose a nonnegative offset after checking unused key ranges. It shifts generated row IDs, keeping patient identities unchanged. Loading the SQL replaces clinical rows for the selected patients. Use separate patient identities to keep parallel versions. An OpenMRS visit identifier groups its encounters. When an exact product is unavailable the medication label stays as free text.
- **Component builds against the running sandbox:** Run `make openmrs-source-pair-build` (builds `targets/querystore` and `targets/chartsearchai` into `artifacts/openmrs/modules/`), `make chartsearch-esm-build` (or `make chartsearch-esm-dev` for HMR), and `make med-agent-hub-up` to rebuild and swap local component edits into the sandbox.

| Check | Command | Prerequisites |
| --- | --- | --- |
| Core topology, SHR ops, and sidecar isolation | `make sandbox-smoke` | Default stack running |
| Loops A, B, and C AI workflows + MedLog | `make sandbox-workflows-smoke` | Default stack running (`make sandbox-up`) |
| ChartSearchAI module & citation smoke | `make chartsearch-smoke` | Default stack running (`make sandbox-up`) |
| Opt-in `ips` and `analytics` overlays | `make sandbox-profiles-smoke` | `make sandbox-up ALL=1` |

### Troubleshooting

- **Empty submodule directory (e.g., `targets/chartsearchai`):** Run `git submodule update --init --recursive --checkout --force`.
- **Port already in use:** Check `docker ps --filter publish=8088` and stop conflicting containers before starting the sandbox.
- **Logs:** Run `make sandbox-status`, `make logs`, `make med-agent-hub-logs`, or inspect `artifacts/llama-router/router.log`.
- **Preserving local edits:** Do not run `make sandbox-reset` to recover from an ordinary startup error — `sandbox-reset` restores the clean baseline and discards local database changes.
