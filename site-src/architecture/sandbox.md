---
title: "Clinical Sandbox & Datasets · OpenClinAI"
description: "How OpenClinAI runs 5,404 realistic HIV patient charts across OpenMRS 3, OpenELIS Global 2, and a Shared Health Record on HAPI FHIR v8—and how the dataset is built and used."
canonical: "https://openclinai.org/architecture/sandbox/"
subnav_active: "sandbox"
kicker: "Platform Architecture · Clinical Sandbox & Datasets"
h1: "One realistic clinical sandbox across EMR, lab, and shared FHIR"
lead: "OpenClinAI pairs a 5,404-patient HIV dataset with a resettable local environment where every chart lives in its natural clinical system: encounters and visit notes in OpenMRS 3, pending orders and delayed results in OpenELIS Global 2, and longitudinal cross-facility records in a Shared Health Record on HAPI FHIR v8."
meta_line: "Back to overview: [Platform Architecture →](/architecture/index.html) · Standards: [Standards & Auditability →](/architecture/standards/index.html)"
breadcrumbs:
  - label: "Architecture"
    href: "/architecture/index.html"
  - "Clinical Sandbox & Datasets"
decision_title: "How the sandbox is built"
decision_items:
  - "**Three clinical systems linked by shared IDs:** OpenMRS 3 serves clinic care, OpenELIS Global 2 runs regional lab workflows, and HAPI FHIR v8 serves as the longitudinal Shared Health Record."
  - "**Plain code owns clinical facts:** Deterministic rules set every date, drug, dose, and lab number. A language model drafts short clinic visit notes only from settled facts."
  - "**Bake once, restore raw snapshots:** Databases, Lucene search indexes, and QueryStore embeddings ship inside one pre-baked container image so clean resets skip seeding and re-embedding."
  - "**Lean default, optional overlays:** Default startup launches the core clinical systems and shared AI Hub on loopback. Analytics pipelines and the WAHS IPS viewer start on demand via Compose profiles."
  - "**Realistic clinic blind spots:** Unreturned reference labs and prior-clinic transfer records remain naturally absent from the local EMR so workflows are tested against real care gaps."
toc_more: "Operational guide: [environments/README.md](https://github.com/pmanko/openclinai.org/blob/main/environments/README.md)"
---

## Architecture overview {#architecture}
[toc: Architecture overview]

Most clinical AI demos flatten a patient's record into one clean JSON file. Real primary-care clinics do not work that way. Encounter notes sit in the clinic EMR, blood samples wait weeks at a regional reference laboratory, and transfer-in history lives in a shared health record or arrives on paper.

The OpenClinAI Clinical Sandbox recreates that multi-system clinic environment locally. One deterministic patient identifier links all 5,404 charts across three clinical systems, served by one shared `med-agent-hub` on loopback.

::: svg clinical-sandbox-map.svg | OpenClinAI Integrated Clinical Sandbox architecture across offline dataset bake, local clinical sandbox runtime, and optional IPS and analytics overlays | One pre-baked container image restores OpenMRS 3, OpenELIS Global 2, and the HAPI FHIR v8 Shared Health Record with zero re-embedding; optional profiles add WAHS IPS viewing and FHIR Data Pipes analytics.

::: cards-3
#### [Clinic EMR] OpenMRS 3 + QueryStore
Runs on `127.0.0.1:8088` with pre-computed Lucene and Elasticsearch ONNX indexes.

- **Lives here:** Demographics, visits, vitals, conditions, allergies, drug orders, 15,722 `CIEL:162169` visit notes, returned labs, and open test orders.
- **Naturally absent:** Unreturned reference-lab values and prior-clinic baseline labs on transfer-in charts.

#### [Shared Health Record] HAPI FHIR v8 SHR
Runs on `127.0.0.1:8090/fhir` as the cross-facility longitudinal repository.

- **Lives here:** Longitudinal FHIR R4 charts, `Task` and `ServiceRequest` exchange, outside transfer-in history, HL7 IPS `Patient/$summary`, WHO SMART L3 CQL, and REST-hook `Subscription`s.
- **Role:** Powers cross-system reconciliation, CQL decision support, IPS rendering, and FHIR analytics exports.

#### [Regional LIS] OpenELIS Global 2
Runs on `https://127.0.0.1:28443` and exchanges orders and released results with the Shared Health Record.

- **Lives here:** 27,075 completed lab accessions with realistic three-week turnaround lags, plus 1,062 pending electronic orders linked to SHR `Task`s.
- **Naturally absent:** Clinic progress notes, symptom screens, and pharmacy refill histories.
:::

## How the 5,404-patient dataset is made {#how-dataset-is-made}
[toc: How the dataset is made]

Public medical AI datasets rarely cover multi-visit HIV care in low-resource clinics. Hospital databases such as MIMIC-IV reflect United States intensive care and carry restricted access agreements that limit sharing. Our starting point is the de-identified OpenMRS/AMPATH HIV cohort from Western Kenya: 5,284 real longitudinal clinic charts from around 2006 with older drug regimens, no routine viral-load histories, and zero free-text visit notes.

To fill that gap reproducibly, we pair two complementary cohorts inside one standard HL7 FHIR R4 pipeline ([`datasets-v0.2.0`](https://github.com/pmanko/clinical-fhir-datasets/releases/tag/datasets-v0.2.0)):

| Cohort | Origin | Patients | Visit Notes | License | Role |
| --- | --- | --- | --- | --- | --- |
| OpenMRS/AMPATH HIV | Real de-identified Kenyan clinic data | 5,284 | 14,316 | MPL 2.0 | Main cohort, baseline and upgraded |
| Kenyan HIV Validation Set | Customized Synthea with WHO SMART HIV module | 120 | 1,406 | Apache 2.0 | Independent second test cohort |

Both cohorts ship in three progressive tiers: clean baseline records, rule-upgraded structured charts, and upgraded charts with clinic visit notes. Keeping the unmodified baseline alongside the upgraded charts lets researchers test both older toxicity switches and modern dolutegravir workflows.

### Four-step deterministic build

Plain code controls every structured medical fact. A language model participates only in Step 3 to draft short clinic notes from facts already settled for that visit.

::: steps
#### Honest baseline conversion [Step 1 · Plain Code]
Convert source records into HL7 FHIR R4, IPS 2.0.1, and IPA 1.1.0 bundles. Missing birth dates, names, or measurements are marked explicitly as unknown instead of inventing placeholders, and midnight paper-form dates stay plain `YYYY-MM-DD` values.

#### Rule-based upgrades and clinic friction [Step 2 · Deterministic Recipes]
Apply seeded, byte-reproducible rules grounded in Kenya's 2022 HIV guidelines and WHO SMART HIV logic. Rules modernize selected regimens to dolutegravir while retaining older drugs on designated toxicity cases, generate adherence-linked viral loads, introduce median 21-day lab turnaround lags, and insert transfer-in charts, pending tests, and intentional missing-data gaps recorded in a per-patient manifest.

#### Short clinic-card visit notes [Step 3 · Staged Open-Weight LLM]
Generate brief encounter notes using Gemma 4 31B strictly from the clinical facts visible on that visit date. Designated details—such as peripheral neuropathy, missed doses during travel, or arriving with a paper transfer card—are placed only in the note so downstream systems must read both structured data and text.

#### Three-way projection and baseline bake [Step 4 · Snapshot Image]
Project all 5,404 charts with shared deterministic UUIDs into OpenMRS MariaDB, OpenELIS `clinlims`, and the HAPI FHIR v8 Shared Health Record. Index Lucene and QueryStore ONNX vectors once and package the raw snapshots alongside `sandbox.html` into one pre-baked container image.
:::

### Grounded in Kenyan clinic reality

Rather than sampling generic census averages with instant same-day lab results, version 0.2.0 calibrates demographics, pathways, and documentation friction against published Kenyan population surveys, national HIV treatment guidelines, and clinic studies.

| Clinic Measure | Published Kenyan Benchmark | Sandbox Corpus |
| --- | --- | --- |
| Adult female share | 65.0%–68.0% | 65.0% |
| Children under 15 | 5.0%–7.0% | 5.0% |
| Adult modern dolutegravir share | 90.0%–97.0% | 94.2% |
| Viral-load return median | 21.0 days | 21.1 days |
| Transfer-in partial charts | 7.0%–16.0% | 11.1% |
| Low-level viremia, 200–999 copies/mL | 6.5%–13.0% | 12.5% |
| Post-rifampicin twice-daily DTG tail | 14 days | 14 days |
| Short clinic-card HIV notes | ~75% | 75.5%, median 60 words |

That calibration creates concrete, realistic edge cases across the 5,404 charts: 22,815 returned labs visible in OpenMRS, 4,260 delayed labs sitting in OpenELIS and the SHR while still open in OpenMRS, 1,062 active pending `Task` and `electronic_order` pairs, 655 transfer-in outside baseline labs stored only in the SHR, and 1,934 missing-baseline records tracked in the manifest.

> **Factual accuracy and safe abstention are evaluated goals, never product guarantees.** Every bundle passes the HL7 FHIR Validator with 0 errors across base R4, IPS 2.0.1, and IPA 1.1.0, and automated drift checks pass on 98.4% of OpenMRS notes and 99.9% of Kenyan Synthea notes. In a blinded two-family audit of 21 charts, zero withheld labs leaked and 6/6 planted note-only facts were recovered, while routine shorthand fillers appeared under a strict zero-error bar ([v0.2.0 report](https://github.com/pmanko/clinical-fhir-datasets/blob/main/docs/releases/v0.2.0.md)).

## Three AI workflow loops on one Hub {#ai-workflows}
[toc: Three AI workflow loops]

One shared `med-agent-hub` on `127.0.0.1:18081` connects directly to the clinic EMR and the Shared Health Record, letting teams test three clinical AI integration patterns side by side.

::: cards-3
#### [Loop A · In-EMR Pull] Local chart Q&A
`ChartSearchAI` queries `med-agent-hub`, which reads the local OpenMRS chart via `QueryStore`.

- Tests grounded pre-visit summaries, clickable `[N]` citations into `CIEL:162169` visit notes, and abstention when a lab order is still open.
- Preserves authentic local clinic blind spots because `QueryStore` runs at priority 100 above SHR at priority 50.

#### [Loop B · Cross-System] SHR + SMART CQL + IPS
`med-agent-hub` combines `QueryStore` with `ShrFhirSource` against the HAPI FHIR v8 Shared Health Record.

- Evaluates WHO SMART HIV L3 CQL (`PlanDefinition/who-smart-hiv-viral-load-l3/$apply`) directly on the SHR.
- Disambiguates pending regional lab `Task`s from never-ordered tests and reconciles prior-clinic transfer records via `Patient/$summary`.

#### [Loop C · Event-Driven] Lab-release triage
Releasing a viral load or CrAg result in OpenELIS publishes to the Shared Health Record, which fires a REST-hook `Subscription` to `med-agent-hub`.

- Screens newly released unsuppressed viral loads in sub-millisecond deterministic rules (`POST /v1/fhir/subscriptions/lab-triage`).
- Records triage alerts and emits correlated MedLog v0.1 traces to `trace.jsonl` and ClickHouse.
:::

## How you can use the sandbox {#how-to-use}
[toc: How to use it]

Because all three clinical applications, the shared AI Hub, and the optional overlays share the same 5,404 patients, teams can move smoothly between manual clinical inspection and automated experiments.

::: cards-2
#### [Manual Exploration] Browse real charts with `sandbox.html`
Restoring the baseline writes a zero-container launchpad to `artifacts/clinical-sandbox/sandbox.html`. Filter all 5,404 patients by pathway—such as TB rifampicin tail, low-level viremia, pending lab, transfer-in, or toxicity switch—peek at ground-truth withheld facts, and open the exact chart in OpenMRS, OpenELIS, or the Shared Health Record with one click.

#### [Clinical AI Engineering] Prototype and evaluate Hub workflows
Point `med-agent-hub` at a local `llama-router` model on port 8077 to test new prompts, retrieval filters, WHO SMART CQL bundles, or Laya event classifiers across Loops A, B, and C. Capture every turn in `trace.jsonl` and MedLog ClickHouse, then grade runs offline with the [Validation Harness](/validation-harness/index.html).

#### [Population Analytics] Run FHIR Data Pipes, Spark, and Catalyst
Start the stack with `--profile analytics` to materialize Shared Health Record resources into Parquet and Hive views (`openelis`) inside Spark ThriftServer. Query all 5,404 patients through Apache Superset on port 18088 or test reviewed natural-language SQL generation through Catalyst on port 13000.

#### [Patient Summaries] Inspect IPS bundles in WAHS
Start the stack with `--profile ips` to run the WA Health Summary IPS viewer on `127.0.0.1:14000/ips` directly against the Shared Health Record. Fetch live `Patient/$summary` bundles and inspect how outside transfer-in records appear in a patient summary.
:::

### Quickstart commands

Run every command from the `openclinai.org` umbrella checkout:

```sh
# Start the default clinical sandbox (core clinical systems + llama-router + MedLog)
make sandbox-up
make sandbox-status

# Add optional IPS viewer and/or analytics warehouse, or opt out of local inference/MedLog
make sandbox-up PROFILES=ips
SANDBOX_DATA_PIPES_RESOURCES=Patient,ServiceRequest,DiagnosticReport \
  make sandbox-up ALL=1
make sandbox-up WITH_LLAMA=0 WITH_MEDLOG=0

# Reset to the clean baseline or stop everything cleanly
make sandbox-reset
make sandbox-down
```

First boot pulls the pre-baked baseline and restores MariaDB, OpenELIS, the Shared Health Record, Lucene, and QueryStore ONNX vectors with zero re-embedding, while starting the native `llama-router` daemon (`:8077`) and MedLog audit stack (`:15000` / `:18080`). Later `make sandbox-up` runs keep local edits intact, and `make sandbox-down` stops core, opt-in profile, MedLog, and router services together.

### Loopback endpoints and login accounts

Every host port binds strictly to `127.0.0.1` without port collisions across profiles. Runtime passwords and tokens are generated on first boot into `artifacts/clinical-sandbox/sandbox.env` with mode `0600`, and version/image pins are configurable in `environments/clinical-sandbox/defaults.env`.

| Service | Profile | Loopback URL | Access |
| --- | --- | --- | --- |
| OpenMRS 3 UI | default | `http://127.0.0.1:8088/openmrs/spa` | `admin` or `eval-*` / `Admin123` |
| Shared Health Record (FHIR R4) | default | `http://127.0.0.1:8090/fhir/metadata` | Loopback sandbox |
| OpenELIS 2 UI | default | `https://127.0.0.1:28443/` | `admin` / `OPENELIS_DEFAULT_PW` in `sandbox.env` |
| Med Agent Hub | default | `http://127.0.0.1:18081/health` | Shared AI runtime |
| Host `llama-router` | default (`WITH_LLAMA=1`) | `http://127.0.0.1:8077/v1/models` | Lazy-loaded local GGUF models |
| MedLog HyperDX & Receiver | default (`WITH_MEDLOG=1`) | `http://127.0.0.1:18080/` (`:15000` ingest) | OpenTelemetry + ClickHouse audit trail |
| WAHS IPS Viewer | `PROFILES=ips` / `ALL=1` | `http://127.0.0.1:14000/ips` | Loopback sandbox |
| FHIR Data Pipes | `PROFILES=analytics` / `ALL=1` | `http://127.0.0.1:18090/actuator/health` | Syncs from Shared Health Record |
| Superset UI | `PROFILES=analytics` / `ALL=1` | `http://127.0.0.1:18088/` | `admin` / `SUPERSET_ADMIN_PASSWORD` in `sandbox.env` |
| Catalyst UI | `PROFILES=analytics` / `ALL=1` | `http://127.0.0.1:13000/` | Proxies `catalyst-gateway` on port 18000 |

## Verification and practical limits {#verification}
[toc: Verification & limits]

Every layer of the sandbox is backed by automated static checks and repeatable live smoke suites.

| Verification Suite | Command | What It Proves Live |
| --- | --- | --- |
| Core topology smoke | `make sandbox-smoke` | Core services healthy on loopback only, live SHR `Patient/$summary` and `Subscription`, and OpenMRS, OpenELIS, and Hub connectivity. |
| Three-way parity smoke | `make sandbox-project-smoke` | Exact patient and `CIEL:162169` note parity across all 3 stores, 0 leaked unreturned or outside labs in OpenMRS, 0 orphan FKs, and 1,062/1,062 pending `Task` ↔ `eOrder` matches. |
| Baseline restore & warm start | `make sandbox-reset` | Full restore of 516,038 QueryStore docs, 27,075 OpenELIS samples, and 5,404 SHR patients with 0 documents re-embedded; warm restarts retain state unchanged. |
| Three Hub AI loops + MedLog | `make sandbox-workflows-smoke` | Loop A cites visit notes and withholds unreturned labs; Loop B executes WHO SMART L3 CQL and IPS transfer reconciliation; Loop C screens an OpenELIS viral-load release in sub-millisecond rules and correlates all 3 MedLog events in ClickHouse. |
| Optional overlays smoke | `make sandbox-profiles-smoke` | `--profile ips` serves `/ips` with live SHR `$summary`; `--profile analytics` syncs from the SHR into Spark with 5,404 distinct patients in `openelis.patient_flat`, Superset, and Catalyst. |

### Practical limits to know upfront

- **Apple Silicon emulation for OpenELIS:** OpenELIS images publish `linux/amd64` manifests only. On Apple Silicon laptops, the rest of the core stack boots in about two minutes, or ~50 seconds on warm restart, while emulated OpenELIS takes roughly six to seven minutes. Native `linux/amd64` hosts avoid that delay.
- **Partial vs. full warehouse sync:** Default `FHIRDATA_RESOURCELIST` includes all 423,942 `Observation` resources. Pass `SANDBOX_DATA_PIPES_RESOURCES=Patient,ServiceRequest,DiagnosticReport` for a 15-second smoke refresh or leave unset for a full analytical warehouse build.
- **Dataset and image access:** The dataset pipeline and all six [`datasets-v0.2.0`](https://github.com/pmanko/clinical-fhir-datasets/releases/tag/datasets-v0.2.0) archives are public at [github.com/pmanko/clinical-fhir-datasets](https://github.com/pmanko/clinical-fhir-datasets) under Apache 2.0 for the pipeline and Kenyan Synthea cohorts and MPL 2.0 for the OpenMRS-derived cohorts. The pre-baked [`ghcr.io/pmanko/sandbox-baseline:v0.2.0`](https://github.com/users/pmanko/packages/container/package/sandbox-baseline) image is public and pulled automatically by `make sandbox-up`; run `make sandbox-baseline-bake` to reproduce it locally.

::: cta [Back to Platform Architecture →](/architecture/index.html) [Explore Standards & Auditability →](/architecture/standards/index.html) [View Evaluation Reports ↗](https://reports.openclinai.org/)
