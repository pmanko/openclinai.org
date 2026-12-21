---
title: "Platform Architecture · OpenClinAI"
description: "How OpenClinAI connects clinical applications, stateless runtime engines, open-weight model hosts, and offline evaluation across a six-step clinical turn."
canonical: "https://openclinai.org/architecture/"
subnav_active: "overview"
kicker: "Platform Architecture · Overview"
h1: "How OpenClinAI fits together"
lead: "OpenClinAI prepares clinical records and checks claims in plain code around open-weight language model calls. Clinical applications enforce user access, stateless engines run context assembly and verification, and an external harness grades captured runs offline."
meta_line: "Next: [Standards & Auditability →](/architecture/standards/index.html) · Sandbox: [Clinical Sandbox & Datasets →](/architecture/sandbox/index.html) · Live benchmarks: [Evaluation Reports ↗](https://reports.openclinai.org/)"
breadcrumbs:
  - "Architecture"
toc_more: "Wire & audit contracts: [Standards & Auditability →](/architecture/standards/index.html)"
---

## System map {#system-map}
[toc: System map]

Three clinical applications sit in front of stateless runtime engines and portable open-weight model servers. Underneath the request path, engines record a two-tier trace while the Validation Harness exercises the exact same application and engine endpoints from outside.

::: svg system-map.svg | OpenClinAI system map across clinical applications, runtime engines, open-weight model hosts, and offline evaluation | Numbers 1 through 6 trace one clinical question from user request to post-hoc clinician feedback or offline evaluation.

| Layer | Components | What it owns | Deep dive |
| --- | --- | --- | --- |
| Clinical applications | ChartSearchAI, Catalyst, WA Health Summary | User authorization, conversation state, source drawers | [ChartSearchAI](/chartsearchai/index.html) · [Catalyst](/catalyst/index.html) · [WAHS](/wahs/index.html) |
| Runtime engines | Med Agent Hub, `wahs-engine` | Record normalization, token budgeting, claim checks | [Med Agent Hub](/med-agent-hub/index.html) · [WAHS Architecture](/wahs/architecture/index.html) |
| Model hosts | `llama-router`, `vLLM`, `Ollama` | Generative synthesis and small single-pass encoders | [Post-Training & Lab](/experiments/index.html) |
| Evaluation & reports | Validation Harness, report viewer | External test runs, blind judging, offline reports | [Validation Harness](/validation-harness/index.html) |

## Six steps of a clinical turn {#turn-lifecycle}
[toc: Six steps of a turn]

Every patient-chart question or analytical turn follows six ordered steps. Plain Python and Java handle record preparation and deterministic rule checks so the language model focuses on grounded synthesis.

::: steps
#### Request and authorization [Step 1 · Application]
The host application verifies the signed-in clinician or patient session and forwards the question with a distributed trace header.

#### Record preparation in code [Step 2 · Engine]
`QueryStore` or the FHIR condenser normalizes records, anchors relative dates, folds repeated labs, and fits the token budget while logging omitted counts.

#### Grounded draft [Step 3 · Model Host]
The engine calls an open-weight model over a standard OpenAI `/v1/chat/completions` interface to draft an answer with bracketed `[N]` citations.

#### Deterministic and narrow checks [Step 4 · Engine]
Temporal and unit rules (`R1`–`R10`), optional small encoders, or cross-model review inspect the draft against retained source records.

#### Cited response and findings [Step 5 · Application]
The application displays the answer alongside clickable source drawers and any review findings, without silently rewriting clinical prose.

#### Clinician rating or harness evaluation [Step 6 · Post-Turn]
Clinicians submit thumbs or text ratings in the application, or the Validation Harness attaches automated and human rubric scores after an experiment.
:::

> **Findings rather than silent rewrites, measured as design goals.** Asking a compact model to rewrite its own clinical prose adds latency and can introduce new errors, so runtime checks surface concrete flags for human inspection instead. Abstaining when records are missing, preserving units, and citing faithful evidence remain design goals that depend on the model and profile and that we measure through evaluation.

## Runtime execution vs. offline evaluation {#evaluation-boundary}
[toc: Runtime vs. evaluation]

Runtime engines and the evaluation runner stay strictly separate. Engines know nothing about benchmark scenarios, judge rubrics, or report formatting. During an experiment, the Validation Harness drives each product's live HTTP or SSE interface, records responses and streaming milestones into a self-contained `<run_dir>`, and runs four verification layers outside the engine.

Because `validate report` compiles static JSON packets strictly from `<run_dir>` files, any published report can be rebuilt offline when model servers and telemetry databases are stopped. Full details on the four verification layers, concurrency goodput, and clinic-to-regional hardware sizing live on the [Validation Harness](/validation-harness/index.html) page.

## How each step leaves a standard record {#standards-bridge}
[toc: Connection to standards]

Each of the six steps above emits an established healthcare or observability record. Sharing one turn identifier and one output event identifier across those records lets EHR audit tables, patient-facing provenance badges, and offline benchmark scores join directly without custom glue schemas.

| Turn step | Runtime action | Standard record emitted |
| --- | --- | --- |
| 1. Request & auth | Question enters the engine | W3C `traceparent` header and MedLog `inference-start` |
| 2. Record prep | Code selects and condenses records | MedLog `internal-artifact` with FHIR `Type/id` pointers |
| 3. Grounded draft | Model generates cited text | OpenTelemetry GenAI prompt and output structure |
| 4. Runtime checks | Rules and verifiers inspect claims | MedLog `internal-artifact` verdicts and WHO SMART CQL |
| 5. Cited response | Application renders answer and sources | MedLog `human-output` joined to HL7 `AI-Provenance` |
| 6. Feedback & eval | Clinician rating or harness score arrives | MedLog `user-feedback` linked to `output_event_id` |

::: cta [Explore Standards & Auditability →](/architecture/standards/index.html) [Inspect Med Agent Hub →](/med-agent-hub/index.html)
