# Integrated clinical sandbox: OpenMRS, OpenELIS, and Consolidated FHIR SHR

**Thread:** one pre-baked local clinical sandbox booting all 5,404 `v0.2.0` HIV patients across OpenMRS 3, OpenELIS Global 2, and a dedicated Central HAPI FHIR v8 Consolidated Repository (SHR), served by one shared Med Agent Hub ·
**Status:** Checkpoints 1–5 verified ([2026-12-21-clinical-sandbox-m5-acceptance.md](reviews/2026-12-21-clinical-sandbox-m5-acceptance.md)) ·
**Owners:** umbrella (compose, baseline image, projector, smokes), Hub (SHR and subscription workflows), datasets repo (canonical `v0.2.0` releases)

## Goal

Give researchers and developers one realistic, resettable local clinic environment where every patient chart lives in its natural system: clinic encounters and notes in **OpenMRS 3** (`:8088`), lab accessions and pending orders in **OpenELIS Global 2** (`:28443`), and consolidated longitudinal records in a **dedicated Central HAPI FHIR v8 SHR** (`:8090`).

All 5,404 patients—5,284 upgraded OpenMRS/AMPATH HIV charts plus 120 Kenyan Synthea validation charts with 15,722 short clinic notes from `https://github.com/pmanko/clinical-fhir-datasets` (`datasets-v0.2.0`)—boot from **one published `FROM scratch` GHCR baseline image** with pre-built databases and pre-computed search indices. Warm starts retain state in seconds; clean resets restore raw snapshots in roughly 90 seconds with zero REST seeding, zero re-embedding, and zero ETL waits.

## Architecture and boundaries

```mermaid
flowchart LR
  subgraph SRC["1 · Build Once (Offline Bake)"]
    CFD["clinical-fhir-datasets v0.2.0<br/>5,284 OpenMRS + 120 Kenyan Synthea<br/>shared UUIDv5 IDs"]
    PROJ["One-Time Projector & Indexers<br/>MariaDB · Lucene · ES ONNX · Postgres"]
    CFD --> PROJ
  end

  subgraph IMG["2 · Published GHCR Baseline (FROM scratch)"]
    SNAP["sandbox-baseline:v0.2.0<br/>openmrs.sql.gz + lucene.tar.gz + es-snapshot/<br/>openelis.sql.gz (OE2 + private sidecar)<br/>shr-hapi.sql.gz (dedicated HAPI v8)<br/>manifest.json + sandbox.html"]
  end

  PROJ --> SNAP

  subgraph RUN["3 · Local Sandbox (make sandbox-up)"]
    OMRS["OpenMRS 3 + QueryStore (:8088)<br/>notes (CIEL:162169) + returned labs"]
    SHR["Central HAPI FHIR v8 SHR (:8090)<br/>own shr DB · IPS $summary<br/>SMART L3 CQL (cr) · Subscriptions"]
    subgraph LIS["OpenELIS 2 Boundary (Stock, Untouched)"]
      OE["OpenELIS 2 (:28443)<br/>pending eOrders + 21d lab lags"]
      OESIDE["private sidecar<br/>fhir.openelis.org"]
      OE <-->|"fhirstore.uri<br/>(clinlims + mTLS)"| OESIDE
    end
    HUB["med-agent-hub (:18081)<br/>+ host llama-router (:8077)"]
    HTML["sandbox.html (static)<br/>filter + deep links + manifest peek"]

    OMRS <-->|"REST / QueryStore"| HUB
    OMRS -->|"fhir2 / labonfhir"| SHR
    SHR <-->|"remote.source.uri &<br/>fhir.subscriber"| OE
    SHR <-->|"FHIR R4 / $summary /<br/>CQL / webhook"| HUB
    HTML -.->|"deep links"| OMRS
    HTML -.->|"deep links"| SHR
    HTML -.->|"deep links"| OE
  end

  SNAP -->|"~90s clean reset"| OMRS
  SNAP -->|"~90s clean reset"| SHR
  SNAP -->|"~90s clean reset"| OE

  subgraph OPT["Opt-In Profiles (Off by Default)"]
    ANA["--profile analytics<br/>Data Pipes · Spark · Superset · Catalyst"]
    IPS["--profile ips<br/>WAHS IPS Viewer"]
  end

  SHR -.-> ANA
  SHR -.-> IPS
```

Five boundaries keep the sandbox parsimonious and close to real clinic deployments:

1. **Dedicated Central SHR, stock OpenELIS untouched:** OpenELIS keeps `org.openelisglobal.fhirstore.uri` pointed at its private co-resident `fhir.openelis.org` sidecar (`clinlims` schema and internal mTLS certs). Its external exchange settings (`org.openelisglobal.remote.source.uri` and `org.openelisglobal.fhir.subscriber`) point at the dedicated Central HAPI FHIR v8 server (`hapiproject/hapi:v8.0.0`, matching [../compose/wahs-cloud/docker-compose.yml](../compose/wahs-cloud/docker-compose.yml)) backed by its own `shr` Postgres database with `client_id_strategy: ANY`, `hapi.fhir.ips_enabled: true`, `hapi.fhir.cr.enabled: true`, and `hapi.fhir.subscription.resthook_enabled: true`.
2. **Bake once, restore raw snapshots:** Extending [../scripts/hiv-baseline.py](../scripts/hiv-baseline.py), one offline bake populates all three clinical stores, builds OpenMRS Lucene indexes, computes QueryStore ONNX vectors in Elasticsearch, and indexes HAPI JPA tables. It packages `openmrs.sql.gz`, `lucene-indexes.tar.gz`, `es-snapshot/`, `openelis.sql.gz`, `shr-hapi.sql.gz`, `manifest.json`, and static `sandbox.html` into one digest-pinned GHCR baseline image.
3. **Lean default runtime:** Day-to-day clinical play starts only OpenMRS (`MariaDB` + `Elasticsearch`), stock OpenELIS (`clinlims` Postgres + private sidecar), Central HAPI v8 (`shr` Postgres), and one `med-agent-hub` pointing at the host `llama-router`. Heavy analytics services (FHIR Data Pipes, Spark, Superset, Catalyst UI) sit behind `--profile analytics`; the WAHS IPS viewer ([wahs.md](wahs.md)) sits behind `--profile ips`.
4. **Standalone stacks stay intact:** `make local-stack-up` ([local-hiv-environment.md](local-hiv-environment.md)) and `make catalyst-mvp-up` ([local-stacks.md](local-stacks.md)) keep working independently without requiring the integrated sandbox compose file (`compose/clinical-sandbox.yml`).
5. **Static zero-container launchpad:** One static `sandbox.html` generated from `manifest.json` filters all 5,404 patients by clinical pathway (TB rifampicin tail, low-level viremia, pending lab, transfer-in, toxicity switch) and deep-links straight into OpenMRS, OpenELIS, and Central SHR, with an optional manifest peek showing rule upgrades and withheld facts.

## Three-way data projection

One deterministic patient identifier (`person.uuid` preserved for OpenMRS records; deterministic UUIDv5 for Kenyan Synthea records) links each patient across all three stores while keeping realistic clinic blind spots:

| System | Port | Projected Records | Naturally Absent |
| --- | --- | --- | --- |
| **OpenMRS 3 (Clinic EMR)** | `:8088` | Demographics, visits, vitals, conditions, allergies, drug orders, clinic notes (`CIEL:162169`), returned labs, and open lab orders | Unreturned reference-lab values; prior-clinic baseline labs on transfer-in charts |
| **Central HAPI FHIR v8 (SHR)** | `:8090` | Longitudinal FHIR R4 charts, `Task` / `ServiceRequest` / `DiagnosticReport` exchange, outside transfer-in history, `$summary`, SMART `L3` CQL, and `Subscription`s | App-internal UI tables and Hibernate/QueryStore caches |
| **OpenELIS 2 (Regional LIS)** | `:28443` | Completed `clinlims` accessions with realistic 21-day draw-to-release lags, plus active pending `eOrders` linked to SHR `Task`s | Clinic progress notes, adherence barriers, symptom screens, and pharmacy refills |

## AI workflow loops on one Hub

All three integration patterns run through the same `med-agent-hub` (`:18081`) using profile selection—no forks to OpenMRS or OpenELIS, and zero access to OpenELIS's private sidecar:

| Loop | Flow | What It Tests |
| --- | --- | --- |
| **A · In-EMR Pull** | `ChartSearchAI` → `Hub` → OpenMRS `QueryStore` | Local pre-visit summaries, citations, WHO rules, and missing-lab abstention |
| **B · Consolidated SHR + CQL + IPS** | `Hub` → `QueryStore` + Central HAPI v8 | Pending vs. never-ordered lab disambiguation, outside transfer-in reconciliation via `Patient/$summary`, and WHO SMART `L3` CQL (`PlanDefinition/$apply`) |
| **C · Subscription Lab Triage** | OpenELIS `fhir.subscriber` → SHR → REST-hook `Subscription` → `Hub` | Event-driven ~30 ms classifier screening on newly released viral loads or `CrAg` results, emitting `MedLog v0.1`-linked pre-visit alerts |

## Target path

Each checkpoint is ticked only with a link to its evidence: a merged PR or a dated record under `specs/reviews/`.

### Checkpoint 1: Dedicated Central HAPI v8 SHR and lean compose topology

- [x] Add `compose/clinical-sandbox.yml` launching OpenMRS 3, stock OpenELIS 2 (with its private `fhir.openelis.org` sidecar untouched), a dedicated `hapiproject/hapi:v8.0.0` SHR (`shr` Postgres DB, `:8090`), and shared `med-agent-hub`, binding all host ports to loopback. ([review](reviews/2026-12-20-clinical-sandbox-m1-shr-topology.md))
- [x] Enable `client_id_strategy: ANY`, `hapi.fhir.ips_enabled: true`, `hapi.fhir.cr.enabled: true`, and `hapi.fhir.subscription.resthook_enabled: true` on `shr-hapi`, verified against `/fhir/metadata`. ([review](reviews/2026-12-20-clinical-sandbox-m1-shr-topology.md))
- [x] Point OpenELIS's `remote.source.uri` and `fhir.subscriber` at `shr-hapi` without altering `org.openelisglobal.fhirstore.uri`. ([review](reviews/2026-12-20-clinical-sandbox-m1-shr-topology.md))
- [x] Gate FHIR Data Pipes, Spark, Superset, and Catalyst UI behind `--profile analytics` and the WAHS IPS viewer behind `--profile ips`. ([review](reviews/2026-12-20-clinical-sandbox-m1-shr-topology.md))

### Checkpoint 2: Deterministic three-way projector and static scenario launchpad

- [x] Build `scripts/build-sandbox-corpus.py` projecting `datasets-v0.2.0` (`5,284` OpenMRS + `120` Kenyan Synthea bundles) with shared UUIDv5 IDs into MariaDB rows (including `CIEL:162169` visit-note observations and returned-lab cutoffs), `clinlims` SQL (preserving collection-to-release lags), and Central SHR transaction bundles (including `Task` / `ServiceRequest` and transfer-in outside history). ([review](reviews/2026-12-20-clinical-sandbox-m2-projector.md))
- [x] Generate static `sandbox.html` from the release manifests with pathway filters, deep links into OpenMRS, OpenELIS, and Central SHR, and an optional ground-truth manifest peek drawer. ([review](reviews/2026-12-20-clinical-sandbox-m2-projector.md))
- [x] Verify projection invariants on a 20-patient smoke slice (matching UUIDs, zero leaked unreturned labs in OpenMRS, matching pending `Task`s in SHR and OpenELIS). ([review](reviews/2026-12-20-clinical-sandbox-m2-projector.md))

### Checkpoint 3: Pre-baked GHCR multi-store baseline and ~90-second clean reset

- [x] Extend [../scripts/hiv-baseline.py](../scripts/hiv-baseline.py) (or companion multi-store snapshot mode) to export and restore all three unit snapshots (`openmrs.sql.gz` + `lucene-indexes.tar.gz` + `es-snapshot/`, `openelis.sql.gz`, `shr-hapi.sql.gz`, `manifest.json`, and `sandbox.html`). ([review](reviews/2026-12-20-clinical-sandbox-m3-baseline-image.md))
- [x] Bake the full 5,404-patient `sandbox-baseline:v0.2.0` `FROM scratch` image once, publish to GHCR, and pin by digest. ([review](reviews/2026-12-20-clinical-sandbox-m3-baseline-image.md))
- [x] Verify `make sandbox-up` warm start keeps state unchanged without re-indexing, and clean reset restores all three stores and pre-computed indices within ~2 minutes with zero re-embedding. ([review](reviews/2026-12-20-clinical-sandbox-m3-baseline-image.md))

### Checkpoint 4: Live clinic-SHR-lab exchange and three Hub workflow loops

- [x] Verify Loop A (`ChartSearchAI` over OpenMRS `QueryStore` on upgraded `v0.2.0` charts with `CIEL:162169` notes and returned-lab lags). ([review](reviews/2026-12-21-clinical-sandbox-m4-ai-workflows.md))
- [x] Verify Loop B (`med-agent-hub` reading `Task` status, `Patient/$summary`, and one WHO SMART `L3` CQL `PlanDefinition/$apply` call from Central HAPI v8). ([review](reviews/2026-12-21-clinical-sandbox-m4-ai-workflows.md))
- [x] Verify Loop C (releasing a lab result in OpenELIS pushes to `shr-hapi` via `fhir.subscriber`, fires a REST-hook `Subscription` to `med-agent-hub`, and records a correlated `MedLog v0.1` event). ([review](reviews/2026-12-21-clinical-sandbox-m4-ai-workflows.md))

### Checkpoint 5: Opt-in profiles, setup guide, and acceptance record

- [x] Verify `--profile analytics` and `--profile ips` boot cleanly against `shr-hapi` without regressing default lean startup. ([review](reviews/2026-12-21-clinical-sandbox-m5-acceptance.md))
- [x] Document commands, ports, and login accounts in [../environments/README.md](../environments/README.md). ([review](reviews/2026-12-21-clinical-sandbox-m5-acceptance.md))
- [x] Record dated end-to-end verification evidence in `specs/reviews/`. ([review](reviews/2026-12-21-clinical-sandbox-m5-acceptance.md))
