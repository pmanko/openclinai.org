---
title: "Clinical AI & Observability Standards · OpenClinAI"
description: "How OpenClinAI integrates MedLog v0.1, OpenTelemetry GenAI, W3C Trace Context, OpenLineage, HL7 FHIR R4, HL7 AI-Provenance, and WHO SMART Guidelines across runtime clinical AI and evaluation."
canonical: "https://openclinai.org/architecture/standards/"
subnav_active: "standards"
kicker: "Platform Architecture · Standards & Auditability"
h1: "Standards for clinical AI auditability and evaluation"
lead: "Trust in clinical AI requires an inspectable chain from source health records through runtime checks to post-deployment review. OpenClinAI adopts published healthcare and observability standards for its wire contracts while keeping diagnostic artifacts local and PHI-safe."
meta_line: "Platform overview: [Engineering Approach →](/architecture/index.html) · Worked evaluation readout: [MedLog v0.1 + Gemma 4 12B Report ↗](https://reports.openclinai.org/2026-12-14-medlog-hub-gemma4-12b-validation/)"
breadcrumbs:
  - label: "Architecture"
    href: "/architecture/index.html"
  - "Standards & Auditability"
decision_title: "Three rules that keep standards clean"
decision_items:
  - "**Do not overload audit logs as diagnostic dumps.** `MedLog` records standardized event lineage, opaque clinical resource references, and feedback scores, while `trace.jsonl` and `<run_dir>` store granular engine diagnostics."
  - "**Join across standards by shared UUIDs.** W3C `traceparent`, HL7 `AI-Provenance`, OpenMRS audit rows, and harness evaluation records share one `medlog_run_id` and `output_event_id` without translating schemas."
  - "**Default patient-facing engines to PHI redaction.** `MEDLOG_CONTENT_MODE=redacted` replaces free-text prompts, chart snippets, and answers with SHA-256 digests and URI pointers."
toc_more: "Live readout: [Gemma 4 12B Validation Report ↗](https://reports.openclinai.org/2026-12-14-medlog-hub-gemma4-12b-validation/)"
---

## External standards mapped to system layers {#standards-map}
[kicker: Part 1 · Standards Stack]
[toc: Standards across layers]

Rather than inventing proprietary telemetry envelopes, OpenClinAI maps each architectural concern to an established clinical or observability specification. Each standard handles one layer of interoperability.

| Standard | Specification focus | Role in OpenClinAI |
| --- | --- | --- |
| `MedLog v0.1` | Four-stage medical AI lifecycle log | Runtime audit trail and feedback index |
| OpenTelemetry GenAI `1.40.0` | Semantic conventions for model calls | Attribute vocabulary inside `semantic_context` |
| W3C Trace Context | `traceparent` distributed trace header | Cross-service span correlation |
| OpenLineage | Parent-to-child dataset and job runs | Linking multi-cell eval runs to turns |
| HL7 FHIR R4 | Clinical resource identifiers | Opaque `Type/id` provenance references |
| HL7 `AI-Provenance` | Clinical AI disclosure metadata | Patient-facing provenance badge contract |
| WHO SMART Guidelines | Computable L2 and L3 clinical logic | Deterministic HIV CQL oracle checks |

## How MedLog v0.1 models a clinical AI turn {#medlog-lifecycle}
[kicker: Part 2 · Four-Event Lifecycle]
[toc: MedLog four-event lifecycle]

Introduced by Noori et al. in *Nature* in 2026, `MedLog v0.1` defines an append-only four-event lifecycle backed by OpenTelemetry collectors and ClickHouse storage. Every clinical question in `med-agent-hub` and `wahs-engine` maps naturally onto these four stages without custom database tables.

```text
Caller (OpenMRS / WAHS / Harness)
  │  traceparent: 00-<trace_id_32hex>-<parent_span_16hex>-01
  ▼
1. POST /event/inference-start      ──► Mints run_id & start_event_id
     OpenLineage parent run + caller metadata + input reference
  │
  ▼
2. POST /event/internal-artifact    ──► One event per retrieval, stage, or gate
     QueryStore / FHIR condensation receipt, writer, R1–R10 gate, reviewer
  │
  ▼
3. POST /event/human-output         ──► Mints output_event_id
     Returned via SSE turn_done, x_medlog, and HL7 AI-Provenance.id
  │
  ▼
4. POST /event/user-feedback        ──► Linked via parent_event_id = output_event_id
     Live: clinician thumbs/comments via POST /v1/medlog/feedback
     Eval: harness deterministic checks & blind LLM jury scores
```

::: cards-2
#### [Runtime Engines] Live clinical traceability
In live deployments, steps 1 through 3 fire asynchronously off the request path so clinical streaming latency stays unaffected. When a clinician rates an answer in OpenMRS `ChartSearchAI`, OpenMRS relays step 4 through `POST /v1/medlog/feedback` on `med-agent-hub` without requiring extra telemetry credentials inside the EHR.

#### [Validation Harness | secondary] Post-hoc evaluation linkage
During controlled evaluations, `MedAgentHubClient` passes the harness run UUID as the OpenLineage parent run and records the returned `x_medlog` receipt. After deterministic checks and blinded judge panels finish, `validate verify-medlog` attaches standardized `gen_ai.evaluation.result` feedback events to the same `output_event_id`.
:::

## Two-tier split between audit logs and local artifacts {#two-tier-storage}
[kicker: Part 3 · Architectural Boundary]
[toc: Audit index vs. local store]

A common failure mode in AI observability is stuffing multi-megabyte prompt dumps, token budget matrices, and report payloads into centralized telemetry tables. Conversely, relying solely on local developer JSON files leaves health systems without a queryable cross-application audit trail. OpenClinAI keeps both tiers clearly separated.

| Concern | `MedLog` audit index | Local `trace.jsonl` and `<run_dir>` |
| --- | --- | --- |
| Primary audience | Governance, compliance, cross-run SQL | Engine debugging and offline HTML reports |
| PHI posture | Redactable to hashes and URIs | Local secured evaluation or clinic volume |
| Clinical references | Opaque FHIR `Type/id` pointers | Full condensed context and claim spans |
| Offline report build | Never queried by report compiler | Complete source for `v2` JSON packets |

`MedLog` events carry `input_uri`, `artifact_uri`, and `output_uri` fields (`urn:openclinai:...`) that resolve back to the local artifact store when authorized investigators inspect a flagged turn. If the `MedLog` collector is offline or unconfigured, both runtime engines and the evaluation harness continue operating with zero behavioral change.

## PHI redaction modes across deployment environments {#phi-redaction}
[kicker: Part 4 · Privacy & Governance]
[toc: PHI redaction modes]

Telemetry pipelines often cross container or network boundaries where raw Protected Health Information must not appear. Both `med-agent-hub` and `wahs-engine` enforce a runtime `MEDLOG_CONTENT_MODE` setting that controls whether clinical text leaves the engine process.

| Field group | `MEDLOG_CONTENT_MODE=redacted` | `MEDLOG_CONTENT_MODE=full` |
| --- | --- | --- |
| Prompts and answers | SHA-256 digest and character count | Inline text for synthetic eval audit |
| OTel message arrays | Omitted from `semantic_context` | Populated on start and output events |
| Retrieved snippets | Document IDs and scores only | Document IDs, scores, and snippet text |
| FHIR provenance | Opaque `ResourceType/id` references | Opaque `ResourceType/id` references |
| Engine defaults | Default in `wahs-engine` | Default in local `med-agent-hub` dev |

> **Zero inline clinical text in `redacted` mode.** In `redacted` mode, every required `MedLog v0.1` schema field remains valid while free-text fields carry deterministic digests such as `[redacted:sha256:9f4c2a1b8e30:chars=1428]` alongside `urn:openclinai:...` artifact URIs.

## Binding HL7 AI-Provenance and W3C Trace Context {#provenance-binding}
[kicker: Part 5 · Cross-Standard Joins]
[toc: HL7 AI-Provenance & W3C joins]

Patient-facing responses in `wahs-engine` already attach an HL7 `AI-Provenance` resource and an inline `citation_map` linking `[1]` through `[N]` tags to authorized FHIR resources. Rather than duplicating citation maps inside `MedLog` or inventing a wrapper schema, OpenClinAI binds them through shared identifiers:

- **W3C `traceparent` header:** Callers pass or receive `00-<trace_id>-<span_id>-01` on HTTP responses, matching `semantic_context.trace_id` and `span_id` inside every `MedLog` event.
- **Shared output identifier:** `wahs-engine` sets `x_wahs.ai_provenance.id` equal to `x_wahs.medlog.output_event_id`, and OpenMRS `ChartSearchAI` stores `medlog_run_id` and `medlog_output_event_id` directly on `ChartSearchAuditLog`.
- **Direct clinician attribution:** Feedback submitted against an OpenMRS audit row or WAHS response resolves deterministically to the exact `HumanOutputEvent` in ClickHouse.

## Worked verification example and live readout {#worked-example}
[kicker: Part 6 · Empirical Verification]
[toc: Worked verification readout]

We validated this end-to-end integration on a live local stack combining OpenMRS `QueryStore`, `med-agent-hub`, local `Gemma 4 12B` (`Q4_K_M`), `MedLog-system` (`FastAPI`, OTel Collector, ClickHouse, HyperDX), and the `Validation Harness`.

- **Scope and configuration caveat:** This verification run exercised 8 cells across 2 multi-turn synthetic HIV clinical scenarios comparing `quick` and `verified` modes on a single quantized 12B model. It validates end-to-end standards plumbing, deterministic idempotency, and offline report regeneration rather than broad clinical benchmark superiority.
- **Verified audit chain:** All 8 turns returned HTTP 200 with zero fallbacks, passed all 8 deterministic `validate expect` checks, and recorded 8 `inference-start`, 62 `internal-artifact`, 8 `human-output`, and 8 `user-feedback` rows in ClickHouse with zero duplicate rows on replay.
- **Offline report independence:** After stopping the `MedLog` Docker stack completely, `validate report` regenerated the full `v2` evaluation packet strictly from local `<run_dir>` artifacts.
- **Inspect the published report:** Read the full cell-by-cell outputs, blind judge scores, and latency breakdown in the [MedLog v0.1 + Gemma 4 12B Validation Report ↗](https://reports.openclinai.org/2026-12-14-medlog-hub-gemma4-12b-validation/).

## Primary specifications and references {#references}
[kicker: Part 7 · Specifications]
[toc: Specifications & references]

- **MedLog v0.1:** Noori et al., *A universal log for medical AI*, Nature 2026 ([doi:10.1038/s41586-026-11510-7](https://doi.org/10.1038/s41586-026-11510-7)); reference stack at [MedLog-org/MedLog-system ↗](https://github.com/MedLog-org/MedLog-system).
- **OpenTelemetry GenAI:** [OpenTelemetry Semantic Conventions for Generative AI Systems v1.40.0 ↗](https://opentelemetry.io/docs/specs/semconv/gen-ai/).
- **W3C Trace Context:** [W3C Recommendation — Trace Context (`traceparent`) ↗](https://www.w3.org/TR/trace-context/).
- **OpenLineage:** [OpenLineage Run & Job Facet Specification ↗](https://openlineage.io/docs/spec/object-model).
- **HL7 FHIR & AI Transparency:** [HL7 FHIR R4 Provenance ↗](https://hl7.org/fhir/R4/provenance.html) and the HL7 AI Transparency Implementation Guide (`AI-Provenance`).
- **WHO SMART Guidelines:** [WHO SMART Guidelines Digital Adaptation Kits & CQL Libraries ↗](https://www.who.int/teams/digital-health-and-innovation/smart-guidelines).
