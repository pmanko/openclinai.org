---
title: Architecture, answer paths, and evaluation methodology.
meta_title: Architecture & Evaluation Methodology · OpenMRS ChartSearchAI · OpenClinAI
description: Technical comparison of ChartSearchAI's built-in Java provider with OpenMRS AI Engine (Med Agent Hub), our /100 blind dual-judge rubric, active-order DDI gating, and reproducible CLI workflow.
canonical: https://openclinai.org/chartsearchai/comparing-answer-paths/
nav_key: methodology
breadcrumb_leaf: Architecture & Methodology
kicker: Engineering & Benchmark Reference
lead: ChartSearchAI can answer patient-chart questions through its built-in Java provider or delegate orchestration to OpenMRS AI Engine (extracted from Med Agent Hub). This page documents how the two execution paths differ, how our evaluations keep hardware and chart inputs identical across arms, and how the /100 composite benchmark score is computed.
actions:
  - label: View Ranked Model Results →
    href: models.md
    primary: true
  - label: Open Benchmark Suite Repo ↗
    href: https://github.com/pmanko/openmrs-chartsearchai-evals
  - label: Open Clinical AI Engine Repo ↗
    href: https://github.com/pmanko/openmrs-ai-engine
---

## Side-by-Side Execution Paths {#execution-paths}

In both answer paths, OpenMRS enforces user roles and patient-chart permissions, manages session state, reads structured clinical records from `openmrs-module-querystore`, and streams Server-Sent Events (SSE) back to the OpenMRS 3 frontend. The difference lies in how clinical context, timeline math, terminology, and drug-safety rules are assembled around the language model call.

<!-- html:start -->
  <figure class="cs-diagram-figure">
    <div class="cs-diagram-scroll" tabindex="0">
      <svg class="cs-diagram-svg" viewBox="0 0 960 450" role="img" aria-labelledby="paths-title paths-desc" xmlns="http://www.w3.org/2000/svg">
        <title id="paths-title">Built-in ChartSearchAI pipeline compared with OpenMRS AI Engine</title>
        <desc id="paths-desc">A clinician question enters the ChartSearchAI OpenMRS module, which enforces privileges and routes either to the Built-in Java provider (single prompt over QueryStore records) or to OpenMRS AI Engine (patient-invariant KV-cached chart prefix, active vs. expired order computation, CIEL terminology expansion, active-order-gated DDInter 2.0 lookup, WHO guideline retrieval, and deterministic temporal/citation verification). Both call the same shared language model server in controlled parity runs.</desc>
        <defs>
          <marker id="p-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M0,1 L9,5 L0,9 z" fill="#4b2e83" />
          </marker>
          <marker id="p-arrow-gray" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M0,1 L9,5 L0,9 z" fill="#6b7280" />
          </marker>
        </defs>

        <!-- Top Entry -->
        <rect x="230" y="14" width="500" height="58" rx="10" fill="#fcfaff" stroke="#4b2e83" stroke-width="2" />
        <text x="480" y="39" text-anchor="middle" font-size="14.5" font-weight="700" fill="#202124">OpenMRS ChartSearchAI Backend Module</text>
        <text x="480" y="58" text-anchor="middle" font-size="12.5" fill="#5f6368">Checks clinician privileges, audit logs session, and streams SSE frames</text>

        <line x1="330" y1="72" x2="210" y2="104" stroke="#6b7280" stroke-width="1.8" marker-end="url(#p-arrow-gray)" />
        <line x1="630" y1="72" x2="750" y2="104" stroke="#4b2e83" stroke-width="2.2" marker-end="url(#p-arrow)" />

        <!-- Left Column: Built-in -->
        <rect x="40" y="108" width="340" height="36" rx="8" fill="#f5f4f7" stroke="#9ca3af" stroke-width="1.5" />
        <text x="210" y="131" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">Path A · Built-In Java Provider (Bundled)</text>

        <rect x="40" y="158" width="340" height="44" rx="8" fill="#ffffff" stroke="#d9d6df" />
        <text x="210" y="185" text-anchor="middle" font-size="13" fill="#202124">1. Fetch patient records from QueryStore</text>

        <rect x="40" y="214" width="340" height="44" rx="8" fill="#ffffff" stroke="#d9d6df" />
        <text x="210" y="241" text-anchor="middle" font-size="13" fill="#202124">2. Build single prompt (no reference-date timeline)</text>

        <rect x="40" y="270" width="340" height="44" rx="8" fill="#ffffff" stroke="#d9d6df" />
        <text x="210" y="297" text-anchor="middle" font-size="13" fill="#202124">3. Single LLM call &amp; stream answer tokens</text>

        <rect x="40" y="326" width="340" height="44" rx="8" fill="#ffffff" stroke="#d9d6df" />
        <text x="210" y="353" text-anchor="middle" font-size="13" fill="#202124">4. Resolve raw record IDs into reference tiles</text>

        <!-- Center Shared Resources -->
        <rect x="408" y="158" width="144" height="68" rx="10" fill="#f4fbfb" stroke="#006b6b" stroke-width="1.8" />
        <text x="480" y="187" text-anchor="middle" font-size="13.5" font-weight="700" fill="#004f50">QueryStore</text>
        <text x="480" y="207" text-anchor="middle" font-size="12" fill="#5f6368">Full patient ledger</text>

        <line x1="380" y1="182" x2="406" y2="188" stroke="#6b7280" stroke-width="1.5" marker-end="url(#p-arrow-gray)" />
        <line x1="580" y1="182" x2="554" y2="188" stroke="#006b6b" stroke-width="1.8" marker-end="url(#p-arrow)" />

        <rect x="408" y="258" width="144" height="72" rx="10" fill="#ffffff" stroke="#202124" stroke-width="1.8" />
        <text x="480" y="287" text-anchor="middle" font-size="13.5" font-weight="700" fill="#202124">Shared LLM</text>
        <text x="480" y="307" text-anchor="middle" font-size="12" fill="#5f6368">Identical weights</text>

        <line x1="380" y1="292" x2="406" y2="292" stroke="#6b7280" stroke-width="1.5" marker-end="url(#p-arrow-gray)" />
        <line x1="580" y1="292" x2="554" y2="292" stroke="#4b2e83" stroke-width="1.8" marker-end="url(#p-arrow)" />

        <!-- Right Column: OpenMRS AI Engine -->
        <rect x="580" y="108" width="340" height="36" rx="8" fill="#ede9fe" stroke="#4b2e83" stroke-width="2" />
        <text x="750" y="131" text-anchor="middle" font-size="14" font-weight="700" fill="#24133f">Path B · OpenMRS AI Engine (Med Agent Hub)</text>

        <rect x="580" y="158" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="178" text-anchor="middle" font-size="12.5" fill="#202124">1. Patient-invariant system prefix (KV-cache reuse)</text>
        <text x="750" y="194" text-anchor="middle" font-size="12" fill="#5f6368">+ active/expired order math &amp; CIEL glossary</text>

        <rect x="580" y="214" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="234" text-anchor="middle" font-size="12.5" fill="#202124">2. Turn-scoped WHO guidelines &amp; active-order DDI</text>
        <text x="750" y="250" text-anchor="middle" font-size="12" fill="#5f6368">Appended to user turn only when clinically relevant</text>

        <rect x="580" y="270" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="297" text-anchor="middle" font-size="13" fill="#202124">3. Stream synthesis answer (temperature 0.0)</text>

        <rect x="580" y="326" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="353" text-anchor="middle" font-size="13" fill="#202124">4. Deterministic date-window &amp; citation verification</text>

        <!-- Bottom Parity Footer -->
        <rect x="40" y="388" width="880" height="48" rx="8" fill="#f5f4f7" stroke="#d9d6df" />
        <text x="480" y="410" text-anchor="middle" font-size="12.5" font-weight="600" fill="#202124">Controlled Parity Protocol: Both paths receive 100% of the patient&rsquo;s QueryStore records and call the exact same LLM server,</text>
        <text x="480" y="426" text-anchor="middle" font-size="12" fill="#5f6368">isolating clinical context engineering from hardware or model-weight differences.</text>
      </svg>
    </div>
    <figcaption>In controlled comparisons, both paths read the same complete QueryStore chart and call the same model weights on the same server.</figcaption>
  </figure>
<!-- html:end -->

### Architectural Differences That Drive the +4 to +8 Point Quality Lift

| Capability | Built-In ChartSearchAI Provider (`bundled`) | OpenMRS AI Engine (`openmrs-ai-engine` / `Med Agent Hub`) |
| :--- | :--- | :--- |
| **Prompt layout & KV-cache prefix stability** | Rebuilds a single flat prompt on each turn. | Places patient-invariant terminology, compact temporal facts, and 100% of patient chart records (`[1]..[P]`) in `messages[0]` (`system`), keeping a >98% reusable KV-cache prefix across multi-turn conversations (cutting warm GPU TTFT from 16.1s to **1.01s**). |
| **Reference-date & active-order math** | Does not compute relative elapsed durations or end dates from `duration` + `dateActivated`, so expired finite courses or past return-visit dates can be misread as active. | Precomputes explicit order completion windows against the clinic reference date (2026-11-26 in benchmarks) and verifies date windows deterministically after generation. |
| **Drug-drug interaction (DDI) injection** | Naive system-prompt DDI experiments degraded general Q&A quality and were removed upstream. | Gates DDInter 2.0 (~302,000 interaction pairs) strictly to **currently active prescriptions** and places interaction context in the trailing `user` turn rather than polluting the static system prompt. |
| **Clinical terminology & WHO guidelines** | Relies solely on the base model's pretraining knowledge. | Expands OpenMRS/CIEL concept codes and retrieves coded WHO clinical guideline references (such as twice-daily dolutegravir dosing during rifampicin co-treatment). |
| **Multi-turn conversation memory** | Retains turn context only when conversation streaming state is active; historically dropped prior turns in single-call search. | Preserves prior clinical turns cleanly across follow-up questions (`"How many did you list?"`, `"Is that within a normal range?"`). |

> [!NOTE] Design Lesson: Why Unfiltered DDI System Prompting Hurts Clinical Answers
> Both upstream OpenMRS testing and our ablation runs found that dumping raw drug-drug interaction warnings unconditionally into the `system` prompt makes answers **worse**: models hijack unrelated clinical questions (such as an anemia workup) to lecture on hepatotoxicity, or mislabel an already dose-adjusted regimen (TLD + extra evening dolutegravir 50 mg on rifampicin) as "suboptimal." `openmrs-ai-engine` avoids this regression by filtering interactions to active orders, suppressing generic warnings when question intent is unrelated, and appending turn-specific references to the `user` turn so `messages[0]` stays invariant.

## Controlled Benchmark Protocol & Hardware Tiers {#benchmark-protocol}

To make scores comparable across runs without requiring an expensive lab matrix for every model release:

1. **Identical Complete Patient Charts (49k Budget, Zero Excluded Records):** Every evaluated setup receives the complete synthetic patient record (~12k–35k tokens across longitudinal visits) at fixed reference date 2026-11-26, with `temperature = 0.0` and thinking/ scratchpad tokens disabled (`reasoning_effort = "none"`) so latency and output discipline are measured fairly.
2. **Three Representative Deployment Tiers:**
   - **Tier 1 — Institutional GPU Server:** Single NVIDIA H200 slice via Ollama / `llama.cpp` (FP8 / Q8_0 / Q4_K_M, 64k context).
   - **Tier 2 — Offline Clinic Workstation:** Single 64 GB Apple Silicon MacBook (`M5 Pro` Metal unified memory, `llama.cpp` `n_ctx = 65536`, Q4_K_M for 26B–35B and Q8_0 for 12B).
   - **Tier 3 — Hosted OpenAI-Compatible Cloud API:** OpenRouter managed BF16/FP8 open-weight endpoints alongside commercial Gemini 4 Hydrogen, Claude Opus 5.5, and Claude Sonnet 5.5.
3. **Published Quantization Memory Sizing:** Rather than re-benchmarking every GPU SKU, local memory requirements reference published quantization tables (such as [Unsloth GGUF memory guides](https://huggingface.co/unsloth)).

## How the /100 Benchmark Score Is Computed {#scoring-rubric}

Every scenario cell (`model arm × clinical scenario`) is evaluated in two layers:

1. **Deterministic Clinical & Structural Verifiers:**
   - **Temporal Gate:** Checks dates and relative windows (`past 6 months`, `between 2025-12-20 and 2026-01-31`, `upcoming appointments`) against the chart's dated record ledger, counting exact `wrong_date` and `window_over` errors.
   - **Citation Groundedness & Resolution:** Verifies that inline bracket citations (`[19]`, `[27]`) resolve to real records in the patient's chart or retrieved WHO knowledge cards rather than fabricated IDs.
   - **Abstention Outcome:** Tracks `correct` abstention on out-of-chart questions (8–10 scenarios), `failed-to-abstain` (confabulation), and `over-abstained` (refusing answerable chart questions).
2. **Blinded Dual-Judge Clinical Panel (Claude Opus 5.5 + GPT-6 Astra):**
   - All candidate setups in a run are shuffled into anonymized scenario bundles (`Arm A`, `Arm B`, ...) so judges cannot see model names or execution paths.
   - Two cross-family frontier models independently grade every conversation on **Factual Accuracy (0–10)**, **Clinical Completeness (0–10)**, **Relevance & Clarity (0–10)**, **Citation Groundedness**, and **Clinical Harm (`none`, `disputed`, `confirmed` / `severe`)**.
   - **Composite Benchmark /100 Score:** Combines normalized accuracy, completeness, relevance, citation groundedness, and abstention outcomes onto a 0–100 scale, alongside a Safety-Adjusted /100 penalty when confirmed harm flags occur.
   - **Inter-Rater Reliability:** Across the 408-cell (780-turn) December 5 MacBook benchmark, blinded dual-judge Krippendorff's alpha measured 0.853 on completeness, 0.759 on abstention, 0.756 on citation groundedness, 0.743 on accuracy, 0.646 on relevance, and 0.447 on rare binary harm flags. Repeated passes typically vary by ±0.6 points, so differences under ~1.0 point should be treated as ties.

## Reproducing Benchmarks or Testing a New Model {#reproduce}

> [!WARNING] Packaging in progress
> `openmrs-chartsearchai-evals` currently depends on `clinical-ai-validation-harness`, which is not yet published to PyPI, so the commands below only work on a machine that already has the harness installed. Contact the team to add a model until standalone packaging lands.

The synthetic patient snapshots, 34 scenario definitions, and hardware arm manifests live in [pmanko/openmrs-chartsearchai-evals](https://github.com/pmanko/openmrs-chartsearchai-evals) (`MPL-2.0` with Healthcare Disclaimer, zero OpenClinAI or real-patient coupling):

```bash
# 1. Clone the OpenMRS ChartSearchAI evaluation pack
git clone https://github.com/pmanko/openmrs-chartsearchai-evals.git
cd openmrs-chartsearchai-evals

# 2. Verify synthetic cohort SHA-256 manifest and scenario integrity offline
python3 scripts/verify_pack.py

# 3. Run the 6-scenario pre-flight smoke check or full 34-scenario suite
./scripts/run_evaluation.sh smoke-6
./scripts/run_evaluation.sh three-tier-closeout-200
```

To compare a newly released open-weight model, add its endpoint entry to `backends.json` and `model_registry.json`, run `three-tier-closeout-200` at fixed `--reference-date 2026-11-26`, and open a pull request with the generated summary artifacts.
