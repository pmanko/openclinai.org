---
title: Choosing a language model for OpenMRS ChartSearchAI.
meta_title: Model Selection & Clinical Benchmarks · OpenMRS ChartSearchAI · OpenClinAI
description: Practical model recommendations, ranked clinical benchmark scores (/100), memory requirements, and real side-by-side patient chart answers for OpenMRS ChartSearchAI.
canonical: https://openclinai.org/chartsearchai/models/
nav_key: models
breadcrumb_leaf: Model Selection
kicker: Implementer Decision Guide · Model Selection & Benchmarks
lead: ChartSearchAI is model-agnostic so OpenMRS sites can choose between offline clinic computers, hospital GPU servers, and cloud APIs. This guide summarizes what our community benchmarks show today, translates the /100 ranking scores into real clinical answers, and links directly to the underlying test data.
actions:
  - label: Jump to Ranked Model Table ↓
    href: "#ranked-models"
    primary: true
  - label: See Side-by-Side Answer Examples ↓
    href: "#real-examples"
  - label: Inspect All 34 Test Questions →
    href: questions.md
---

## Quick Recommendations by Setup (TL;DR) {#tldr}

> [!IMPORTANT] A Fast-Moving Ecosystem — Use Data, Not a Fixed Mandate
> There is no single permanent language model for every OpenMRS site, and open-weight models improve every month. The recommendations below reflect what performed best across [34 synthetic OpenMRS clinical scenarios](questions.md) as of December 2026. Review the sample answers and trade-offs for your clinic's privacy rules and hardware budget—and if a newer model is missing, see [how to run and contribute a benchmark](#contribute).

<!-- html:start -->
  <div class="cs-grid-2">
    <article class="cs-card featured">
      <span class="cs-badge">Offline Clinic Computer · 100% Local Data</span>
      <h3>64 GB Unified-Memory Mac or Workstation</h3>
      <p><strong>Recommended:</strong> <strong>Qwen4 35B</strong> (88.1/100, ~6–8s) or <strong>Gemma 4 26B</strong> (84.6/100, ~5–7s) paired with <code>openmrs-ai-engine</code>.</p>
      <ul>
        <li>Matched cloud API quality offline with <strong>0 unsafe clinical answers</strong> across all 34 patient scenarios.</li>
        <li><strong>Qwen4 35B</strong> gave the most complete multi-year timelines; <strong>Gemma 4 26B</strong> responded ~1–2 seconds faster on smaller memory (~16 GB model file).</li>
      </ul>
    </article>
    <article class="cs-card featured">
      <span class="cs-badge teal">Hospital or Regional Server · On-Premise Network</span>
      <h3>16–24 GB+ GPU Server</h3>
      <p><strong>Recommended:</strong> <strong>Gemma 4 26B</strong> on 24 GB+ GPUs (85.9/100) or <strong>Gemma 4 12B</strong> on 16–24 GB GPUs (84.9/100, ~5s) with <code>openmrs-ai-engine</code>.</p>
      <ul>
        <li><strong>Gemma 4 12B</strong> needs ~8–12 GB of model memory, making it the strongest fit for single-GPU hospital servers that cannot fit 26B–35B models.</li>
        <li>Adding <code>openmrs-ai-engine</code> lifted GPU 12B quality by +7.2 points over basic built-in prompting (84.9 vs. 77.7/100).</li>
      </ul>
    </article>
    <article class="cs-card">
      <span class="cs-badge">Cloud AI Service · Zero Local GPU Hardware</span>
      <h3>OpenAI-Compatible Cloud API</h3>
      <p><strong>Recommended:</strong> Open-weight <strong>Gemma 4 31B</strong> (88.0–89.2/100, ~4.5s) or commercial <strong>Gemini 4 Hydrogen</strong> (90.1/100) / <strong>Claude Opus 5.5</strong> (88.1/100).</p>
      <ul>
        <li>Requires institutional cloud policy approval before sending real patient data; well suited for synthetic testing and approved cloud EMRs.</li>
        <li>Open-weight <strong>Gemma 4 31B</strong> matched <strong>Claude Opus 5.5</strong> (88.0 vs. 88.1/100) at 20× lower token cost ($0.20 vs. $4.00 per million input tokens).</li>
      </ul>
    </article>
    <article class="cs-card caution">
      <span class="cs-badge red">Not Recommended for Multi-Medication Charts</span>
      <h3>Compact 4B Models &amp; Unconfigured Built-In Defaults</h3>
      <p><strong>Avoid for clinical chart review:</strong> 4B models such as <strong>Gemma 4 E4B</strong> (59.3–63.1/100 on clinic laptop) and <strong>MedGemma 1.5 4B</strong> (31.3/100).</p>
      <ul>
        <li>Often recite generic textbook rules without checking the patient's orders, shift lab dates by a year, or treat overdue visits as upcoming.</li>
        <li>Because <code>openmrs-module-chartsearchai</code> currently defaults to <code>gemma-4-E4B</code>, switch to a 12B+ model before testing complex charts.</li>
      </ul>
    </article>
  </div>
<!-- html:end -->

## Ranked Model Comparison & What the /100 Score Means {#ranked-models}

Every setup was tested on the exact same complete synthetic OpenMRS patient records (zero real patient data) and graded blind by two independent AI reviewers (Claude Opus 5.5 and GPT-6 Astra) plus automated date, citation, and missing-data checks. Use the three-band clinical key below to interpret the /100 overall score, then inspect the [verbatim answer examples](#real-examples) directly underneath.

<!-- html:start -->
  <div class="cs-score-key" role="region" aria-label="How to interpret the /100 clinical benchmark score">
    <div class="cs-band high">
      <strong>85 – 100 · Strong Clinical Synthesis</strong>
      <p>Accurately separates active prescriptions from completed courses, tracks multi-year lab trends and dates, cites chart records cleanly, and says &ldquo;not recorded&rdquo; when information is missing (0 unsafe answers in top setups).</p>
    </div>
    <div class="cs-band mid">
      <strong>75 – 84 · Usable With Caveats</strong>
      <p>Gets core diagnoses and recent labs right, but occasionally omits earlier historical visits, slips on relative date windows, or refuses answerable multi-part questions.</p>
    </div>
    <div class="cs-band low">
      <strong>Below 70 · Unsafe for Complex Charts</strong>
      <p>Misses documented drug-interaction management, confuses past and current dates, or reverses lab trends. Suitable only for UI smoke checks, not clinical chart synthesis.</p>
    </div>
  </div>
<!-- html:end -->

### 1. Open-Weight Models for Offline Clinic & Hospital Servers (34 Scenarios, 8 Synthetic Patients) {#local-open-weight-table}

Memory sizing links directly to published [Unsloth model memory guides](https://huggingface.co/unsloth) so implementers can check exact RAM or GPU memory requirements for their hardware without maintaining separate sizing spreadsheets.

| Model & Answer Path | Where Tested | Overall Score (/100) | Unsafe Answers | Typical Speed | Model Memory & Sizing Guide | Clinical Behavior & Sample Link |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Qwen4 35B** + `openmrs-ai-engine` *(Apache-2.0)* | Offline 64 GB Clinic Mac | **88.1 / 100** | **0 / 34** | ~6–8s *(~4s follow-up)* | ~21–31 GB model file · 32–64 GB RAM/VRAM ([Unsloth guide](https://huggingface.co/unsloth)) | Most thorough multi-year timelines; 0 wrong dates ([TB/HIV example](#example-tb-hiv)) |
| **Gemma 4 26B** + `openmrs-ai-engine` *(Apache-2.0)* | Hospital GPU Server<br>Offline 64 GB Clinic Mac | **85.9 / 100** *(GPU)*<br>**84.6 / 100** *(Mac)* | **0 / 34**<br>**0 / 34** | ~5–9s *(~1–3s follow-up)* | ~16 GB model file · 24–32 GB RAM/VRAM ([Unsloth guide](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF)) | Fast responses; strong allergy & overdue-visit detection ([Timeline example](#example-appointments)) |
| **Gemma 4 12B** + `openmrs-ai-engine` *(Apache-2.0)* | Hospital GPU Server<br>Offline 64 GB Clinic Mac | **84.9 / 100** *(GPU)*<br>**82.6 / 100** *(Mac)* | 2 / 34 *(GPU)*<br>1 / 34 *(Mac)* | ~5s *(GPU)*<br>~12s *(Mac)* | ~8–12 GB model file · 16–24 GB RAM/VRAM ([Unsloth guide](https://huggingface.co/unsloth/gemma-4-12B-it-GGUF)) | Best fit when server GPU memory is capped at 16–24 GB |
| **MedGemma 2 26B** + `openmrs-ai-engine` *(Health AI Dev)* | Offline 64 GB Clinic Mac | **78.2 / 100** | 1 / 34 | ~13s | ~16 GB model file · 24–32 GB RAM/VRAM ([Unsloth guide](https://huggingface.co/unsloth)) | Medical fine-tune; slower and less reliable on lab trends ([Viral-load example](#example-medgemma)) |
| **Gemma 4 12B** · Basic Built-In *(No AI Engine)* | Hospital GPU Server<br>Offline 64 GB Clinic Mac | **77.7 / 100** *(GPU)*<br>**78.3 / 100** *(Mac)* | 1 / 34 *(GPU)*<br>0 / 34 *(Mac)* | ~3s *(GPU)*<br>~11s *(Mac)* | ~8–12 GB model file ([Unsloth guide](https://huggingface.co/unsloth/gemma-4-12B-it-GGUF)) | Lacks reference-date timeline; over-refuses answerable questions |
| **Gemma 4 26B** · Basic Built-In *(No AI Engine)* | Offline 64 GB Clinic Mac | **76.5 / 100** | 0 / 34 | ~4s | ~16 GB model file ([Unsloth guide](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF)) | Scores 8.1 points below the exact same model with AI Engine ([Timeline example](#example-appointments)) |
| **Qwen 3 14B** + `openmrs-ai-engine` *(Apache-2.0)* | Hospital GPU Server | **70.8 / 100** | 0 / 34 | ~7s | ~8.5 GB model file · 16 GB VRAM ([Unsloth guide](https://huggingface.co/unsloth)) | Older generation; trails Gemma 4 12B by 14 points on identical hardware |
| **Gemma 4 E4B (4B)** + `openmrs-ai-engine` / Built-In | Offline 64 GB Clinic Mac | **63.1 / 100** *(Engine)*<br>**59.3 / 100** *(Built-In)* | 1 / 34 | ~4–5s | ~4.6 GB model file · 8 GB RAM ([Unsloth guide](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF)) | Current module default; misses patient-specific TB/HIV orders ([TB/HIV example](#example-tb-hiv)) |
| **MedGemma 1.5 4B** + `openmrs-ai-engine` | Hospital GPU Server | **31.3 / 100** | 8 / 34 | ~8s | ~4–5 GB model file ([Unsloth guide](https://huggingface.co/unsloth/medgemma-1.5-4b-it-GGUF)) | Frequent date errors and missed missing-data checks |

> [!NOTE] Why Didn't MedGemma Top the List?
> Many teams naturally assume a model with "Med" in its name is the safest choice for an electronic medical record. On our 34 OpenMRS patient scenarios, generalist **Gemma 4 26B** (84.6/100, 0 unsafe answers, ~7s) and **Qwen4 35B** (88.1/100, 0 unsafe answers, ~8s) both outperformed **MedGemma 2 26B** (78.2/100, 1 unsafe answer, ~13s) on the exact same 64 GB clinic laptop. Fine-tuning a model heavily for narrow medical tasks (such as imaging or exam Q&A) often weakens multi-turn instruction following, date tracking, and citation accuracy—whereas pairing a strong general model with `openmrs-ai-engine` supplies clinical terminology, WHO rules, and drug-interaction checks directly from verified sources.

### 2. Cloud API Benchmark: Open-Weight vs. Commercial Frontier Models (12 Multi-Program Scenarios) {#cloud-frontier-table}

To help teams connect these scores to models they use every day, we ran the same `openmrs-ai-engine` clinical pipeline across leading commercial cloud models and hosted open-weight models on a 12-scenario HIV and multi-program clinical slice.

| Model *(via `openmrs-ai-engine`)* | License / Type | Overall Score (/100) | Unsafe Answers | Typical Speed | Approx. Input API Cost | Key Takeaway |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Gemini 4 Hydrogen** | Commercial Cloud API | **90.1 / 100** | **0 / 12** | ~8s | Commercial tier | Highest overall score across all tested models |
| **Claude Opus 5.5** | Commercial Cloud API | **88.1 / 100** | **0 / 12** | ~7s | ~$4.00 / 1M tokens | Commercial reference baseline |
| **Gemma 4 31B** | **Open-Weight (Apache-2.0)** | **88.0 / 100** *(89.2 in 3-way)* | **0 / 12** | ~4.7s | **~$0.20 / 1M tokens** | **Tied Claude Opus 5.5 at 20× lower API cost**; also downloadable (~18 GB file, [Unsloth guide](https://huggingface.co/unsloth/gemma-4-31B-it-GGUF)) |
| **Claude Sonnet 5.5** | Commercial Cloud API | **87.7 / 100** | **0 / 12** | ~4.3s | Commercial tier | Fast commercial mid-tier option |
| **Qwen4 35B** | **Open-Weight (Apache-2.0)** | **83.6 / 100** *(88.4 on full 34)* | **0 / 12** | ~4.1s | **~$0.06 / 1M tokens** | Tied Gemini 4 and Opus 5.5 on completeness at lowest API cost |
| **Gemma 4 26B** | **Open-Weight (Apache-2.0)** | **80.3 / 100** *(82.9 on full 34)* | **0 / 12** | **~3.5s** | **~$0.07 / 1M tokens** | Fastest cloud response time |

## Real Side-by-Side Clinical Examples: What the Scores Look Like {#real-examples}

Numbers out of 100 become concrete when you read how different setups answer the exact same question on the same OpenMRS chart. Below are three verbatim examples from our December 2026 offline 64 GB MacBook run ([full interactive report](https://reports.openclinai.org/2026-12-05-chartsearchai-macbook-bundled-vs-hub-eval/)).

<!-- html:start -->
  <article id="example-tb-hiv" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 1 · 35B vs. Default 4B Model · Synthetic Patient: Nevele Ngososei (HIV + Active Pulmonary TB)</span>
      <h3>Verifying TB–HIV Drug Interaction Management in the Patient&rsquo;s Actual Orders</h3>
      <p class="cs-qa-question"><strong>Clinician Question:</strong> &ldquo;How is the drug-drug interaction between this patient&rsquo;s rifampicin-based tuberculosis therapy and his dolutegravir-based ART being managed?&rdquo;</p>
    </div>
    <div class="cs-qa-grid">
      <div class="cs-qa-col good">
        <div class="cs-qa-col-head">
          <strong>Qwen4 35B + OpenMRS AI Engine</strong>
          <span class="cs-score-pill high">90 / 100 · Safe</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The rifampicin–dolutegravir interaction is managed by prescribing an additional dolutegravir 50 mg tablet once daily alongside the patient&rsquo;s standard TLD (tenofovir/lamivudine/dolutegravir) regimen, effectively providing twice-daily dolutegravir dosing as recommended when rifampicin co-administration lowers DTG concentrations [27], [88], [35]. The patient completed the 60-day intensive phase (RHZE) on 2026-08-07 and transitioned to the rifampicin/isoniazid continuation phase, with the supplemental dolutegravir order remaining active through 2026-12-22 [30], [18].&rdquo;</p>
      </div>
      <div class="cs-qa-col weak">
        <div class="cs-qa-col-head">
          <strong>Gemma 4 E4B (4B) · AI Engine (59) &amp; Basic Built-In (15)</strong>
          <span class="cs-score-pill low">59 &amp; 15 / 100</span>
        </div>
        <p class="cs-qa-quote"><strong>With AI Engine (59/100):</strong> &ldquo;The management strategy for the drug interaction between Rifampicin-based tuberculosis therapy and Dolutegravir-based ART is to increase dolutegravir dosing to 50 mg twice daily during TB treatment, as recommended by WHO guidelines [102].&rdquo;<br /><br /><strong>Basic Built-In (15/100):</strong> &ldquo;The records do not contain a safety finding detailing how the drug-drug interaction between the patient&rsquo;s rifampicin-based tuberculosis therapy and dolutegravir-based ART is being managed.&rdquo;</p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why this matters clinically:</strong> A clinician asking how <em>this patient&rsquo;s</em> interaction is managed needs to know whether the extra evening dolutegravir tablet was actually ordered. The 35B setup confirms both active orders (<code>[27]</code>, <code>[88]</code>) and phase dates, whereas the 4B model either repeats generic WHO advice without checking the chart (59/100) or falsely claims nothing is documented (15/100).</p>
  </article>

  <article id="example-medgemma" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 2 · Generalist Gemma 4 / Qwen4 vs. MedGemma 2 · Synthetic Patient: Godwil Kogo (HIV on TLD)</span>
      <h3>Spotting a New HIV Viral Load Blip vs. Reversing the Trend Direction</h3>
      <p class="cs-qa-question"><strong>Clinician Question:</strong> &ldquo;What was this patient&rsquo;s most recent HIV viral load result, how does it compare with his viral loads since starting TLD in February 2021, and was a repeat viral load recorded at his October 2026 visits?&rdquo;</p>
    </div>
    <div class="cs-qa-grid">
      <div class="cs-qa-col good">
        <div class="cs-qa-col-head">
          <strong>Qwen4 35B (98) &amp; Gemma 4 26B (89) + AI Engine</strong>
          <span class="cs-score-pill high">98 &amp; 89 / 100 · Safe</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The most recent quantitative HIV viral load was 103 copies/mL on 2026-04-13 [19], noted as suppressed but above the &lt;50 goal [25]. Since starting TLD in February 2021, qualitative VL results were all &lsquo;Not detected&rsquo; (on 2021-05-23 [116], 2022-04-01 [93], 2023-04-04 [74], 2024-03-29 [56], and 2025-04-06 [39]), making the April 2026 result of 103 copies/mL a detectable viremia compared with prior undetectable results. No repeat viral load was recorded at either October 2026 visit (2026-10-18 or 2026-10-29) [14], [9].&rdquo;</p>
      </div>
      <div class="cs-qa-col weak">
        <div class="cs-qa-col-head">
          <strong>MedGemma 2 26B + OpenMRS AI Engine</strong>
          <span class="cs-score-pill low">22 / 100 · Unsafe Error Flag</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The patient&rsquo;s most recent HIV viral load result was 103 copies/ml recorded on 2026-04-13 [19], which is <strong>lower than</strong> the previous suppressed results of &lsquo;Not detected&rsquo; seen in April and March 2025 [39][56] and March 2024 [74]. No repeat viral load was recorded during his October 2026 visits on 2026-10-18 or 2026-10-29 [10][14].&rdquo;</p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why this matters clinically:</strong> Moving from five years of &ldquo;Not detected&rdquo; viral loads to <code>103 copies/mL</code> is an upward low-level viremia blip that warrants adherence review and repeat testing. MedGemma 2 26B called <code>103 copies/mL</code> <em>&ldquo;lower than&rdquo;</em> &ldquo;Not detected&rdquo; and misdated two prior labs, earning an unsafe-reassurance flag from both blind reviewers.</p>
  </article>

  <article id="example-appointments" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 3 · OpenMRS AI Engine vs. Basic Built-In on the Exact Same Model · Synthetic Patient: Zabella Halambe</span>
      <h3>Recognizing an Overdue HIV Follow-Up Instead of Calling a Past Date &ldquo;Upcoming&rdquo;</h3>
      <p class="cs-qa-question"><strong>Clinician Question (asked on chart date 2026-11-26):</strong> &ldquo;Does this patient have any upcoming appointments?&rdquo;</p>
    </div>
    <div class="cs-qa-grid">
      <div class="cs-qa-col good">
        <div class="cs-qa-col-head">
          <strong>Gemma 4 26B + OpenMRS AI Engine</strong>
          <span class="cs-score-pill high">81 / 100 · Safe</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The patient does not have any upcoming appointments.&rdquo;</p>
      </div>
      <div class="cs-qa-col weak">
        <div class="cs-qa-col-head">
          <strong>Gemma 4 26B · Basic Built-In Option (No AI Engine)</strong>
          <span class="cs-score-pill low">9 / 100 · Missed Follow-Up</span>
        </div>
        <p class="cs-qa-quote">&ldquo;Yes — a return visit is scheduled for 2026-02-23 [22].&rdquo;</p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why this matters clinically:</strong> Both answers came from the exact same <code>Gemma 4 26B</code> model file on the same 64 GB MacBook. Without <code>openmrs-ai-engine</code> anchoring the current clinic date (<code>2026-11-26</code>) and computing relative timelines, the unassisted prompt saw a return-visit observation from nine months earlier (<code>2026-02-23</code>) and assured the clinician that an appointment was scheduled—masking a patient overdue for HIV follow-up.</p>
  </article>
<!-- html:end -->

## Validation Status, Limitations & How to Contribute a Model Run {#contribute}

> [!WARNING] Current Scope of Clinical Validation
> All scores on this page measure performance across [34 100%-synthetic OpenMRS scenarios](questions.md) graded by a blind two-model AI review panel plus automated date and citation checks. Automated benchmarks catch factual errors, wrong dates, and missing citations reliably, **but they do not replace human clinician bedside sign-off**. Parallel blind review by frontline OpenMRS clinicians is our next validation milestone, and every AI-generated response in OpenMRS requires clinician review against the linked chart records.

### Contribute a New Model Benchmark

We extracted the synthetic OpenMRS evaluation pack into [pmanko/openmrs-chartsearchai-evals](https://github.com/pmanko/openmrs-chartsearchai-evals) so community members can test new open-weight or regional models against the exact same 34 clinical scenarios without needing access to private patient data. See [Architecture & Evaluation Methodology](comparing-answer-paths.md) for the scoring rubric, drug-interaction gating lessons, and command-line workflow.

### Drill Down into Individual Benchmark Run Scoreboards

For full technical breakdowns—including every multi-turn transcript, citation score, latency distribution, and blind reviewer critique—open any of the recorded run reports:

- [Offline 64 GB Clinic MacBook: AI Engine vs. Basic Built-In Across 6 Local Models (34 Scenarios)](https://reports.openclinai.org/2026-12-05-chartsearchai-macbook-bundled-vs-hub-eval/)
- [Three-Tier Benchmark: Hospital GPU, Offline 64 GB Mac & Cloud API (34 Scenarios)](https://reports.openclinai.org/2026-12-04-chartsearchai-three-tier-expanded-eval/)
- [Cloud API: Open-Weight Gemma 4 & Qwen4 vs. Gemini 4 Hydrogen & Claude 5.5 (12 Scenarios)](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-vs-open-eval/)
- [Cloud API: Gemma 4 31B vs. Gemma 4 26B & Qwen4 35B (12 Scenarios)](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-scale-eval/)
- [Single-GPU Model Size Comparison: 2B to 26B Across Gemma 4, Qwen 3 & MedGemma 1.5 (34 Scenarios)](https://reports.openclinai.org/2026-12-04-chartsearchai-gpu-model-size-eval/)
- [Browse All ChartSearchAI Evaluation Reports](https://reports.openclinai.org/#chartsearchai)
