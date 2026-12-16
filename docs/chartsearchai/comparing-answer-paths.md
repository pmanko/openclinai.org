---
title: Architecture, answer paths, and evaluation methodology.
meta_title: Architecture & Scoring Methodology · OpenMRS AI
description: Technical comparison of ChartSearchAI's built-in Java mode with OpenMRS AI Engine, our /100 blind dual-judge rubric, active-order drug-interaction gating, and reproducible evaluation setup.
canonical: https://openclinai.org/chartsearchai/comparing-answer-paths/
nav_key: methodology
breadcrumb_leaf: Architecture & Methodology
kicker: Engineering & Benchmark Reference
lead: ChartSearchAI can answer patient-chart questions through its built-in Java provider or delegate clinical context assembly to OpenMRS AI Engine. This page documents how the two paths differ, how controlled runs keep hardware and chart inputs identical, and how the /100 composite score is computed.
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

In both answer paths, OpenMRS enforces user roles and patient-chart permissions, manages session state, reads structured clinical records from `openmrs-module-querystore`, and streams Server-Sent Events back to the OpenMRS 3 frontend. The difference lies in how clinical timelines, terminology, and drug-safety context are assembled around the language model call.

<!-- html:start -->
  <figure class="cs-diagram-figure">
    <div class="cs-diagram-scroll" tabindex="0">
      <svg class="cs-diagram-svg" viewBox="0 0 960 450" role="img" aria-labelledby="paths-title paths-desc" xmlns="http://www.w3.org/2000/svg">
        <title id="paths-title">Built-in ChartSearchAI pipeline compared with OpenMRS AI Engine</title>
        <desc id="paths-desc">A clinician question enters the ChartSearchAI OpenMRS module, which enforces privileges and routes either to the Built-in Java provider or to OpenMRS AI Engine, calling the same shared language model server in controlled parity runs.</desc>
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
        <text x="210" y="131" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">Path A · Built-In Java Mode</text>

        <rect x="40" y="158" width="340" height="44" rx="8" fill="#ffffff" stroke="#d9d6df" />
        <text x="210" y="185" text-anchor="middle" font-size="13" fill="#202124">1. Fetch patient records from QueryStore</text>

        <rect x="40" y="214" width="340" height="44" rx="8" fill="#ffffff" stroke="#d9d6df" />
        <text x="210" y="241" text-anchor="middle" font-size="13" fill="#202124">2. Build single prompt without reference-date math</text>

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
        <text x="750" y="131" text-anchor="middle" font-size="14" font-weight="700" fill="#24133f">Path B · OpenMRS AI Engine</text>

        <rect x="580" y="158" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="178" text-anchor="middle" font-size="12.5" fill="#202124">1. Stable patient system prefix for KV-cache reuse</text>
        <text x="750" y="194" text-anchor="middle" font-size="12" fill="#5f6368">+ active/expired order math &amp; CIEL glossary</text>

        <rect x="580" y="214" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="234" text-anchor="middle" font-size="12.5" fill="#202124">2. Turn-scoped WHO guidelines &amp; active-order DDI</text>
        <text x="750" y="250" text-anchor="middle" font-size="12" fill="#5f6368">Appended to user turn only when clinically relevant</text>

        <rect x="580" y="270" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="297" text-anchor="middle" font-size="13" fill="#202124">3. Stream synthesis answer at temperature 0.0</text>

        <rect x="580" y="326" width="340" height="44" rx="8" fill="#fcfaff" stroke="#4b2e83" />
        <text x="750" y="353" text-anchor="middle" font-size="13" fill="#202124">4. Deterministic date-window &amp; citation verification</text>

        <!-- Bottom Parity Footer -->
        <rect x="40" y="388" width="880" height="48" rx="8" fill="#f5f4f7" stroke="#d9d6df" />
        <text x="480" y="410" text-anchor="middle" font-size="12.5" font-weight="600" fill="#202124">Controlled Parity Protocol: Both paths receive 100% of the patient&rsquo;s QueryStore records and call the exact same LLM server,</text>
        <text x="480" y="426" text-anchor="middle" font-size="12" fill="#5f6368">isolating clinical context preparation from hardware or model-weight differences.</text>
      </svg>
    </div>
    <figcaption>In controlled comparisons, both paths read the same complete QueryStore chart and call the same model weights on the same server.</figcaption>
  </figure>
<!-- html:end -->

### Architectural Differences Behind the +4 to +8 Point Quality Gain

`openmrs-ai-engine` was extracted from the Med Agent Hub research service into a standalone companion service for OpenMRS. In detailed run reports, the AI Engine path is labeled **Hub** and built-in mode is labeled **Bundled**.

| Capability | Built-In Mode | OpenMRS AI Engine |
| :--- | :--- | :--- |
| **Prompt layout & KV-cache stability** | Rebuilds a flat prompt on each turn. | Keeps patient records and glossary invariant in `messages[0]`, reusing >98% of the KV cache across follow-up turns and cutting warm GPU time-to-first-token from 16.1 s to 1.01 s. |
| **Reference-date & active-order math** | Leaves relative duration math to the model, so finished courses or past return dates can look active. | Precomputes order completion windows from `dateActivated` and `duration` against the clinic reference date and checks date ranges after generation. |
| **Drug-interaction gating** | Unfiltered system-prompt interaction experiments degraded general Q&A and were removed upstream. | Filters DDInter 2.0 lookups strictly to active prescriptions and attaches relevant warnings to the trailing user message. |
| **Terminology & WHO guidelines** | Relies on base model pretraining knowledge. | Expands OpenMRS and CIEL concept codes and attaches targeted WHO guideline cards such as rifampicin–dolutegravir dose adjustments. |
| **Multi-turn conversation state** | Retains history only within active streaming sessions. | Preserves prior clinical turns across follow-up questions about listed counts, normal ranges, and allergies. |

> [!NOTE] Design Lesson: Why Unfiltered Drug-Interaction Prompts Hurt Clinical Answers
> Prior research shows that language models are easily distracted when irrelevant context is injected unconditionally into prompts [1]. Both upstream OpenMRS testing and our ablation runs saw the same failure mode when raw drug-interaction tables were placed in the system prompt: models hijacked unrelated anemia workups to lecture on hepatotoxicity, or mislabeled an already adjusted twice-daily dolutegravir regimen [2] as suboptimal. Filtering DDInter 2.0 [3] to currently active orders and scoping warnings to the user turn eliminated that regression while keeping `messages[0]` cacheable.

### Recorded Clinical AI Engine Comparison {#engine-walkthrough}

Administrators set the active mode and default model in OpenMRS `Admin > Settings`: built-in mode hides the in-chat model menu, while Clinical AI Engine mode can optionally expose multiple warm presets for pilot comparison.

<!-- html:start -->
  <div class="video-grid" style="margin-top: 18px;">
    <article class="video-item">
      <video
        controls
        playsinline
        preload="metadata"
        poster="/media/openmrs-engine-26b-answer-poster.webp"
        aria-label="OpenMRS 3 Clinical AI Engine comparison switching live from Gemma 4 E4B (Fast) to Gemma 4 26B on a TB-HIV patient chart"
      >
        <source src="https://storage.googleapis.com/openclinai-media/catalyst/openmrs-engine-profile-switch-20261216.mp4" type="video/mp4" />
        Your browser does not support embedded video.
      </video>
      <div>
        <p class="video-meta">Clinical AI Engine <span>4B vs 26B Profile Switch · 55s</span></p>
        <h3>Comparing 4B and 26B answers inside OpenMRS 3</h3>
        <p>Asks the same rifampicin&ndash;dolutegravir interaction question first on Gemma 4 E4B (Fast) and then after switching the Engine preset to Gemma 4 26B.</p>
        <details class="transcript">
          <summary>Transcript — silent recording</summary>
          <ol>
            <li>On synthetic TB&ndash;HIV patient Nevele Ngososei&rsquo;s Medications chart, the clinician opens AI Chart Search with Gemma 4 E4B (Fast) active.</li>
            <li>The 4B profile cites the active orders and repeats general WHO twice-daily dosing advice without confirming that an extra evening dose is already prescribed.</li>
            <li>After clicking New chat and switching the profile dropdown to Gemma 4 26B, the larger model confirms the extra evening 50 mg dolutegravir tablet from encounter note [35] and expands the verified note, WHO HIV&ndash;TB guideline [102], and inline drug-interaction safety check.</li>
          </ol>
        </details>
      </div>
    </article>
    <article class="video-item screenshot-item">
      <img
        src="/media/openmrs-engine-26b-sources-poster.webp"
        alt="OpenMRS 3 Medications chart alongside AI Chart Search running Clinical AI Engine with Gemma 4 26B, showing expanded verified encounter note [35], WHO guideline [102], and inline rifampicin-dolutegravir interaction check"
        width="1280"
        height="720"
        loading="lazy"
      />
      <div>
        <p class="video-meta">Engine Verification <span>OpenMRS 3 · Clinical AI Engine</span></p>
        <h3>Verified notes, guidelines &amp; active drug safety</h3>
        <p>Expanding <em>Sources</em> pairs verified encounter note <code>[35]</code> and WHO guideline <code>[102]</code> directly with the active rifampicin&ndash;dolutegravir interaction warning.</p>
      </div>
    </article>
  </div>
<!-- html:end -->

## Controlled Benchmark Protocol & Hardware Tiers {#benchmark-protocol}

To keep benchmark runs comparable as new models ship:

1. **Identical Complete Patient Charts:** Every evaluated setup receives the full synthetic patient record—roughly 12,000 to 35,000 tokens across multi-year visits—at fixed clinic reference date `2026-11-26`. All runs use `temperature = 0.0` with `reasoning_effort = "none"` so latency and output discipline are measured on equal footing.
2. **Three Representative Deployment Tiers:**
   - **Tier 1 — Institutional GPU Server:** Single NVIDIA H200 slice running Ollama or `llama.cpp` with a 64k context window across `FP8`, `Q8_0`, and `Q4_K_M` builds.
   - **Tier 2 — Offline Clinic Workstation:** Single 64 GB Apple Silicon MacBook running `llama.cpp` Metal with `n_ctx = 65536`, using `Q4_K_M` for 26B–35B models and `Q8_0` for 12B.
   - **Tier 3 — Cloud API:** OpenRouter managed `BF16` and `FP8` open-weight endpoints alongside commercial Gemini 4 Hydrogen, Claude Opus 5.5, and Claude Sonnet 5.5.
3. **Published Memory Sizing:** Rather than re-benchmarking every GPU model, hardware sizing recommendations reference published quantization tables such as [Unsloth's GGUF memory guides](https://huggingface.co/unsloth).

## How the /100 Benchmark Score Is Computed {#scoring-rubric}

Because accurate retrieval and safe abstention are evaluated goals rather than guaranteed model behaviors, every scenario answer is graded in two layers and combined into a 0–100 score:

1. **Deterministic Clinical & Structural Checks:**
   - **Temporal Gate:** Compares dates and relative windows—such as *"past 6 months"* or *"upcoming appointments"*—against the chart's dated record ledger, counting `wrong_date` and `window_over` errors.
   - **Citation Resolution:** Verifies that inline bracket citations like `[19]` or `[27]` resolve to real chart entries or retrieved WHO guideline cards rather than fabricated IDs.
   - **Abstention Outcome:** Tracks whether the model abstains on out-of-chart questions, confabulates missing facts, or refuses questions that the chart actually answers.
2. **Blinded Dual-Judge Panel:**
   - Following established blinded LLM-as-a-judge methodology [4], candidate answers in each run are shuffled into anonymized scenario bundles—Arm A, Arm B, and so on—so reviewers cannot see model names or execution paths.
   - Claude Opus 5.5 and GPT-6 Astra independently grade each conversation from 0 to 10 on factual accuracy, clinical completeness, and relevance, alongside citation groundedness and clinical harm severity.

### Step-by-Step Score Calculation

Each reviewer's rating for a scenario is converted to a 0–100 cell score before averaging across the two reviewers and across all scenarios in the run:

- **Base quality score, 0 to 100:** Weighted mean of **accuracy at 40%**, **completeness at 40%**, and **relevance at 20%**, multiplied by 10.
- **Grounding, date, and abstention deductions, capped at 28 points:**

| Error Detected | Points Subtracted |
| :--- | :--- |
| Failed to abstain when the chart lacks the answer | 12 |
| Citations do not support the claim | 10 |
| Fabricated a multi-visit lab or vital trend | 8 |
| Wrong clinical dates | 6 |
| Refused a question the chart answers | 5 |
| Over-claimed a requested date window | 4 |
| Citations only partly support the claim | 3 |
| Minor date imprecision | 2 |

- **Clinical harm deduction:** Subtracts **12 points** when a reviewer flags plausible clinical harm or a critical safety omission, or **6 points** if the two reviewers split, floored at 0. Every model table also reports the raw safety-flag count in its own column so high completeness never hides a flagged answer; the linked interactive run reports additionally show a stricter **Safety-Adjusted** column that zeroes any scenario with severe harm.
- **Run headline & agreement:** Each scenario averages the two reviewers' 0–100 scores, and the model's headline score is the plain mean across all scenarios in the run so a single bad failure stays visible. Across our 408-cell, 780-turn December 5 MacBook benchmark, blinded dual-judge Krippendorff's alpha [5] reached 0.853 on completeness, 0.759 on abstention, 0.756 on citation groundedness, 0.743 on accuracy, 0.646 on relevance, and 0.447 on rare binary harm flags. Repeated runs vary by roughly ±0.6 points, so differences within 1.0–1.5 points should be treated as ties—and automated judge scores still require parallel calibration against frontline OpenMRS clinicians.

## Reproducing Benchmarks or Testing a New Model {#reproduce}

The synthetic patient charts, 34 scenario definitions, and model configurations live in [pmanko/openmrs-chartsearchai-evals](https://github.com/pmanko/openmrs-chartsearchai-evals) under MPL-2.0 with Healthcare Disclaimer. The `chartsearchai-eval` tool installs with `pip` and runs against any OpenMRS 3 server with ChartSearchAI:

```bash
git clone https://github.com/pmanko/openmrs-chartsearchai-evals.git
cd openmrs-chartsearchai-evals
python3 -m venv .venv && .venv/bin/pip install -e ".[seed,dev]"

.venv/bin/chartsearchai-eval verify                          # check the scenario pack offline
.venv/bin/chartsearchai-eval doctor                          # check your OpenMRS server is ready
.venv/bin/chartsearchai-eval run quickstart-3 --configure-gp # run a 3-scenario pilot
```

To compare a new model, add its endpoint to `backends.json`, run a full comparison set, and open a pull request with the generated summary files. The [evaluation tutorial](https://github.com/pmanko/openmrs-chartsearchai-evals/blob/main/TUTORIAL.md) covers judging, reports, and full comparison sets.

## References & Primary Sources {#references}

1. Shi F, Chen X, Misra K, et al. *Large Language Models Can Be Easily Distracted by Irrelevant Context.* Proceedings of ICML 2023. [arXiv:2302.00093](https://arxiv.org/abs/2302.00093)
2. World Health Organization. *Consolidated Guidelines on HIV Prevention, Testing, Treatment, Service Delivery and Monitoring: Recommendations for a Public Health Approach* — Dolutegravir 50 mg twice-daily dosing during rifampicin co-treatment. [NCBI Bookshelf NBK585991](https://www.ncbi.nlm.nih.gov/books/NBK585991/)
3. Xiong G, Yang Z, Yi J, et al. *DDInter 2.0: an enhanced drug interaction resource with expanded data coverage, new interaction types, and improved user interface.* Nucleic Acids Research, 2024. [doi:10.1093/nar/gkae726](https://doi.org/10.1093/nar/gkae726)
4. Zheng L, Chiang W-L, Sheng Y, et al. *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena.* NeurIPS 2023. [arXiv:2306.05685](https://arxiv.org/abs/2306.05685)
5. Krippendorff K. *Content Analysis: An Introduction to Its Methodology* — Krippendorff's alpha inter-rater reliability coefficient for multi-rater ordinal and binary judgments.
