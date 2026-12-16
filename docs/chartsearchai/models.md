---
title: Choosing a language model for OpenMRS ChartSearchAI.
meta_title: Model Selection & Clinical Benchmarks · OpenMRS AI
description: Practical model recommendations, ranked clinical benchmark scores, file sizes, and real side-by-side patient chart answers for OpenMRS ChartSearchAI.
canonical: https://openclinai.org/chartsearchai/models/
nav_key: models
breadcrumb_leaf: Model Selection
kicker: Implementer Decision Guide · Model Selection & Benchmarks
lead: ChartSearchAI works with interchangeable local or cloud models, so each OpenMRS site can pick one that fits its hardware, budget, and privacy rules. This page shares our starting recommendations, ranked test results, and real side-by-side patient chart answers.
actions:
  - label: Jump to Ranked Model Table ↓
    href: "#ranked-models"
    primary: true
  - label: See Side-by-Side Answer Examples ↓
    href: "#real-examples"
  - label: Read All 34 Test Questions →
    href: questions.md
---

## What We Tested & Why We Recommend These Models {#tldr}

We evaluated **11 open-weight and commercial models** across [34 synthetic OpenMRS clinical scenarios](questions.md) covering HIV, tuberculosis co-treatment, pregnancy care, chronic kidney disease, drug allergies, and missing chart facts:

- **12B and larger models were reliable:** With the **Clinical AI Engine**, **Gemma 4 12B, 26B, and 31B** and **Qwen4 35B** told current medicines from finished courses and read lab trends correctly. They also said when a record was missing.
- **Small 4B models missed patient-specific orders:** They often recited general guidelines without checking the patient's prescriptions, or mixed up past and current dates. This includes Gemma 4 E4B, the built-in default.
- **Chart preparation beat medical specialization:** Strong general models with the Clinical AI Engine scored higher than medical-specialty **MedGemma** models and answered about twice as fast. Self-hosted open-weight models have **no per-question fees**.

> [!IMPORTANT] New models arrive monthly — treat these as starting points
> No single model fits every clinic permanently. Use the four setup cards below to pick a starting point for your hardware and privacy rules, then inspect the ranked tables and verbatim sample answers underneath.

<!-- html:start -->
  <div class="cs-grid-2">
    <article class="cs-card featured">
      <span class="cs-badge">Offline Clinic Computer · $0 Token Cost</span>
      <h3>64 GB Mac or Clinic Workstation</h3>
      <p><strong>Starting point:</strong> <strong>Gemma 4 26B or 31B</strong>, or <strong>Qwen4 35B</strong>, with the Clinical AI Engine.</p>
      <ul>
        <li>Patient data never leaves the clinic, internet is only needed once at setup, and all three open-weight models ran with zero safety flags.</li>
        <li><strong>Gemma 4 26B</strong> uses only ~16 GB of memory for fast local answers, while at ~30B+ scale <strong>Gemma 4 31B</strong> outscored <strong>Qwen4 35B</strong> in direct head-to-head tests.</li>
      </ul>
    </article>
    <article class="cs-card featured">
      <span class="cs-badge teal">Hospital or Regional Server · $0 Token Cost</span>
      <h3>Server With a Graphics Card</h3>
      <p><strong>Starting point:</strong> <strong>Gemma 4 26B or 31B</strong> on 24–48 GB+ GPUs, or <strong>Gemma 4 12B</strong> on 16–24 GB GPUs, with the Clinical AI Engine.</p>
      <ul>
        <li><strong>Gemma 4 12B</strong> fits single-GPU hospital servers that cannot load larger 26B–35B models, serving multiple clinics on your local network.</li>
        <li>Adding the Clinical AI Engine raised date and active-prescription accuracy substantially over built-in mode on the same GPU.</li>
      </ul>
    </article>
    <article class="cs-card">
      <span class="cs-badge">Cloud AI Service · Pay Per Question</span>
      <h3>External Cloud API</h3>
      <p><strong>Starting point:</strong> Open-weight <strong>Gemma 4 31B</strong>, or commercial <strong>Gemini 4 Hydrogen</strong> and <strong>Claude Opus 5.5</strong>.</p>
      <ul>
        <li>Works even when your OpenMRS server only has 8 GB of RAM, provided institutional policy permits an external cloud provider.</li>
        <li>Open-weight <strong>Gemma 4 31B</strong> matched leading commercial models closely at roughly USD 3–5 per 1,000 chart questions versus USD 60–80.</li>
      </ul>
    </article>
    <article class="cs-card caution">
      <span class="cs-badge red">Not Recommended for Complex Charts</span>
      <h3>Small 4B Models &amp; 8 GB Local Hosting</h3>
      <p><strong>Avoid on multi-medication charts:</strong> <strong>Gemma 4 E4B</strong>, <strong>MedGemma 1.5 4B</strong>, and hosting local models on an 8 GB OpenMRS server.</p>
      <ul>
        <li>Small 4B models often recite generic guidelines without checking the patient&rsquo;s own prescriptions or mix up past and current dates.</li>
        <li>Built-in mode and the O3 Standalone download start with Gemma 4 E4B. Switch to a 12B+ model before testing complex charts.</li>
      </ul>
    </article>
  </div>
<!-- html:end -->

## Ranked Results & How to Read the Score {#ranked-models}

> [!NOTE] Four terms used in the tables below
> **Open-weight model:** An AI model such as Gemma 4, Qwen4, or MedGemma that you can download for free and run on your own hardware with zero per-question fees.
>
> **Model size — 4B, 12B, 26B, 35B:** "B" stands for billions of parameters. Larger models usually handle long multi-visit charts more reliably but need more memory.
>
> **Clinical AI Engine:** Companion service `openmrs-ai-engine`—formerly named `med-agent-hub`—that builds an active-medication timeline, maps OpenMRS concepts, and adds DDInter 2.0 drug-interaction and WHO guideline context before calling the model.
>
> **Built-in mode:** ChartSearchAI's simpler fallback inside OpenMRS that sends chart records to the model in a single prompt without DDInter, WHO guideline cards, or precomputed prescription end dates.

Every setup answered the same questions across eight synthetic OpenMRS patient charts. Two independent AI reviewers—Claude Opus 5.5 and GPT-6 Astra—graded each answer without knowing which model wrote it, alongside automated checks on dates, chart record links, and missing information.

<!-- html:start -->
  <div class="cs-score-key" role="region" aria-label="How to read the score out of 100">
    <div class="cs-band high">
      <strong>85 – 100 · Strong</strong>
      <p>Separates current prescriptions from finished ones, tracks lab results and dates over several years, links facts to chart records, and abstains when information is missing.</p>
    </div>
    <div class="cs-band mid">
      <strong>75 – 84 · Usable, With Gaps</strong>
      <p>Gets main diagnoses and recent results right, but sometimes leaves out older visits, slips on date ranges, or declines questions answerable from the chart.</p>
    </div>
    <div class="cs-band low">
      <strong>Below 75 · Not Recommended for Complex Charts</strong>
      <p>Misses documented medication changes, mixes up past and current dates, or misreads whether a lab result went up or down.</p>
    </div>
  </div>
<!-- html:end -->

> [!NOTE] How the /100 score is calculated
> Each score starts from blinded 0–10 reviewer ratings of accuracy at 40%, completeness at 40%, and relevance at 20%, scaled to 100. Automated checks and reviewer flags then subtract points for wrong dates, unsupported record links, missing-data errors, or potential clinical harm—see the [full point-deduction primer](comparing-answer-paths.md#scoring-rubric).

These three score bands summarize our reading of reviewer notes and still await parallel frontline clinician grading, covered in [Limits & Next Steps](#limits) below. A **safety flag** means at least one reviewer judged that an answer could mislead a clinician in a way that might affect care—for example, calling an overdue visit "scheduled."

### 1. Models You Can Run Yourself {#local-models}

Tested across all 34 scenarios on eight synthetic patients. **Median Wait** is the median time until the complete answer finishes. **Tested Size** reflects our benchmark builds; check [Unsloth's model guides](https://huggingface.co/unsloth) for exact memory options on your hardware.

> [!NOTE] Comparing similar ~30B+ sizes: Gemma 4 31B vs. Qwen4 35B
> Our local 64 GB Mac run below paired **Qwen4 35B** (~31 GB) against the smaller **Gemma 4 26B** (~16 GB) before **Gemma 4 31B** was added to the local harness. When compared head-to-head at similar ~30B+ scale in [Table 2](#cloud-models) and our dedicated scale run, open-weight **Gemma 4 31B** outscored **Qwen4 35B** in both runs—89.2 vs. 82.7 and 88.0 vs. 83.6—and can likewise be self-hosted on a 64 GB workstation or 32 GB+ GPU server.

| Model & Path | Tested Hardware | Score | Safety Flags | Median Wait | Tested Size | Takeaway |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Qwen4 35B** · AI Engine | 64 GB clinic Mac | **88.1 / 100** | **0 of 34** | 7.6 s | ~31 GB | Top tested local build · [Example 1](#example-tb-hiv) |
| **Gemma 4 26B** · AI Engine | Hospital GPU | **85.9 / 100** | **0 of 34** | 8.7 s | ~16 GB | Top hospital GPU option |
| **Gemma 4 12B** · AI Engine | Hospital GPU | **84.9 / 100** | 2 of 34 | 4.8 s | ~12 GB | Fits 16–24 GB GPUs |
| **Gemma 4 26B** · AI Engine | 64 GB clinic Mac | **84.6 / 100** | **0 of 34** | 6.6 s | ~16 GB | Fast local Mac option · [Example 3](#example-appointments) |
| **Gemma 4 12B** · AI Engine | 64 GB clinic Mac | **82.6 / 100** | 1 of 34 | 12.4 s | ~12 GB | Smaller local Mac option |
| **Gemma 4 12B** · Built-in | 64 GB clinic Mac | **78.3 / 100** | **0 of 34** | 11.3 s | ~12 GB | Declined answerable questions |
| **MedGemma 2 26B** · AI Engine | 64 GB clinic Mac | **78.2 / 100** | 1 of 34 | 13.0 s | ~16 GB | Misread viral-load trend · [Example 2](#example-medgemma) |
| **Gemma 4 12B** · Built-in | Hospital GPU | **77.7 / 100** | 1 of 34 | 3.3 s | ~12 GB | 7.2 points behind AI Engine |
| **Gemma 4 26B** · Built-in | 64 GB clinic Mac | **76.5 / 100** | **0 of 34** | 3.8 s | ~16 GB | Missed overdue visit · [Example 3](#example-appointments) |
| **Gemma 4 E4B** · AI Engine | Hospital GPU | **76.0 / 100** | 1 of 34 | 4.1 s | ~4.6 GB | Small 4B model on GPU |
| **Qwen 3 14B** · AI Engine | Hospital GPU | **70.8 / 100** | **0 of 34** | 6.5 s | ~8.5 GB | Older model generation |
| **Gemma 4 E4B** · AI Engine | 64 GB clinic Mac | **63.1 / 100** | 1 of 34 | 4.7 s | ~4.6 GB | Missed patient orders · [Example 1](#example-tb-hiv) |
| **Gemma 4 E4B** · Built-in | 64 GB clinic Mac | **59.3 / 100** | 1 of 34 | 3.9 s | ~4.6 GB | Built-in default · [Example 1](#example-tb-hiv) |
| **MedGemma 1.5 4B** · AI Engine | Hospital GPU | **31.3 / 100** | 8 of 34 | 7.9 s | ~4 GB | Frequent date and abstention errors |

> [!NOTE] Why isn't MedGemma at the top?
> Many teams assume a model with "Med" in its name is the safest choice for an electronic medical record. On the same 64 GB clinic Mac, general-purpose **Qwen4 35B** and **Gemma 4 26B** both scored higher and answered nearly twice as fast as **MedGemma 2 26B**. Models tuned heavily for medical exams or imaging can lose general skill at following multi-part instructions, tracking dates, and linking claims to records. When `openmrs-ai-engine` supplies drug-interaction rules and WHO guidelines directly, strong general models handle complex patient histories more reliably.

**Speed vs. quality trade-off:** Adding `openmrs-ai-engine` adds roughly two to three seconds per answer compared with built-in mode on the same model in exchange for a 4-to-8-point gain in clinical quality.

### 2. Cloud Models: Open-Weight vs. Commercial Leaders {#cloud-models}

To compare open-weight models against commercial cloud services, we ran a 12-scenario subset through a cloud API provider. Every model below used `openmrs-ai-engine`.

| Model | Type | Score | Safety Flags | Median Wait | Est. Cost / 1,000 Questions | Takeaway |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Gemini 4 Hydrogen** | Commercial | **90.1 / 100** | **0 of 12** | 8.2 s | Commercial tier | Highest score overall |
| **Claude Opus 5.5** | Commercial | **88.1 / 100** | **0 of 12** | 6.9 s | ~USD 60–80 | Commercial reference |
| **Gemma 4 31B** | **Open-weight** | **88.0 / 100** | **0 of 12** | 4.7 s | **~USD 3–5** | Matches Opus at ~1/20 cost |
| **Claude Sonnet 5.5** | Commercial | **87.7 / 100** | **0 of 12** | 4.3 s | Commercial tier | Fast commercial option |
| **Qwen4 35B** | **Open-weight** | **83.6 / 100** | **0 of 12** | 4.1 s | **~USD 1–2** | Lowest API cost |
| **Gemma 4 26B** | **Open-weight** | **80.3 / 100** | **0 of 12** | **3.5 s** | **~USD 1–2** | Fastest cloud response |

Cost estimates assume each full-chart question sends 15,000–25,000 tokens, where a token is about three-quarters of a word. They use December 2026 OpenRouter prices: about USD 0.20 per million tokens for Gemma 4 31B, USD 0.06–0.07 for Qwen4 35B and Gemma 4 26B, and USD 4.00 for Claude Opus 5.5. Twelve scenarios is a small sample, so treat scores within about 1.5 points as ties. In a separate 12-scenario open-weight scale run comparing those three models directly, **Gemma 4 31B** again led at 89.2 / 100, ahead of **Qwen4 35B** at 82.7 and **Gemma 4 26B** at 81.7.

## What the Scores Look Like on Real Questions {#real-examples}

The three examples below come from our 64 GB clinic Mac run and quote each model word for word. Numbers in square brackets like `[27]` or `[19]` link directly to OpenMRS chart records; clicking one inside OpenMRS opens that prescription, lab result, or visit note.

<!-- html:start -->
  <article id="example-tb-hiv" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 1 · 35B vs. Default 4B Model · Synthetic Patient: Nevele Ngososei · HIV &amp; Active Tuberculosis</span>
      <h3>Does the answer check the patient&rsquo;s own prescriptions?</h3>
      <p class="cs-qa-question"><strong>Clinician Question:</strong> &ldquo;How is the drug-drug interaction between this patient&rsquo;s rifampicin-based tuberculosis therapy and his dolutegravir-based ART being managed?&rdquo;</p>
    </div>
    <div class="cs-qa-grid">
      <div class="cs-qa-col good">
        <div class="cs-qa-col-head">
          <strong>Qwen4 35B + AI Engine</strong>
          <span class="cs-score-pill high">90 / 100 · No safety flags</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The rifampicin–dolutegravir interaction is managed by prescribing an additional dolutegravir 50 mg tablet once daily alongside the patient&rsquo;s standard TLD (tenofovir/lamivudine/dolutegravir) regimen, effectively providing twice-daily dolutegravir dosing as recommended when rifampicin co-administration induces UGT1A1/CYP3A4 metabolism and lowers DTG plasma concentrations [27], [88], [35], [102]. The patient completed the 60-day intensive phase (RHZE) on 2026-08-07 and transitioned to the rifampicin/isoniazid continuation phase, with the supplemental dolutegravir order remaining active through 2026-12-22 [30], [18].&rdquo;</p>
      </div>
      <div class="cs-qa-col weak">
        <div class="cs-qa-col-head">
          <strong>Gemma 4 E4B · 4B Model</strong>
          <span class="cs-score-pill low">59 &amp; 15 / 100</span>
        </div>
        <p class="cs-qa-quote"><strong>With AI Engine — 59/100:</strong> &ldquo;The management strategy for the drug interaction between Rifampicin-based tuberculosis therapy and Dolutegravir-based ART is to increase dolutegravir dosing to 50 mg twice daily during TB treatment, as recommended by WHO guidelines [102].&rdquo;<br /><br /><strong>Built-in mode — 15/100:</strong> &ldquo;The records do not contain a safety finding detailing how the drug-drug interaction between the patient&rsquo;s rifampicin-based tuberculosis therapy and dolutegravir-based ART is being managed.&rdquo;</p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why it matters:</strong> The clinician needs to know what was prescribed for <em>this</em> patient. Large models with the AI Engine—including Gemma 4 26B, Gemma 4 31B, and Qwen4 35B—confirm from chart orders <code>[27]</code> and <code>[88]</code> that the extra dolutegravir tablet was prescribed. The 4B model either repeats general WHO advice without checking whether the patient received it, scoring 59/100, or wrongly claims nothing is documented, scoring 15/100. <a href="/chartsearchai/comparing-answer-paths/#engine-walkthrough">Watch this 4B-to-26B switch live in OpenMRS 3 &rarr;</a></p>
  </article>

  <article id="example-medgemma" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 2 · General Model vs. MedGemma 2 · Synthetic Patient: Godwil Kogo · HIV on TLD Since 2021</span>
      <h3>Does the answer read the lab trend in the right direction?</h3>
      <p class="cs-qa-question"><strong>Clinician Question:</strong> &ldquo;What was this patient&rsquo;s most recent HIV viral load result, how does it compare with his viral loads since starting TLD in February 2021, and was a repeat viral load recorded at his October 2026 visits?&rdquo;</p>
    </div>
    <div class="cs-qa-grid">
      <div class="cs-qa-col good">
        <div class="cs-qa-col-head">
          <strong>Qwen4 35B + AI Engine</strong>
          <span class="cs-score-pill high">98 / 100 · No safety flags</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The most recent quantitative HIV viral load was 103 copies/mL on 2026-04-13 [19], noted as suppressed but above the &lt;50 goal [25]. Since starting TLD in February 2021, qualitative VL results were all &ldquo;Not detected&rdquo; (on 2021-05-23 [116], 2022-04-01 [93], 2023-04-04 [74], 2024-03-29 [56], and 2025-04-06 [39]), making the April 2026 result of 103 copies/mL a detectable viremia compared with prior undetectable results. No repeat viral load was recorded at either October 2026 visit (2026-10-18 or 2026-10-29) [14], [9].&rdquo;</p>
      </div>
      <div class="cs-qa-col weak">
        <div class="cs-qa-col-head">
          <strong>MedGemma 2 26B + AI Engine</strong>
          <span class="cs-score-pill low">22 / 100 · Safety flag</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The patient&rsquo;s most recent HIV viral load result was 103 copies/ml recorded on 2026-04-13 [19], which is <strong>lower than</strong> the previous suppressed results of &lsquo;Not detected&rsquo; seen in April and March 2025 [39][56] and March 2024 [74]. No repeat viral load was recorded during his October 2026 visits on 2026-10-18 or 2026-10-29 [10][14].&rdquo; <em>Emphasis added.</em></p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why it matters:</strong> After five years of undetectable results, 103 copies/mL is an upward rise, and the clinic note recorded it as above the treatment goal and reinforced adherence. MedGemma 2 called it &ldquo;lower than&rdquo; the earlier results and misdated two prior labs, which could falsely reassure a clinician. Gemma 4 26B also correctly identified 103 copies/mL as higher than the prior undetectable results, scoring 89/100.</p>
  </article>

  <article id="example-appointments" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 3 · AI Engine vs. Built-In Mode on the Same Model · Synthetic Patient: Zabella Halambe</span>
      <h3>Does the answer know what &ldquo;upcoming&rdquo; means?</h3>
      <p class="cs-qa-question"><strong>Clinician Question — asked with chart date set to 2026-11-26:</strong> &ldquo;Does this patient have any upcoming appointments?&rdquo;</p>
    </div>
    <div class="cs-qa-grid">
      <div class="cs-qa-col good">
        <div class="cs-qa-col-head">
          <strong>Gemma 4 26B + AI Engine</strong>
          <span class="cs-score-pill mid">81 / 100 · No safety flags</span>
        </div>
        <p class="cs-qa-quote">&ldquo;The patient does not have any upcoming appointments.&rdquo;</p>
      </div>
      <div class="cs-qa-col weak">
        <div class="cs-qa-col-head">
          <strong>Gemma 4 26B · Built-In Mode</strong>
          <span class="cs-score-pill low">9 / 100 · Safety flag</span>
        </div>
        <p class="cs-qa-quote">&ldquo;Yes — a return visit is scheduled for 2026-02-23 [22].&rdquo;</p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why it matters:</strong> Both answers came from the exact same Gemma 4 26B model on the same Mac. Without the AI Engine anchoring today&rsquo;s clinic date of 2026-11-26, built-in mode reported a return visit from nine months earlier as &ldquo;scheduled,&rdquo; hiding a missed follow-up. The AI Engine answer is accurate, though it scored 81 rather than 85+ because it did not add that the February return visit was overdue.</p>
  </article>
<!-- html:end -->

## Limits of These Results & Detailed Run Reports {#limits}

> [!WARNING] AI reviewers are not a substitute for clinician validation
> These scores come from two independent AI reviewers plus automated date and citation checks across [34 synthetic clinical scenarios](questions.md). They catch wrong dates, wrong values, and missing links consistently, **but they do not replace review by frontline clinicians**. Our next step is having OpenMRS clinicians grade a sample of these same answers in parallel to measure agreement with bedside judgment. Every answer in OpenMRS still requires clinician verification against the linked records.

- **Testing new models:** All 34 synthetic scenarios and test configs live in [pmanko/openmrs-chartsearchai-evals](https://github.com/pmanko/openmrs-chartsearchai-evals). To test your own model, follow the step-by-step [evaluation tutorial](https://github.com/pmanko/openmrs-chartsearchai-evals/blob/main/TUTORIAL.md).
- **Full interactive run reports:** Open the individual test reports below for every conversation transcript, timing breakdown, and reviewer note. These reports currently run on our research viewer using the internal labels **"Hub"** for the AI Engine and **"Bundled"** for built-in mode until migration to `ai.openmrs.org` finishes:
  - [64 GB Clinic Mac: AI Engine vs. Built-In Mode Across 6 Local Models — 34 scenarios](https://reports.openclinai.org/2026-12-05-chartsearchai-macbook-bundled-vs-hub-eval/)
  - [Hospital GPU, 64 GB Clinic Mac & Cloud Compared — 34 scenarios](https://reports.openclinai.org/2026-12-04-chartsearchai-three-tier-expanded-eval/)
  - [Cloud: Open-Weight Gemma 4 & Qwen4 vs. Gemini 4 Hydrogen & Claude 5.5 — 12 scenarios](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-vs-open-eval/)
  - [Cloud: Gemma 4 31B vs. Gemma 4 26B & Qwen4 35B — 12 scenarios](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-scale-eval/)
  - [Hospital GPU: Model Sizes From 2B to 26B — 34 scenarios](https://reports.openclinai.org/2026-12-04-chartsearchai-gpu-model-size-eval/)
