# ChartSearchAI Research Setup

This prepares a fresh local OpenMRS instance with the HIV dataset, ChartSearchAI
and [seven evaluation accounts](chartsearch-research/accounts.json). The
validation harness runs experiments afterward; it does not install this stack.

## First Setup

Start from the recursive umbrella checkout described in the [README](../README.md#workspace-checkout).
Use `main` and initialize its pinned submodules. Gateway, frontend and backend
come from one digest-pinned build of the OpenMRS distribution, which also fixes
OpenMRS Core; our source-built ChartSearchAI and QueryStore modules replace the
distribution's snapshots.

Prerequisites: running Docker with Compose, Java 21 or newer with Maven, Python 3.11+, Node.js 18+,
Yarn 4 and `llama-server` on your PATH. Check `mvn -version` and
`python3 --version`; on macOS, the system Python may be older than the Python
you installed, and Maven uses the Java selected by `JAVA_HOME`.

Download
[`gemma-4-12b-it-Q8_0.gguf`](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF/resolve/fc034cfff751157913579611efad8462ac1be606/gemma-4-12b-it-Q8_0.gguf)
from the pinned model revision and save it as
`~/.cache/llama-router-models/gemma-4-12b.gguf`, or set `LLAMA_MODEL_DIR` in
an ignored `.env.chartsearch` file. This is the Q8 artifact used by the default
router preset, not a Q4 or other quantization renamed to the same filename.
Its published SHA-256 is
`f20e7ff1be28c283eeeb18fc895733791c56a5851d5cd3fe9691b7f7d12afa72`.
The existing router uses this directory. Larger models for explicit comparisons
are pinned the same way in `scripts/llama-router.models.tsv`, saved as
`<alias>.gguf` in the same directory; setup needs only the default.

Run from the umbrella root:

```sh
make chartsearch-research-setup
```

**This replaces the local OpenMRS database and QueryStore index with the HIV
baseline.** It builds the pinned modules and frontend, pulls the default HIV
baseline from GitHub Container Registry, loads its OpenMRS database and
QueryStore index before OpenMRS starts, then starts the stack and model router,
configures both ChartSearchAI providers and checks the seven accounts. It takes
minutes; nothing is embedded again. No stock patients are generated.

The default baseline is pinned in `chartsearch-research/hiv-baseline.json`;
[Baselines](#baselines) explains how to reset to another one or publish your own.

ChartSearchAI defaults to Hub's checked Gemma 4 12B profile; its bundled provider
uses the same local Gemma 4 12B router. E4B remains available as an explicit
comparison when installed, along with other available Hub profiles in the picker.

## Access

Open [OpenMRS](http://localhost:8088/openmrs/spa). Select Outpatient Clinic
when asked for a login location.

| Username | Role | Demo password |
| --- | --- | --- |
| `admin` | Administrator | `Admin123` |
| `eval-clinical-officer` | Clinical officer | `Admin123` |
| `eval-nurse` | Nurse | `Admin123` |
| `eval-pharmacy` | Pharmaceutical technologist | `Admin123` |
| `eval-counsellor` | Adherence counsellor | `Admin123` |
| `eval-records` | Health records officer | `Admin123` |
| `eval-doctor` | Doctor | `Admin123` |
| `eval-peer` | Peer educator | `Admin123` |

These public passwords are for this local synthetic-data environment only.
`EVALUATION_PASSWORD` can override the research-account password. Existing
Doctor/Nurse roles are not changed. Account labels do not prove role-aware model
instructions or production permission isolation; those are separate work.

After login, open the [sample patient chart](http://localhost:8088/openmrs/spa/patient/dd75c020-1691-11df-97a5-7038c432aabf/chart/Patient%20Summary)
and launch ChartSearchAI. Non-clinician accounts may not have access to the
unrelated service-queue home page; use patient search or this chart link.

For every later startup, run this one command from the umbrella root:

```sh
make local-stack-up
```

It loads the defaults and optional `.env.chartsearch` overrides, starts Docker
Desktop when available, and starts the model router, OpenMRS and Hub. Local chart
access uses the existing demo administrator login; no generated credential file
is needed. `LLAMA_MODEL_DIR` is read automatically from your overrides.

For a standalone Hub using inline chart context only, explicitly export
`QUERYSTORE_BASE_URL`, `QUERYSTORE_USERNAME` and `QUERYSTORE_PASSWORD` as empty
before `make med-agent-hub-up`. That focused launcher preserves explicit empty
overrides; without overrides it uses the local demo login.

Stop with `make local-stack-down`. Startup retains the loaded data and index
and does not re-embed anything.

To reset to the baseline, run `make chartsearch-research-setup` again. It
discards local OpenMRS changes, chat history and the old index.

These are the only full-environment setup and start/stop commands. Fresh setup
uses the same startup path. Focused component build/configuration commands remain
available for development; model warmup, relay probes and evaluations are explicit
diagnostics, not part of startup.

## Setup Acceptance

Check only that OpenMRS opens, ChartSearchAI is available on a patient chart,
and known HIV patient records are loaded. Account logins are checked while
provisioning. Model-quality evaluations, reports and videos are not setup gates.

`make chartsearch-smoke` runs that check from the terminal: it confirms the
deployed modules, frontend bundle and Hub image are the pinned builds, logs in as
`eval-doctor`, loads the sample patient and asks ChartSearchAI one question through
the configured provider, which must come back with an Answer whose citations
resolve. Run it after setup and after any component pin moves. It needs the
running stack and model, so it is not a CI check.

## ChartSearchAI and Catalyst, Alone or Together

Catalyst's local MVP (OpenELIS Global 2, its FHIR server, FHIR Data Pipes, Spark,
Superset and the Catalyst gateway and UI) runs beside this stack on its own ports.
Both use the model router on port 8077 (`make llama-router-up`, or started by
`make local-stack-up`). Run each mode from the umbrella root:

| Mode | First start | Later starts | Smoke |
| --- | --- | --- | --- |
| ChartSearchAI alone | `make chartsearch-research-setup` | `make local-stack-up` | `make chartsearch-smoke` |
| Catalyst alone | `make catalyst-mvp-external` | `make catalyst-mvp-up` | `make catalyst-smoke` |
| Together, one Hub | `make local-stack-up`, then `CATALYST_HUB=shared make catalyst-mvp-external` | `make local-stack-up`, then `CATALYST_HUB=shared make catalyst-mvp-up` | `make chartsearch-smoke` and `CATALYST_HUB=shared make catalyst-smoke` |

Catalyst alone runs its own Hub on port 18082. With `CATALYST_HUB=shared` it runs
none: its gateway uses this stack's Hub (`harness-med-agent-hub`, port 18081),
which must be up first, and Catalyst's health gate checks that Hub's commit. Give
every Catalyst command in that mode the same `CATALYST_HUB=shared`.
`make catalyst-smoke` runs Catalyst's health and provenance gate, then asks the
local gateway one question, which must come back as SQL that runs and returns
rows.

The Catalyst MVP's first start seeds a synthetic OpenELIS fixture and loads it
through FHIR Data Pipes into Spark, which takes about 15 minutes; later starts
keep that data. Stop it with `make catalyst-mvp-down`, which leaves this stack and
the shared Hub running. `make catalyst-mvp-reset` discards the MVP's databases
and warehouse only. The Catalyst UI is at <http://localhost:13000> and its Superset
at <http://localhost:18088>.

## Baselines

A baseline is a saved state of OpenMRS and QueryStore's index, published as a
container image, for evaluation and testing. Reset to any baseline by name:

```sh
make chartsearch-research-setup BASELINE=ghcr.io/pmanko/openclinai-hiv-baseline:<name>
```

To save the current state as a baseline, export it, then publish it under a
name, or without one to make it the default for everyone:

```sh
make hiv-baseline-export                       # local image openclinai-hiv-baseline:local
make hiv-baseline-publish NAME=<name>          # alternate baseline
make hiv-baseline-publish                      # new default; commit hiv-baseline.json
```

Export waits for QueryStore's index to be complete and briefly stops OpenMRS.
Try a state before publishing with
`BASELINE=openclinai-hiv-baseline:local make chartsearch-research-setup`.
Publishing needs a Docker login to `ghcr.io` with a token that can write
packages, for example `gh auth refresh -h github.com -s write:packages` then
`gh auth token | docker login ghcr.io -u <user> --password-stdin`.

To build the default baseline from scratch, download the
[HIV baseline package](https://drive.google.com/file/d/1FxuaYxOfthzMHVL4bUPleLj_P7n_EN-X/view),
place `refapp_28_demo.sql.gz` and its `.provenance.json` in
`artifacts/demo-data/`, and run (several hours, mostly embedding):

```sh
make chartsearch-research-setup REBUILD_BASELINE=1
```

## Troubleshooting

- If a submodule such as `targets/chartsearchai` is empty after cloning, run
  `git submodule update --init --recursive --checkout --force`.
- If a build fails, check the prerequisites above. Components are built from the
  pinned local checkouts; no upstream PR merge is required.
- If startup fails, read the error printed by `make local-stack-up`. Use
  `make logs` for container logs or `make med-agent-hub-logs` for Hub logs.
  Router logs are in `artifacts/llama-router/router.log` by default.
- If port 8088 is occupied, identify the owner with
  `docker ps --filter publish=8088`. Docker Desktop's `welcome-to-docker`
  container can use this port; stop it if you do not need it. Then repeat the
  setup or startup command. Startup recreates our proxy if an earlier failed
  bind left it without a published port; it does not stop unrelated containers.
- If the model is missing, check the model filename and directory above. Optional
  settings belong in `.env.chartsearch`; no generated credential file is needed.
- Do not rerun first setup to fix an ordinary startup failure: it replaces the
  database. Restart with `make local-stack-down` then `make local-stack-up`.

## Integrated Clinical Sandbox

The integrated clinical sandbox runs all 5,404 `v0.2.0` HIV patients across
OpenMRS 3, stock OpenELIS Global 2, and a dedicated Central HAPI FHIR v8 SHR,
served by one shared Med Agent Hub. See
[`specs/clinical-sandbox.md`](../specs/clinical-sandbox.md) for architecture
boundaries and design decisions.

### Quickstart

```sh
make sandbox-up
```

On first boot, `make sandbox-up` pulls the digest-pinned `sandbox-baseline:v0.2.0`
image from GHCR and restores all three stores, Lucene indexes, and QueryStore
ONNX vectors with zero re-embedding. Later starts keep local state untouched.

| Task | Command |
| --- | --- |
| Start or resume default stack | `make sandbox-up` |
| Check container status and URLs | `make sandbox-status` |
| Reset to clean pre-baked baseline | `make sandbox-reset` |
| Stop stack and keep volumes | `make sandbox-down` |
| Stop stack and delete volumes | `SANDBOX_PURGE=1 ./scripts/clinical-sandbox.sh down` |

### Opt-In Profiles

Heavy analytics services and the WAHS IPS viewer stay off by default. Pass one
or both profiles to `./scripts/clinical-sandbox.sh up`:

```sh
./scripts/clinical-sandbox.sh up --profile ips
./scripts/clinical-sandbox.sh up --profile analytics
./scripts/clinical-sandbox.sh up --profile ips --profile analytics
```

Set `SANDBOX_DATA_PIPES_RESOURCES=Patient,ServiceRequest,DiagnosticReport` when
running a fast partial Data Pipes sync instead of scanning all 423,942
`Observation` resources. Running `make sandbox-down` stops both default and
opt-in profile containers.

### Loopback Endpoints and Ports

Every published port binds strictly to `127.0.0.1`. OpenELIS's co-resident
`fhir.openelis.org` sidecar and `db.openelis.org` stay unpublished on the
internal `openelis-internal` Docker network.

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

Runtime passwords for OpenELIS, Superset, and databases are generated on first
boot into `artifacts/clinical-sandbox/sandbox.env` with mode `0600`.

| System | Username | Password |
| --- | --- | --- |
| OpenMRS 3 | `admin` | `Admin123` |
| OpenMRS 3 | `eval-doctor`, `eval-clinical-officer`, `eval-nurse`, `eval-pharmacy`, `eval-counsellor`, `eval-records`, `eval-peer` | `Admin123` |
| OpenELIS 2 | `admin` | `OPENELIS_DEFAULT_PW` in `artifacts/clinical-sandbox/sandbox.env` |
| Superset | `admin` | `SUPERSET_ADMIN_PASSWORD` in `artifacts/clinical-sandbox/sandbox.env` |
| Central SHR | none | Loopback-only sandbox endpoint |
| WAHS IPS Viewer | none | Loopback-only sandbox endpoint |

### Patient Launchpad

Restoring the baseline writes a static launchpad to
`artifacts/clinical-sandbox/sandbox.html`. Open it directly in a browser to
filter all 5,404 patients by clinical pathway, inspect withheld facts, and
deep-link into OpenMRS, OpenELIS, and Central SHR.

### Verification Smokes

| Check | Command | Prerequisites |
| --- | --- | --- |
| Core topology, SHR ops, and sidecar isolation | `make sandbox-smoke` | Default stack running |
| Loops A, B, and C AI workflows + MedLog | `make sandbox-workflows-smoke` | Default stack, `llama-router`, and `MedLog` |
| Opt-in `ips` and `analytics` overlays | `make sandbox-profiles-smoke` | Stack running with `--profile ips --profile analytics` |
