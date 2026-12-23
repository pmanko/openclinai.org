# `openmrs-ai-engine` Extraction Specification

**Stream:** Track A (OpenMRS Packaging & Google AI Closeout) · **Status:** Specification & Initial Scaffold · **Owner:** OpenClinAI umbrella for boundary governance; `openmrs-ai-engine` owns runtime behavior

## 1. Purpose and Repository Boundary

`med-agent-hub` serves as our cross-project research platform across ChartSearchAI,
Catalyst SQL generation (`server/generic_role.py`), multi-agent orchestration
experiments (`mode: "team"`), and Laya verifier post-training. For upstream OpenMRS
adoption and Google AI closeout reporting, the ChartSearchAI clinical reasoning and
context-enrichment runtime extracts into a standalone, OpenMRS-focused repository:
**`openmrs-ai-engine`**.

`openmrs-ai-engine` adopts the same four-package hexagonal layout proven in
`wahs-engine`, preserves byte-for-byte wire compatibility with
[`openmrs-module-chartsearchai` PR #630](https://github.com/openmrs/openmrs-module-chartsearchai/pull/630)
(**zero Java or frontend changes required**), and consolidates medication-safety
checking in-process as a lazy extension pack—eliminating the separate `ddi-service`
container and HTTP hop.

### Non-Pollution and Governance Rules

1. **Zero Research or Sibling-Project Coupling:** `openmrs-ai-engine` contains zero
   references to `OpenClinAI`, `WAHS`, `Catalyst`, `Laya`, thesis/dissertation aims, or
   umbrella publication scripts. CI enforces this boundary via a repository-wide token
   scan on every push and pull request.
2. **OpenMRS Licensing Alignment:** Source code in `openmrs-ai-engine` is licensed
   under **MPL-2.0 with Healthcare Disclaimer** (standard OpenMRS code license,
   Apache-2.0 compatible). Bundled terminology and clinical knowledge packs carry
   explicit upstream attribution manifests (`WHO SMART Guidelines` CC BY-NC-SA 3.0 IGO,
   `CIEL` concept dictionary mappings, and `DDInter 2.0` / `RxNorm` reference tables).
3. **Ongoing Research Separation:** `med-agent-hub` remains active in the OpenClinAI
   umbrella for cross-project experiments; validated ChartSearchAI improvements port
   cleanly into `openmrs-ai-engine` across explicit hexagonal ports.

---

## 2. Four-Package Hexagonal Architecture

Modeled directly on `wahs-engine` (`wahs_core`, `wahs_engine`, `wahs_extensions`,
`wahs_devtools`), `openmrs-ai-engine` isolates pure domain logic from FastAPI transport
and optional knowledge packs:

```text
openmrs-ai-engine/
  pyproject.toml
  Dockerfile
  README.md
  ARCHITECTURE.md
  MIGRATION_CHECKLIST.md
  .github/workflows/ci.yml
  src/
    openmrs_ai_core/          # Pure Python stdlib (`python -S` verified; zero 3rd-party deps)
      __init__.py
      ports.py                # ContextEnricher & MedicationSafetyChecker Protocols + disclosures
      chart_serializer.py     # QueryStore record projection, [1]..[N] ledger & provenance map
      ranked_candidates.py    # Protected-tier & hybrid ranked-candidate budget selection
      temporal.py             # Deterministic clinical date, value, appointment & trend verifier
      table_blocks.py         # Structured clinical table block normalization & ref checking
    openmrs_ai_engine/        # Slim FastAPI runtime, QueryStore client & southbound LLM adapter
      __init__.py
      app.py                  # FastAPI lifespan, auth middleware, /health, /v1/warmup
      routes.py               # /v1/models (+ /models), /v1/chat/completions (+ /chat/stream)
      config.py               # Environment config (QueryStore, southbound provider, enrichers)
      querystore_client.py    # Async OpenMRS QueryStore HTTP client (/patientrecord, /context)
      patient_ledger_cache.py # Bounded in-memory (patient_uuid, version) LRU snapshot cache
      context_assembler.py    # Ledger assembly, exact token budgeting & hexagonal port dispatch
      pipeline.py             # Single-call & staged synthesis, In-Depth pass & Named-SSE stream
      southbound.py           # Unified Ollama / llama.cpp / OpenRouter / Grata / vLLM client
      profiles.py             # Orthogonal {model, execution} compiler (quick/standard/verified)
      profiles.yaml           # Model aliases, context windows & execution mode definitions
      prompt_loader.py        # Live-reloadable system prompt loader
      prompts/                # ChartSearchAI synthesis, citation, coverage & In-Depth prompts
    openmrs_ai_extensions/    # Lazy, opt-in clinical enrichment & safety packs (unloaded if off)
      __init__.py
      who_smart_hiv_kb/       # Coded WHO SMART HIV & primary-care corpus.jsonl enricher
      terminology_kb/         # Lazy CIEL terminology_kb.sqlite.gz + QueryStore concept glossary
      drug_safety_packs/      # In-process DDInter 2.0 + RxNorm + CIEL DDI & allergy checker
    openmrs_ai_devtools/      # Developer & CI utilities (never imported by production runtime)
      __init__.py
      querystore_export.py    # Snapshot export CLI for deterministic offline test fixtures
      seed_demo_slice.py      # Synthetic OpenMRS demo patient seeder & QueryStore reindexer
  tests/
    core/                     # Pure-stdlib unit tests (runnable without site-packages)
    engine/                   # FastAPI wire contract, Named-SSE, cache & southbound tests
    extensions/               # Lazy KB, CIEL SQLite & in-process DDInter 2.0 safety tests
    devtools/                 # Exporter & synthetic fixture smoke tests
```

---

## 3. File-by-File Migration Map (`med-agent-hub` → `openmrs-ai-engine`)

| `med-agent-hub` source path | Target path in `openmrs-ai-engine` | Disposition and refactoring notes |
| --- | --- | --- |
| *(new hexagonal contract)* | `src/openmrs_ai_core/ports.py` | Pure-stdlib `ContextEnricher` and `MedicationSafetyChecker` `Protocol` definitions (`@runtime_checkable`), `EnrichmentDisclosure`, `EnrichmentInput`, `EnrichmentOutput`, and `SafetyCheckOutcome` dataclasses. |
| `server/chart_serializer.py` | `src/openmrs_ai_core/chart_serializer.py` | Direct pure-stdlib port: OpenMRS `QueryDocument` serialization, `[1]..[N]` citation numbering, and source provenance metadata. |
| `server/ranked_candidates.py` | `src/openmrs_ai_core/ranked_candidates.py` | Direct pure-stdlib port: preserves QueryStore protected tiers and hybrid diversity selection under ceiling budgets. |
| `server/temporal.py` | `src/openmrs_ai_core/temporal.py` | Direct pure-stdlib port: deterministic date/value binding, malformed-date rejection, last-visit, appointment, and trend checks. |
| `server/team.py` (`_normalize_product_blocks`) | `src/openmrs_ai_core/table_blocks.py` | Extract pure-stdlib structured table normalization, empty-column pruning, and cell citation validation out of `team.py`. |
| `server/main.py` | `src/openmrs_ai_engine/app.py` | Slimmed FastAPI app factory (`create_app()`): retains Bearer API-key auth, CORS + Private Network headers, `/health`, and background warmup; drops `generic_role_router` and `validate_catalyst_query_profiles()`. Replaces `psutil` RSS probe with stdlib `resource.getrusage` + `/proc/self/statm` so `psutil` is no longer a runtime dependency. |
| `server/openai_compat.py` | `src/openmrs_ai_engine/routes.py` | Preserves `GET /v1/models` and `POST /v1/chat/completions` (streaming Named-SSE + buffered JSON), and registers explicit route aliases `GET /models`, `POST /chat/stream`, `POST /v1/warmup`, and `POST /warmup`. |
| `server/config.py` + `server/model_provisioner.py` + `server/router_memory.py` | `src/openmrs_ai_engine/config.py` & `src/openmrs_ai_engine/southbound.py` | Consolidates southbound inference transport across **Ollama** (`/api/pull` + `/v1/chat/completions`), **llama.cpp** (`llama-server` / `llama-router` with `/tokenize`, `/slots`, and byte-budget LRU eviction), **OpenRouter**, and **Grata / vLLM** OpenAI-compatible endpoints. Supports both `OPENMRS_AI_*` and legacy `HUB_*` / `LLM_*` env vars during cutover. |
| `server/querystore_client.py` | `src/openmrs_ai_engine/querystore_client.py` | Direct port of async `httpx` client for `/ws/rest/v1/querystore/patientrecord`, `/context`, and `/indexingstatus`. |
| `server/patient_ledger_cache.py` | `src/openmrs_ai_engine/patient_ledger_cache.py` | Direct port of bounded in-memory per-patient snapshot cache with conditional freshness revalidation and no stale-on-error fallback. |
| `server/context_sources.py` | `src/openmrs_ai_engine/context_assembler.py` | Replaces direct `kb.py`, `terminology.py`, and HTTP `ddi_client.py` imports with dynamic hexagonal `ContextEnricher` and `MedicationSafetyChecker` registry lookup (`OPENMRS_AI_ENABLED_ENRICHERS`). |
| `server/engine.py` + ChartSearchAI stages from `server/team.py` | `src/openmrs_ai_engine/pipeline.py` | Extracts single-call and 2-stage ChartSearchAI execution (`answer_synth`, deterministic temporal/citation gate, optional generative `review`, and capability-gated `indepth` pass). Drops multi-agent `team` Specialist/Orchestrator debate loops. |
| `server/levels_loader.py` + `server/levels.yaml` + `server/prompt_loader.py` | `src/openmrs_ai_engine/profiles.py`, `profiles.yaml`, `prompt_loader.py` | Retains orthogonal `{model, execution}` compilation (`quick`, `standard`, `fast_checked`, `verified`) and model aliases (`gemma-4-12b`, `gemma-4-26b`, `gemma-4-e4b`, `qwen-3.5-9b`); removes Catalyst query profiles and legacy low-level research legs. |
| `server/prompts/synthesis*.txt`, `validation*.txt`, `review*.txt` | `src/openmrs_ai_engine/prompts/` | Copies only ChartSearchAI clinical answer, table-schema, citation-grounding, and In-Depth prompts. |
| `server/kb.py` + `server/kb_data/corpus.jsonl` | `src/openmrs_ai_extensions/who_smart_hiv_kb/` | Lazy `ContextEnricher` plugin serving coded WHO SMART HIV & primary-care recommendations (`chart_kb_guideline` `KnowledgeReference` items). |
| `server/terminology.py` + CIEL SQLite builder | `src/openmrs_ai_extensions/terminology_kb/` | Lazy `ContextEnricher` plugin combining QueryStore concept metadata extraction with an optional compressed `terminology_kb.sqlite.gz` CIEL/SNOMED/LOINC lookup pack (`sqlite3` read-only URI / in-memory). |
| `ddi_service/app.py` + `ddi_service/data/` + `server/drug_safety.py` | `src/openmrs_ai_extensions/drug_safety_packs/` | **In-process consolidation:** ports the DDInter 2.0 + RxNorm + CIEL substance resolver, FDC expansion (`TLD`, `Combivir`, `Kaletra`, `Co-trimoxazole`, `RHZE`), and cross-reactivity group evaluator directly into an in-process `MedicationSafetyChecker` extension, retiring `server/ddi_client.py` and the standalone `:8082` `ddi-service` container. |
| `server/querystore_export.py` | `src/openmrs_ai_devtools/querystore_export.py` | Developer CLI (`openmrs-ai-export-chart`) for exporting QueryStore snapshots. |

### Explicitly Excluded `med-agent-hub` Artifacts (Retained Only in Research Platform)

- `server/generic_role.py`, `server/prompts/catalyst-query-generate.txt`, and `server/prompts/catalyst-query-review.txt` (Catalyst SQL workbench integration).
- `server/prompts/medical_expert.txt`, `server/prompts/orchestrator.txt`, and multi-agent `mode: "team"` specialist loops in `server/team.py`.
- `server/ddi_client.py` and the separate `ddi_service/` FastAPI container entrypoint (superseded by in-process `openmrs_ai_extensions.drug_safety_packs`).
- Experimental conformance adapters and PhD/Laya ablation test harnesses under `tests/`.

---

## 4. Wire Compatibility with `openmrs-module-chartsearchai#630`

`openmrs-ai-engine` implements the exact Hub wire contract documented in our
[OpenMRS provider interface reference](../docs/openmrs-provider-interface.md) so
`HubClinicalAnswerProvider`, `HubProfileService`, and `HttpHubStreamTransport` in
`openmrs-module-chartsearchai#630` work unmodified:

### HTTP Endpoints

| Endpoint | Method | Purpose and caller |
| --- | --- | --- |
| `/health` (alias `/healthz`) | `GET` | Unauthenticated container readiness probe returning `{"status": "healthy", "uptime_seconds": ..., "engine": "openmrs-ai-engine"}`. |
| `/v1/models` (alias `/models`) | `GET` | Derived by `HubProfileService` from `chartsearchai.hub.endpointUrl`; returns OpenAI `list` envelope plus `execution_modes` (`quick`, `standard`, `fast_checked`, `verified`) and sanitized southbound `backend` reachability metadata. |
| `/v1/chat/completions` (alias `/chat/stream`) | `POST` | Primary turn execution endpoint called by `HttpHubStreamTransport` (`chartsearchai.hub.endpointUrl` ends in `/v1/chat/completions`). Accepts `model`, `messages`, `stream`, `patient`, `execution` (including `indepth: true/false`), and `context` (`require_product_profile`). |
| `/v1/warmup` (alias `/warmup`) | `POST` | Asynchronous `202 Accepted` prewarm hook accepting `{"patient": "<uuid>", "model": "<alias>"}` to warm `PatientLedgerCache` from QueryStore and preload local Ollama/llama.cpp weights. |

### Named-SSE Event Stream

When `stream: true` is sent on a staged execution mode (`POST /v1/chat/completions` or
`POST /chat/stream`), `openmrs-ai-engine` emits `text/event-stream` with periodic `: hb`
keepalive comments and the exact event sequence expected by
`HubClinicalAnswerProvider.handleWire`:

1. `event: reasoning_delta` — optional model thinking chunks prior to answer synthesis.
2. `event: answer_delta` — incremental direct-answer text deltas (`{"delta": "..."}`).
3. `event: answer_done` — complete direct-answer envelope (`answer`, `blocks`, `references`, `answerValidation`, `safetyStatus`, `safetyCheck`).
4. `event: answer_validation` / `event: evidence_updated` — deterministic temporal/citation verification updates and resolved `[1]..[N]` reference cards (including `knowledgereference` WHO guideline URLs and `drug_reference` items).
5. `event: indepth_pending` → `event: indepth_done` (or `event: indepth_error`) — emitted when `execution.indepth` is `true` (toggled live via `AC-D1` in `openmrs-esm-chartsearchai`).
6. `event: done` — terminal settled `AnswerEnvelope` closing the turn cleanly (`event: error` with normalized `code`, `source`, `message` on upstream or context failures).

---

## 5. Docker Compose Cutover (`openmrs-contrib-ansible-docker-compose#81`)

In the `files/emr-3-ai-hub/` Reference Application 3 Docker Compose stack
([`openmrs-contrib-ansible-docker-compose#81`](https://github.com/openmrs/openmrs-contrib-ansible-docker-compose/pull/81)):

1. **Single Engine Service Replaces Two Containers:** Replace the `med-agent-hub` and
   `ddi-service` service blocks in `docker-compose.yml` with a single non-root
   `openmrs-ai-engine` container (`port 8080`, memory-bounded, read-only rootfs with
   `/tmp`).
2. **Zero-Code Endpoint Switch:** Update `CHARTSEARCH_HUB_ENDPOINT_URL` in
   `docker-compose.yml` and `config/configure-openmrs.py` default from
   `http://med-agent-hub:8080/v1/chat/completions` to
   `http://openmrs-ai-engine:8080/v1/chat/completions` (retaining `med-agent-hub` as a
   Docker network alias on `openmrs-ai-engine` during rolling upgrades so existing
   `.env` files continue to resolve without downtime).
3. **In-Process Safety Pack:** Enable `OPENMRS_AI_ENABLED_ENRICHERS=terminology_kb,who_smart_hiv_kb,drug_safety_packs`
   directly on `openmrs-ai-engine`; remove `DDI_SERVICE_URL` and port `:8082`.

---

## 6. CI Gates and Verification Checklist

Every pull request in `openmrs-ai-engine` enforces four automated checks in
`.github/workflows/ci.yml`:

1. **Pure-Stdlib Core Boundary Gate (`python -S`):**
   ```bash
   PYTHONPATH=src python -S -c "import sys, openmrs_ai_core; assert 'site' not in sys.modules and 'openmrs_ai_extensions' not in sys.modules and 'openmrs_ai_engine' not in sys.modules"
   ```
2. **Lazy Extension Isolation Gate:**
   ```bash
   python -c "import sys; from openmrs_ai_engine.app import create_app; create_app(); assert 'openmrs_ai_extensions' not in sys.modules"
   ```
3. **Repository Hygiene & Attribution Gate:** Verifies zero matches for `openclinai`,
   `wahs`, `catalyst`, `laya`, or thesis terminology across all tracked files.
4. **Unit & Wire-Contract Suite:** Runs `pytest` over `tests/core`, `tests/engine`
   (`/health`, `/v1/models`, `/v1/chat/completions`, `/chat/stream`, `/v1/warmup`),
   `tests/extensions`, and `tests/devtools`.

See [OpenMRS evaluation packaging](openmrs-eval-packaging.md) for the companion
`clinical-ai-validation-harness` slim-core split and `openmrs-chartsearchai-evals`
repository specification, and [OpenMRS contribution delivery](openmrs-contribution.md)
for cross-repository acceptance tracking.
