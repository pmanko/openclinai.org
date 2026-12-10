# WA Health Summary (WAHS) specification and roadmap

Patient-mediated clinical summarization, cross-source FHIR R4 reconciliation, and citation-grounded Q&A developed in collaboration with UW CIRG and the Washington State Department of Health for the ONC/ASTP EHIgnite Phase 2 initiative.

## Architecture and public references

- **Public WAHS pages:**
  - [WAHS Project Overview](../landing/wahs/index.html): scope, standards backing (HL7 FHIR IPS / ISO 27269, US Core R4, SMART Health Links, HL7 AI Transparency on FHIR `AI-Provenance`, 42 CFR Part 2, WA My Health My Data Act), and demo videos.
  - [WAHS Architecture & Builder Reference](../landing/wahs/architecture/index.html): service-to-service topology, zero-privilege `fhir-auth` bundle assembly, verbatim-first condensation, OpenAI `/v1` wire contract, and `wahs_extensions/` modular enrichers.
  - [WAHS AI Strategy](../landing/wahs/llm-strategy/index.html): patient workflows, GPU KV-cache reuse, evaluation methodology, and governance boundaries.
  - [WAHS Mobile Prototype Walkthrough](../landing/wahs/walkthrough/index.html) and [WAHS Research Sandbox Guide](../landing/wahs/sandbox/index.html) ([sandbox shell](../wahs/demo/index.html)).
- **Umbrella protocols:** [Architecture boundaries](architecture.md) and [Blind multi-judge protocol](judging.md).
- **Latest published H200 benchmark packets (`reports.openclinai.org`):**
  - [Baseline `wahs-engine` vs. Direct LLM](../reports/2026-11-26-wahs-baseline-engine-vs-direct-eval/index.html)
  - [Condensation Budget Sweep](../reports/2026-11-26-wahs-condensation-budget-sweep-eval/index.html)
  - [32k Modular Enrichers Ablation](../reports/2026-11-26-wahs-32k-modular-enrichers-ablation-eval/index.html)
  - [16k Tier-2 Retrieval Recovery](../reports/2026-11-26-wahs-16k-tier2-retrieval-recovery-eval/index.html)
  - [128k Decoded Raw vs. Condensed FHIR](../reports/2026-11-26-wahs-128k-decoded-raw-vs-condensed-eval/index.html)

## Core architectural invariants

1. **Zero-privilege `fhir-auth` star-graph assembly:** Standalone `wahs-engine` holds zero HAPI admin credentials; it forwards the caller's Keycloak `Authorization: Bearer <jwt>` through `fhir-auth` (`jwt-proxy`), walks `MasterPatient.link[]` across paginated `Patient/{id}/$everything` datasets, applies optional `wahs.chart_scope` and `<5 KB` `overlay_resources`, and caches per `(verified_sub, datasets_fingerprint, scope_hash)` with `meta.lastUpdated` revalidation and `1800s` TTL.
2. **Dual-boundary OpenAI `/v1/chat/completions` contract:** Web (`shl-ips` `/api/health-chat`) and mobile companion BFFs connect northbound over standard OpenAI SSE (receiving trailing `x_wahs` provenance and HL7 `AI-Provenance`), while `wahs-engine` connects southbound (`LLM_BASE_URL`) to any OpenAI-compatible open-weight inference host (`LiteLLM`, `Ollama`, `llama-server`, `vLLM`).
3. **Verbatim-first condensation & prefix-cache-safe enrichers:** Pure-stdlib `wahs_core` emits full `Tier 0` verbatim when a chart fits `context_window - exact_turn_overhead` (measured with offline `gemma4` / `o200k_base` tokenizers), folds repeated series and water-fills clinical notes only when over budget, and emits `[2] Completeness Manifest`. Opt-in `wahs_extensions/` enrichers (`temporal`, `terminology_kb` backed by offline `CIEL` + `RxNorm/ATC/CVX/LOINC` SQLite, `note_rag`, `overflow_lookup`, `guideline_kb`) append strictly to `messages[-1]` so `messages[0]` remains byte-identical in GPU KV cache.
4. **Decoupled runtime and evaluation:** `wahs-engine` carries zero runtime dependency on `med-agent-hub`; `clinical-ai-validation-harness` (`configs/wahs/`) evaluates `wahs-engine` directly over HTTP with blind dual-judge scoring.

---

## What is done

- [x] **Standalone `wahs-engine` middleware & modular `wahs_extensions/` shelf:** Pure-stdlib `wahs_core` extraction/condensation, `WAHSBundleAssembler`, `profiles.yaml`, file-backed prompts, offline `CIEL` + public-standards `terminology_kb`, and `num_ctx=65536` warm KV pinning (`0.86s` warm web TTFT on `Gemma 4 26B`).
- [x] **Unified `/api/health-chat` client integration & cloud deployment:** Full-stack WAHS cloud deployment (`compose/wahs-cloud/docker-compose.yml`), unified `HealthChat` route (`/api/health-chat`) supporting `wahs-engine` and direct gateway comparison across web and mobile prototypes, and isolated `wahs-sandbox-engine` backing `wahs-demo.openclinai.org` with live 64k stream smoke verification.
- [x] **Controlled H200 benchmarks & public documentation:** Five blind dual-judged H200 ablation studies published on `reports.openclinai.org` across `Gemma 4` (`E4B`, `12B`, `26B`), `Qwen 3`, and `Llama 3.1` (`0` confirmed harms on `Gemma 4 26B` + Core enrichers), alongside the 5-page `/wahs/` technical reference suite.

---

## What is open

- [ ] **Shared dev/test compose integration & GPU operational hardening:** Package `wahs-engine` and multi-source HAPI seeding for shared CIRG compose environments, verify `jwt-proxy` multi-page `$everything` security tags and live dataset-replace cache invalidation, and confirm zero PHI prompt logging (`store_prompts_in_spend_logs: false`) plus single-model KV residency on shared GPU hosts.
- [ ] **Declarative IPS summary-selection & record-reconciliation skills:** Add `ips-builder` (topic-grouped resource selection proposals and sensitive-item review for deterministic HL7 IPS creation on `/share`, without LLM-authored raw FHIR JSON) and `record-reconcile` (deterministic ingredient, stage, and vaccine candidate grouping paired with non-mutating *Discuss with provider* / *Exclude* UI callback proposals, expanding compact `[N]` citations into verified FHIR `resourceType/id` arrays).
- [ ] **Cross-lingual Q&A & scope-boundary evaluation:** Evaluate non-English patient Q&A (starting with Spanish queries over English FHIR records) and positive-framing / data-layer scope guardrails against an extended outlier scenario pack ahead of usability testing and the ONC/ASTP EHIgnite Phase 2 demonstration.
- [ ] **Single-pass enrichment vs. bounded tool-calling ablation & large-chart stress testing:** Benchmark pre-computed single-pass skill enrichment against bounded model tool-calling, run a post-prompt-update H200 spot-check, and stress-test `>100 MB` / de-identified partner WAHS summaries as available.
- [ ] **Optional selective-disclosure & administrative-resource extensions (parked pending scope):** Cryptographic `sd-fhir` (`sd-hash`) selective-disclosure bundle export and optional `Coverage` / `SupplyDelivery` inclusion for billing or DME questions.
