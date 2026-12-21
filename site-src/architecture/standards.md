---
title: "Clinical AI & Observability Standards · OpenClinAI"
description: "How OpenClinAI maps each step of a clinical turn onto MedLog v0.1, OpenTelemetry GenAI, W3C Trace Context, OpenLineage, HL7 FHIR R4, HL7 AI-Provenance, and WHO SMART Guidelines."
canonical: "https://openclinai.org/architecture/standards/"
subnav_active: "standards"
kicker: "Platform Architecture · Standards & Auditability"
h1: "Standards across a clinical turn"
lead: "Every step on the architecture overview emits a published healthcare or observability record. Sharing one distributed trace header and one output identifier lets EHR audit tables, patient provenance badges, and evaluation scores join without custom translation layers."
meta_line: "Back to system overview: [Platform Architecture →](/architecture/index.html) · Worked readout: [MedLog + Gemma 4 12B Report ↗](https://reports.openclinai.org/2026-12-14-medlog-hub-gemma4-12b-validation/)"
breadcrumbs:
  - label: "Architecture"
    href: "/architecture/index.html"
  - "Standards & Auditability"
toc_more: "System overview: [Platform Architecture →](/architecture/index.html)"
---

## Standards used and where they apply {#standards-map}
[toc: Standards by role]

OpenClinAI assigns one published specification to each interoperability boundary rather than wrapping everything in a custom telemetry schema.

| Standard | What it defines | Turn step | Where OpenClinAI uses it |
| --- | --- | --- | --- |
| [MedLog v0.1 ↗](https://doi.org/10.1038/s41586-026-11510-7) | Four-stage medical AI audit log | Steps 1–6 | Runtime event trail and feedback index |
| [OpenTelemetry GenAI 1.40.0 ↗](https://opentelemetry.io/docs/specs/semconv/gen-ai/) | Model and evaluation attribute names | Steps 3, 5, 6 | `semantic_context` messages and eval scores |
| [W3C Trace Context ↗](https://www.w3.org/TR/trace-context/) | Distributed `traceparent` HTTP header | Steps 1, 5, 6 | Cross-service span correlation |
| [OpenLineage ↗](https://openlineage.io/docs/spec/object-model) | Parent-to-child job and run facets | Steps 1, 6 | Grouping multi-cell eval runs |
| [HL7 FHIR R4 ↗](https://hl7.org/fhir/R4/provenance.html) | Clinical resource identifiers | Steps 2, 5 | Opaque `ResourceType/id` citations |
| [HL7 AI-Provenance ↗](https://build.fhir.org/ig/HL7/aitransparency/) | Clinical AI disclosure metadata | Step 5 | Patient-facing provenance badge in WAHS |
| [WHO SMART Guidelines ↗](https://www.who.int/teams/digital-health-and-innovation/smart-guidelines) | Computable L2 and L3 clinical logic | Step 4, 6 | Deterministic HIV CQL oracle checks |

## Standard records across the six turn steps {#turn-records}
[toc: Records across six steps]

Introduced by Noori et al. in *Nature* in 2026, [MedLog-system ↗](https://github.com/mims-harvard/MedLog-system) provides a four-endpoint collector backed by OpenTelemetry and ClickHouse. The six turn steps from the [architecture overview](/architecture/index.html#turn-lifecycle) map onto those four endpoints and join external records through `output_event_id`.

::: svg turn-records.svg | MedLog v0.1 four-stage lifecycle and shared output_event_id joins across OpenMRS, WAHS HL7 AI-Provenance, and the Validation Harness | Steps 1 through 5 run asynchronously off the clinical response path; Step 6 attaches either live clinician feedback or post-hoc harness evaluation scores to the same output_event_id.

Joining by shared identifiers keeps each system clean:

- **OpenMRS `ChartSearchAI`:** Copies `medlog_run_id` and `medlog_output_event_id` from the streamed `x_medlog` receipt onto `ChartSearchAuditLog`. When a clinician clicks thumbs-up or leaves a comment, OpenMRS relays it asynchronously to `POST /v1/medlog/feedback` on `med-agent-hub` using its existing Hub connection.
- **WA Health Summary (`wahs-engine`):** Sets `x_wahs.ai_provenance.id` equal to `x_wahs.medlog.output_event_id`, binding the HL7 `AI-Provenance` disclosure and `[N]` `citation_map` directly to the ClickHouse audit row without duplicating citation maps inside MedLog.
- **Validation Harness:** Sends the experiment UUID as `lineage.run_id`, records `x_medlog` in `responses.jsonl`, and attaches post-run rule checks and blinded judge scores via `validate verify-medlog` using OpenTelemetry's `gen_ai.evaluation.result` payload.

## Audit index vs. local diagnostic files {#audit-vs-local}
[toc: Audit index vs. local files]

Stuffing full prompt budgets, raw chart slices, and HTML report packets into a centralized telemetry database creates PHI risk and couples report viewing to live infrastructure. OpenClinAI splits audit indexing from local diagnostic storage.

| Concern | MedLog ClickHouse index | Local `trace.jsonl` & `<run_dir>` |
| --- | --- | --- |
| Primary job | Cross-run governance, lineage, feedback | Stage debugging and offline `v2` reports |
| PHI posture | Redactable to SHA-256 digests | Stored on secured clinic or eval volume |
| Clinical references | Opaque FHIR `Type/id` pointers | Condensed context and claim-level spans |
| Report dependency | Never queried by `validate report` | Complete source for report compilation |

Every MedLog event carries `urn:openclinai:*` URIs (`input_uri`, `artifact_uri`, `output_uri`) that point back to the local artifact store for authorized root-cause review. When `MEDLOG_ENDPOINT` is unset, both `med-agent-hub` and `wahs-engine` disable HTTP emission cleanly with zero change to clinical behavior.

## PHI redaction & live verification {#redaction-and-readout}
[toc: PHI redaction & verification]

Both runtime engines enforce `MEDLOG_CONTENT_MODE` before any telemetry payload leaves the process, keeping every required MedLog v0.1 field valid while stripping clinical prose when redaction is active.

| Payload field | `MEDLOG_CONTENT_MODE=redacted` | `MEDLOG_CONTENT_MODE=full` |
| --- | --- | --- |
| Prompt, answer, comments | `[redacted:sha256:<12hex>:chars=<N>]` | Inline text for synthetic eval audit |
| OTel message arrays | Omitted from `semantic_context` | Included on start and output events |
| Retrieval documents | Document IDs and scores only | Document IDs, scores, and text |
| FHIR references | Opaque `ResourceType/id` pointers | Opaque `ResourceType/id` pointers |
| Default posture | Default in `wahs-engine` and clinics | Default in local `med-agent-hub` dev |

We verified both modes against a live ClickHouse stack: an 8-cell synthetic HIV run on quantized Gemma 4 12B exercised full trace correlation, idempotent `validate verify-medlog` score attachment, and offline `v2` report regeneration after stopping MedLog, while a 13-event redacted run across `med-agent-hub`, clinician feedback relay, and `wahs-engine` confirmed zero clinical text leakage across all ClickHouse columns. Sample size in these verification slices validates end-to-end standards conformance rather than broad clinical benchmark performance.

::: cta [Open the Gemma 4 12B + MedLog Validation Report ↗](https://reports.openclinai.org/2026-12-14-medlog-hub-gemma4-12b-validation/) [Back to Platform Architecture →](/architecture/index.html)
