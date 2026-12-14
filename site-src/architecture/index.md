---
title: "Platform Architecture & Engineering Approach · OpenClinAI"
description: "How OpenClinAI structures clinical applications, context engines, deterministic checks, small decision models, and reproducible evaluation across open-weight deployments."
canonical: "https://openclinai.org/architecture/"
subnav_active: "overview"
kicker: "Platform Architecture · Engineering Approach"
h1: "How OpenClinAI structures clinical AI systems"
lead: "Compact open-weight models struggle when handed raw patient exports and single-shot prompts. OpenClinAI separates deterministic record preparation, narrow verification, generative synthesis, and offline evaluation into distinct system roles."
meta_line: "Standards & auditability deep dive: [Clinical AI & Observability Standards →](/architecture/standards/index.html) · Live evidence: [Evaluation Reports ↗](https://reports.openclinai.org/)"
breadcrumbs:
  - "Architecture"
decision_title: "Four durable engineering boundaries"
decision_items:
  - "**Plain code before generation.** Python and Java pipelines normalize records, anchor dates, and compute lab trajectories before calling a language model."
  - "**Label findings rather than silent rewrites.** Runtime checks surface specific date, citation, or support findings to the clinician without silently rewriting clinical prose."
  - "**One audit receipt across runtime and evaluation.** Every turn mints a shared trace identifier that links application audit logs, runtime telemetry, and offline evaluation scores."
  - "**Offline reports remain self-contained.** Evaluation reports rebuild strictly from captured run artifacts without querying live databases or model hosts."
toc_more: "External standards: [Standards & Auditability →](/architecture/standards/index.html)"
---

## Tool selection before language generation {#tool-selection}
[kicker: Part 1 · Engineering Progression]
[toc: Tool selection ladder]

Clinical workflows combine deterministic lookups, longitudinal record search, narrow classification, and narrative synthesis. Treating every step as a generative prompt wastes compute and hides preventable errors. OpenClinAI assigns each job to the simplest mechanism that can be tested independently.

| System role | Primary mechanism | Runtime budget | Failure surface |
| --- | --- | --- | --- |
| Record normalization | Deterministic Python or Java | Milliseconds | Schema drift |
| Context retrieval | Indexed search and condensation | Tens of milliseconds | Omitted older notes |
| Narrow gating | Small bidirectional encoder | Under 50 milliseconds | Threshold calibration |
| Clinical synthesis | Open-weight generative model | Seconds | Unsupported claims |

::: steps
#### Deterministic normalization and temporal anchoring [Step 1 · Plain Code]
Clinical code resolves patient identifiers, deduplicates repeated prescriptions, anchors relative dates to the encounter timestamp, and computes chronological lab trends.

#### Scoped retrieval and structural condensation [Step 2 · Search & Condense]
`QueryStore` and the FHIR condenser fit multi-year charts into bounded token budgets while emitting an explicit completeness manifest for omitted history.

#### Fast claim and admission checks [Step 3 · Small Encoder]
Compact single-pass classifiers score record relevance and sentence-level claim support without paying the latency cost of a second generative call.

#### Grounded synthesis with inspectable findings [Step 4 · Generative Model]
The generative model drafts an answer with bracketed source tags, while post-generation rules attach concrete review findings for clinician inspection.
:::

## Platform topology across three clinical workflows {#platform-topology}
[kicker: Part 2 · System Topology]
[toc: Clinical workflows & engines]

Three clinical and public-health applications share our runtime patterns while respecting each host system's authorization boundary. Point-of-care EHR search and population SQL reporting route through [Med Agent Hub](/med-agent-hub/index.html). Patient-mediated health summaries run through the standalone [WA Health Summary engine](/wahs/architecture/index.html) behind per-user FHIR authorization.

```text
Clinical Applications              Runtime AI Engines               Model & Audit Plane
─────────────────────              ──────────────────               ───────────────────
OpenMRS ChartSearchAI  ─────────►  Med Agent Hub                    Local llama-router / vLLM
  QueryStore + O3 UI                 quick & verified modes           Gemma 4, MedGemma, Qwen3
                                     R1–R10 temporal & ref checks              │
Catalyst SQL Workbench ─────────►    TurnTrace receipt                         ▼
  OpenELIS & OpenMRS                 POST /v1/medlog/feedback       Two-Tier Trace & Audit
                                                                      1. trace.jsonl detail store
WA Health Summary      ─────────►  wahs-engine                        2. MedLog v0.1 event index
  Keycloak + fhir-auth               3-tier FHIR condenser            3. Offline Validation Harness
```

| Workflow | Host system | Runtime engine | Grounding target |
| --- | --- | --- | --- |
| [ChartSearchAI](/chartsearchai/index.html) | OpenMRS O3 | `med-agent-hub` | `QueryStore` record UUIDs |
| [Catalyst](/catalyst/index.html) | OpenELIS and Superset | `med-agent-hub` | Read-only SQL schemas |
| [WA Health Summary](/wahs/index.html) | HAPI FHIR R4 | `wahs-engine` | Scoped FHIR `Type/id` |

## Execution modes and runtime checks {#execution-modes}
[kicker: Part 3 · Runtime Pipeline]
[toc: Execution modes & checks]

Published literature on small language models shows that same-model self-correction rarely improves accuracy without external grounding signals. Asking an unanchored critic model to rewrite an answer adds latency and can introduce new clinical errors. Our runtime pipelines therefore separate fast deterministic checks from optional cross-model verification, and both modes only attach findings rather than regenerating clinical prose.

::: cards-2
#### [Default Path] `quick` mode
Runs context preparation, single-pass answer generation, deterministic temporal and unit checks (`R1`–`R10`), and UUID citation resolution. Designed for interactive clinic latency on single-GPU servers without a second generative call.

#### [Audited Path | secondary] `verified` mode
Adds an independent reviewer pass, narrow claim-to-record support checks, and optional background elaboration. Surfaces specific verification findings alongside cited records so clinicians see which statements warrant closer inspection.
:::

> **Design goal rather than guarantee.** Abstaining when records are absent, preserving exact units, and citing faithful evidence are evaluated design goals. Their reliability depends on the selected model, context budget, and prompt profile, which we measure continuously across held-out scenarios.

## Connecting runtime execution to the Validation Harness {#evaluation-loop}
[kicker: Part 4 · Verification Loop]
[toc: Runtime-to-harness loop]

A clinical AI engine and its evaluation runner should share trace identifiers without collapsing into one monolith. Runtime engines own clinical execution and emit standardized audit receipts. The [Validation Harness](/validation-harness/index.html) drives real application interfaces from the outside and grades captured outputs across four verification layers.

| Verification layer | Evaluator mechanism | Primary output | Runtime dependency |
| --- | --- | --- | --- |
| Layer 1 | Deterministic Python, SQL, CQL | Exact rule pass rates | Offline artifact check |
| Layer 2 | Pinned bidirectional encoder | Claim support scores | Local model weights |
| Layer 3 | Blinded cross-family LLM jury | Multi-axis clinical rubric | External judge APIs |
| Layer 4 | Blinded human adjudication | Calibrated confidence intervals | Structured review packets |

When `MedLog` audit logging is enabled during an evaluation run, the harness attaches scenario expectations and judge rubric scores back to the exact runtime output identifier as external evaluation events. Full schema details and privacy redaction rules live on [Standards & Auditability](/architecture/standards/index.html).

## Hardware tiers for open-weight deployment {#deployment-tiers}
[kicker: Part 5 · Deployment Reality]
[toc: Hardware & deployment tiers]

Health facilities vary widely in connectivity, power stability, and compute budgets. Model profiles decouple clinical workflow logic from serving hardware so the same evaluation suite can compare local clinic servers against regional inference hubs.

| Deployment tier | Typical hardware | Target concurrency | Recommended engine mode |
| --- | --- | --- | --- |
| Edge workstation | Single 24 GB GPU or Apple Silicon | 1 to 2 active sessions | `quick` mode with 4B to 12B |
| Hospital GPU server | 48 GB to 141 GB GPU server | 4 to 8 active sessions | `quick` or `verified` with 12B to 27B |
| Regional inference hub | Multi-GPU `vLLM` cluster | 8 or more active sessions | Full profile matrix with redaction |

## Dig deeper and primary references {#references}
[kicker: Part 6 · References]
[toc: Dig deeper & references]

- **External standards & audit trail:** [Clinical AI & Observability Standards](/architecture/standards/index.html) covers `MedLog v0.1`, OpenTelemetry GenAI, W3C `traceparent`, HL7 `AI-Provenance`, and PHI redaction modes.
- **Engine & harness deep dives:** Explore [Med Agent Hub](/med-agent-hub/index.html), [WA Health Summary Architecture](/wahs/architecture/index.html), [Validation Harness](/validation-harness/index.html), and [Post-Training & Decision-Layer Experiments](/experiments/index.html).
- **Small-model verification literature:** Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet*, ICLR 2024; Kamoi et al., *When Can LLMs Actually Correct Their Own Mistakes?*, TACL 2024; Tang et al., *MiniCheck: Efficient Fact-Checking of LLMs on Grounding Documents*, EMNLP 2024.
- **Universal medical AI logging:** Noori et al., *A universal log for medical AI*, Nature 2026 ([doi:10.1038/s41586-026-11510-7](https://doi.org/10.1038/s41586-026-11510-7)).
