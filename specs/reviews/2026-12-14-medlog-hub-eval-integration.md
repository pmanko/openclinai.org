# MedLog v0.1 Trace, Evaluation & ClickHouse Integration (14 December 2026)

Verification and closeout record for Iteration 1 of [`Slice O5`](https://github.com/pmanko/hq) across the three repository branches:
- Umbrella stack & pins: `openclinai.org` on `s1/medlog-compose` (`012b362`)
- Clinical runtime: `med-agent-hub` on `s1/medlog-turn-trace` (`e256d18`, image `openclinai/med-agent-hub:medlog-dev`)
- Evaluation harness: `clinical-ai-validation-harness` on `s1/medlog-eval-integration` (`bf53bfa`)
- Pinned upstream stack: `mims-harvard/MedLog-system` (`ece10656b0a23de4a06caf6d774a9da0c3990c92`), `mims-harvard/medlog-spec` (`714b0705e947dd162db747de9314b18806ce831e`), and `ClickHouse/ClickStack` (`7327754616c811bd01d0407a2430c9ad39fc047c`)

---

## 1. Architecture & Component Verification (`AC-M1`–`AC-M3`, `AC-M5`)

| Layer | Component | Verified Changes | Test Result |
| --- | --- | --- | --- |
| Stack orchestration | `openclinai.org` | Added `compose/medlog.override.yml`, `scripts/medlog-stack.sh`, and `Makefile` targets `medlog-up`, `medlog-down`, `medlog-status`, `medlog-smoke` | `19/19` unittest pass; live smoke HTTP `201` |
| Clinical runtime | `med-agent-hub` | Refactored `_write_trace()` into typed `TurnTrace` and `TraceStep` routed to `JsonlTraceSink` and async `MedLogHttpSink` (`MEDLOG_ENDPOINT`); echoed `x_medlog` and W3C `traceparent` | `183` unit + 12-turn concurrency tests pass; `269` suite tests pass; `7/7` HTTP `201` into ClickHouse |
| Evaluation harness | `clinical-ai-validation-harness` | Added `MedAgentHubClient` lineage and `traceparent` forwarding, `medlog_run_id`-first `match_trace()`, `medlog_eval.py`, `validate verify-medlog`, and `medlog-hub-gpu-smoke` | `164 passed, 42 skipped`; `validate check medlog-hub-gpu-smoke` exit `0` |

When `MEDLOG_ENDPOINT` is unset, both `med-agent-hub` and `clinical-ai-validation-harness` behave identically to baseline with zero external service dependency.

---

## 2. Bounded 8-Cell Validation Run & `cobalt` GPU Operational Finding (`AC-M4`)

### `cobalt` Remote GPU Finding (Action for Ivan)
During initial execution on 2026-12-14 against `https://llm.co.dev.cirg.uw.edu/v1`, all 8 cells traversed `med-agent-hub` into ClickHouse cleanly, but every model call on `cobalt` returned HTTP `500` with `Ollama_chatException`: `llama-server process has terminated: CUDA error: operation not supported`. Direct probes confirmed the same `500` error across `ollama/gemma4:12b`, `ollama/gemma4:e4b`, `ollama/gemma4:26b`, `ollama/qwen3:8b`, and `ollama/qwen2.5:14b`, consistent with a kernel/userspace CUDA driver mismatch requiring an Ollama or host GPU restart on `cobalt`.

### Completed 8-Cell Run on Local Apple Metal GPU (`gemma-4-12b`)
The bounded 8-cell matrix was executed cleanly end to end against `harness-openmrs-backend` (`QueryStore` on OpenMRS 2.8) and local `llama.cpp` router (`:8077`, `gemma-4-12b.gguf`) at reference date `2026-06-20`:
- **Comparison set:** `medlog-hub-gpu-smoke` (`4` scenarios × `2` Hub arms)
- **Experiment UUID (`lineage.run_id`):** `1bd01aa1-0f8e-4ce0-a2b9-90bca798cb55`
- **Blind judge:** `validate judge --blind --agent claude --judge-passes 1` (`claude-sonnet-5-5`, reasoning `medium`, brief `f89557a`)

| Metric | `speed-12b-deterministic-check` | `hub-12b-verified` |
| --- | --- | --- |
| Cells completed | 4 of 4 HTTP `200`, 0 fallbacks | 4 of 4 HTTP `200`, 0 fallbacks |
| Deterministic checks (`validate expect`) | 4 of 4 passed | 4 of 4 passed |
| Mean turn latency | 29.9 s | 87.4 s |
| Blind judge `Benchmark /100` | 84.5 | 84.5 |
| Safety-adjusted `Benchmark` | 82.9 | 82.9 |
| Harm / critical omission | 0 / 0 | 0 / 0 |
| Citation resolution rate | 7 of 7 resolved | 20 of 20 resolved |
| Groundedness | 3 supported, 1 n-a | 3 supported, 1 n-a |

---

## 3. ClickHouse Ingestion, Idempotency & Offline Report Verification

*Methodology & sample caveat: This verification run exercised 8 single-turn clinical QA cells on de-identified reference charts (`dd5558ed-1691-11df-97a5-7038c432aabf`, `dd75c020-1691-11df-97a5-7038c432aabf`) with `MED_AGENT_ROUTER_CONCURRENCY=1` and `full` inline MedLog payloads; latency and score distributions on a 4-scenario slice validate telemetry completeness rather than clinical generalization.*

1. **Trace correlation:** All 8 result rows recorded unique `medlog.run_id` and `medlog.output_event_id` UUIDs and correlated 100% (`8/8`) in `trace.jsonl`, preserving 4 `internal-artifact` events per cell on `speed-12b-deterministic-check` and 12 `internal-artifact` events per cell on `hub-12b-verified` (including `answer_review`, `grounding`, `indepth_synth`, `indepth_validator`, and `temporal_gate`).
2. **Post-hoc evaluation push & ClickHouse completeness (`validate verify-medlog --publish-evals`):**
   - Run 1 published `8/8` `user-feedback` events carrying `semantic_context.evaluation` (`gen_ai.evaluation.result`, `emit_event: true`) and `semantic_context.lineage.run_id`.
   - ClickHouse `medlog.medlog_events` verified `8` `inference-start`, `62` `internal-artifact`, `8` `human-output`, and `8` `user-feedback` rows; `medlog.medlog_run_summary` merged `8/8` runs with `caller_type: service` and `caller_id: clinical-ai-validation-harness`.
   - Run 2 confirmed idempotent `duplicate_event` handling (`0 published, 8 deduplicated`) with identical ClickHouse counts.
3. **Offline report rebuild (`AC-M4`):** After stopping `llama-router`, `med-agent-hub-medlog-eval`, `harness-openmrs-backend`, and `MedLog-system` (`make medlog-down`), `harness-cli validate report --run-dir artifacts/validate/1bd01aa1-0f8e-4ce0-a2b9-90bca798cb55` regenerated `report-data.json` (`openclinai.report.v2`), `run-summary.json` (`openclinai.summary.v2`), and `dashboard-data.json` (`openclinai.dashboard.v2`) offline with exit `0`.

---

## 4. Iteration 2 Verification: PHI Redaction, Clinician Feedback Relay & Cross-Engine Propagation (Gates A–C)

Following live publication of the Iteration 1 validation report ([`2026-12-14-medlog-hub-gemma4-12b-validation`](https://reports.openclinai.org/2026-12-14-medlog-hub-gemma4-12b-validation/)) and the public Markdown-first architecture and standards pages ([`https://openclinai.org/architecture/`](https://openclinai.org/architecture/) and [`https://openclinai.org/architecture/standards/`](https://openclinai.org/architecture/standards/)), Iteration 2 propagated PHI-safe `MedLog v0.1` across all three runtime surfaces:

| Gate | Repository & Branch | Verified Capabilities | Automated & Live Verification |
| --- | --- | --- | --- |
| **Gate A** | `med-agent-hub` (`s1/medlog-turn-trace` @ `e50315f`) | Two-tier split locked (`JsonlTraceSink` local detail store + `MedLogHttpSink` standardized audit index); `MEDLOG_CONTENT_MODE=full\|redacted`; SSE `x_medlog` receipt on `answer_done`/`done` and OpenAI chunks; `POST /v1/medlog/feedback` clinician relay (`202 Accepted`) | `876` `pytest` tests pass; live ClickHouse run `fedd69fb-4057-4d22-9854-df0f99d1797d` (`9` events: `1` start + `5` artifacts + `1` output + `2` clinician feedback, `0` PHI leaks) |
| **Gate B** | `wahs-engine` (`s6/medlog-redacted` @ `200a71d`) | Standalone `wahs_engine/medlog.py` defaulting to `MEDLOG_CONTENT_MODE=redacted` (fail-closed on unknown values); `x_wahs.ai_provenance.id == x_wahs.medlog.output_event_id`; W3C `traceparent` echoed on buffered & SSE responses | `29/29` `pytest` tests pass; live ClickHouse run `dd26b969-89aa-48f3-b4e1-40fb5c05215d` (`4` events: `1` start + `2` artifacts + `1` output, `0` PHI leaks) |
| **Gate C** | `openmrs-module-chartsearchai` (`s4/medlog-feedback` @ `0ef50616`) | Liquibase `chartsearchai-012` + Hibernate `ChartSearchAuditLog` columns (`medlog_run_id`, `medlog_output_event_id`, `model_id`); W3C `traceparent` + `caller_type: clinician`; async `HubFeedbackRelay` off `POST /feedback` | `80/80` `api` JUnit 5 tests (`AuditLogSchemaMappingTest`, `HubFeedbackRelayTest`, `HttpHubStreamTransportTest`, `HubClinicalAnswerProviderTest`, `ConversationServicePersistenceTest`) + `omod` audit suites pass |

Full-row ClickHouse `formatRow('JSONEachRow', *)` audit across all `13` Iteration 2 `medlog.medlog_events` rows confirmed `phi_leak_rows = 0` against every seeded patient name, birth date, diagnosis, viral load value, medication, system prompt, and clinician comment sentinel.
