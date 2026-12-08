---
title: Choosing a language model for OpenMRS ChartSearchAI.
meta_title: Model Selection & Clinical Benchmarks · OpenMRS AI (ai.openmrs.org Preview)
description: Practical model recommendations, ranked clinical benchmark scores (/100), file sizes, and real side-by-side patient chart answers for OpenMRS ChartSearchAI.
canonical: https://openclinai.org/chartsearchai/models/
nav_key: models
breadcrumb_leaf: Model Selection
kicker: Implementer Decision Guide · Model Selection & Benchmarks
lead: ChartSearchAI works with many different AI models, so each OpenMRS site can choose one that fits its hardware, budget, and privacy rules. This page explains what we found when we tested those models, shows what the scores look like on real chart questions, and links to every question we asked.
actions:
  - label: Jump to Ranked Model Table ↓
    href: "#ranked-models"
    primary: true
  - label: See Side-by-Side Answer Examples ↓
    href: "#real-examples"
  - label: Read All 34 Test Questions →
    href: questions.md
---

## Quick Terms & Setup Recommendations {#tldr}

> [!NOTE] Four terms used on this page
> **Open-weight model:** An AI model you can download for free and run on your own computer or server, so patient data never leaves your site (for example, Gemma 4, Qwen4, MedGemma).
>
> **Model size (4B, 12B, 26B, 35B):** "B" stands for billions of parameters, a rough measure of how large a model is. Larger models usually give better answers on long charts but need more memory.
>
> **OpenMRS AI Engine (`openmrs-ai-engine`):** An optional companion service that prepares the patient chart before the model sees it—lining events up on a timeline, working out which prescriptions are still active, and adding drug-interaction and WHO guideline information. *(Our detailed run reports label this path **"Hub"**.)*
>
> **Basic built-in option:** ChartSearchAI's simpler option inside OpenMRS that sends the chart to the model without that preparation. *(Our detailed run reports label this path **"Bundled"**.)*

> [!IMPORTANT] This landscape changes quickly — use data, not a fixed mandate
> No single model is right for every clinic, and new models come out every month. The starting points below reflect our tests across [34 synthetic OpenMRS clinical scenarios](questions.md) as of December 2026. Review the sample answers in Section 3 for your site's privacy rules and hardware budget.

<!-- html:start -->
  <div class="cs-grid-2">
    <article class="cs-card featured">
      <span class="cs-badge">Offline Clinic Computer · 100% Local Data</span>
      <h3>64 GB Mac or Clinic Workstation</h3>
      <p><strong>Starting point:</strong> <strong>Qwen4 35B</strong> (88.1/100, 7.6 s) or <strong>Gemma 4 26B</strong> (84.6/100, 6.6 s) with the OpenMRS AI Engine.</p>
      <ul>
        <li>Neither model had a safety flag across all 34 test scenarios, and patient data never leaves the clinic.</li>
        <li><strong>Qwen4 35B</strong> gave the most complete multi-year summaries (~31 GB in memory); <strong>Gemma 4 26B</strong> was ~1 second faster on a smaller file (~16 GB).</li>
      </ul>
    </article>
    <article class="cs-card featured">
      <span class="cs-badge teal">Hospital or Regional Server · On-Site Network</span>
      <h3>Server With a Graphics Card (GPU)</h3>
      <p><strong>Starting point:</strong> <strong>Gemma 4 26B</strong> on 24 GB+ GPUs (85.9/100, 8.7 s) or <strong>Gemma 4 12B</strong> on 16–24 GB GPUs (84.9/100, 4.8 s) with the AI Engine.</p>
      <ul>
        <li><strong>Gemma 4 12B</strong> (~12 GB file as tested; smaller ~8 GB versions exist) fits single-GPU hospital servers that cannot load 26B–35B models.</li>
        <li>Adding the AI Engine raised GPU 12B scores by 7.2 points over the basic built-in option (84.9 vs. 77.7/100).</li>
      </ul>
    </article>
    <article class="cs-card">
      <span class="cs-badge">Cloud AI Service · No Local GPU Hardware</span>
      <h3>Cloud API (Requires Data Agreement)</h3>
      <p><strong>Starting point:</strong> Open-weight <strong>Gemma 4 31B</strong> (88.0/100, 4.7 s) or commercial <strong>Gemini 4 Hydrogen</strong> (90.1/100) / <strong>Claude Opus 5.5</strong> (88.1/100).</p>
      <ul>
        <li>Requires institutional policy approval before sending real patient records to an external cloud provider.</li>
        <li>On a 12-question cloud test, open-weight <strong>Gemma 4 31B</strong> scored within a point of <strong>Claude Opus 5.5</strong> at roughly 1/20 the price (~USD 4 vs. ~USD 80 per 1,000 full-chart questions).</li>
      </ul>
    </article>
    <article class="cs-card caution">
      <span class="cs-badge red">Not Recommended for Multi-Medication Charts</span>
      <h3>Very Small 4B Models &amp; Unchanged Built-In Default</h3>
      <p><strong>Avoid on complex charts:</strong> <strong>Gemma 4 E4B (4B)</strong> (59.3–63.1/100 on clinic Mac; 76.0/100 on hospital GPU) and <strong>MedGemma 1.5 4B</strong> (31.3/100).</p>
      <ul>
        <li>Often recite general guidelines without checking the patient&rsquo;s own prescriptions (see <a href="#example-tb-hiv">Example 1</a>) or mix up dates.</li>
        <li>ChartSearchAI&rsquo;s built-in option currently lists <code>gemma-4-E4B</code> as its default in <code>config.xml</code>; switch to a 12B+ model before testing complex charts.</li>
      </ul>
    </article>
  </div>
<!-- html:end -->

## Ranked Results & How to Read the Score {#ranked-models}

Every setup answered the same questions about the same eight computer-generated OpenMRS patient charts (no real patient data). Two independent AI reviewers—Claude Opus 5.5 and GPT-6 Astra—graded each answer without knowing which model wrote it, alongside automated checks on dates, chart record links, and missing information.

<!-- html:start -->
  <div class="cs-score-key" role="region" aria-label="How to read the score out of 100">
    <div class="cs-band high">
      <strong>85 – 100 · Strong</strong>
      <p>Correctly separates current prescriptions from finished ones, tracks lab results and dates over several years, links each fact to the chart record, and says &ldquo;not recorded&rdquo; when information is missing.</p>
    </div>
    <div class="cs-band mid">
      <strong>75 – 84 · Usable, With Gaps</strong>
      <p>Gets the main diagnoses and recent results right, but sometimes leaves out older visits, slips on date ranges, or declines questions it could have answered from the chart.</p>
    </div>
    <div class="cs-band low">
      <strong>Below 75 · Not Recommended for Complex Charts</strong>
      <p>Misses documented medication changes, mixes up past and current dates, or misreads whether a lab result went up or down.</p>
    </div>
  </div>
<!-- html:end -->

These three score bands reflect our reading of the reviewers' notes; they have not yet been checked against frontline clinician grading (see [Limits & Next Steps](#limits)). A **safety flag** means at least one reviewer judged that an answer could mislead a clinician in a way that might affect care—for example, calling an overdue visit "scheduled."

### 1. Models You Can Run Yourself (34 Scenarios, 8 Synthetic Patients) {#local-models}

"Time to Full Answer" is the typical (median) wait until the complete answer finishes. Model file sizes show the versions we tested; for exact memory needs on your own hardware, check published model sizing guides such as [Unsloth's model pages](https://huggingface.co/unsloth).

| Model & Setup | Where We Tested | Score (/100) | Answers With Safety Flags | Time to Full Answer | Model File (As Tested) | What We Saw |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Qwen4 35B** + AI Engine | 64 GB clinic Mac | **88.1 / 100** | **0 of 34** | 7.6 s | ~31 GB in memory ([Unsloth](https://huggingface.co/unsloth)) | Most complete multi-year summaries ([Example 1](#example-tb-hiv), [Example 2](#example-medgemma)) |
| **Gemma 4 26B** + AI Engine | Hospital GPU<br>64 GB clinic Mac | **85.9 / 100** *(GPU)*<br>**84.6 / 100** *(Mac)* | **0 of 34**<br>**0 of 34** | 8.7 s *(GPU)*<br>6.6 s *(Mac)* | ~16 GB ([Unsloth](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF)) | Accurate on allergies and dates ([Example 3](#example-appointments)) |
| **Gemma 4 12B** + AI Engine | Hospital GPU<br>64 GB clinic Mac | **84.9 / 100** *(GPU)*<br>**82.6 / 100** *(Mac)* | 2 of 34 *(GPU)*<br>1 of 34 *(Mac)* | 4.8 s *(GPU)*<br>12.4 s *(Mac)* | ~12 GB; ~8 GB version exists ([Unsloth](https://huggingface.co/unsloth/gemma-4-12B-it-GGUF)) | Good choice for GPUs with less than 24 GB of memory |
| **MedGemma 2 26B** + AI Engine | 64 GB clinic Mac | **78.2 / 100** | 1 of 34 | 13.0 s | ~16 GB ([Unsloth](https://huggingface.co/unsloth)) | Medical-specialty model; slower, and misread a viral-load trend ([Example 2](#example-medgemma)) |
| **Gemma 4 12B**, basic built-in | Hospital GPU<br>64 GB clinic Mac | **77.7 / 100** *(GPU)*<br>**78.3 / 100** *(Mac)* | 1 of 34 *(GPU)*<br>0 of 34 *(Mac)* | 3.3 s *(GPU)*<br>11.3 s *(Mac)* | ~12 GB ([Unsloth](https://huggingface.co/unsloth/gemma-4-12B-it-GGUF)) | Faster, but often declined questions it could have answered |
| **Gemma 4 26B**, basic built-in | 64 GB clinic Mac | **76.5 / 100** | 0 of 34 | 3.8 s | ~16 GB ([Unsloth](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF)) | Same model as above, 8.1 points lower without the AI Engine ([Example 3](#example-appointments)) |
| **Gemma 4 E4B (4B)** + AI Engine | Hospital GPU<br>64 GB clinic Mac | **76.0 / 100** *(GPU)*<br>**63.1 / 100** *(Mac)* | 1 of 34<br>1 of 34 | 4.1 s *(GPU)*<br>4.7 s *(Mac)* | ~4.6 GB ([Unsloth](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF)) | Current built-in default; varied widely by setup ([Example 1](#example-tb-hiv)) |
| **Qwen 3 14B** + AI Engine | Hospital GPU | **70.8 / 100** | 0 of 34 | 6.5 s | ~8.5 GB ([Unsloth](https://huggingface.co/unsloth)) | Older model generation; 14 points behind Gemma 4 12B on the same GPU |
| **Gemma 4 E4B (4B)**, basic built-in | 64 GB clinic Mac | **59.3 / 100** | 1 of 34 | 3.9 s | ~4.6 GB ([Unsloth](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF)) | Frequent date errors; missed documented prescriptions ([Example 1](#example-tb-hiv)) |
| **MedGemma 1.5 4B** + AI Engine | Hospital GPU | **31.3 / 100** | 8 of 34 | 7.9 s | ~4 GB ([Unsloth](https://huggingface.co/unsloth/medgemma-1.5-4b-it-GGUF)) | Frequent date errors; often failed to say when information was missing |

> [!NOTE] Why isn't MedGemma at the top?
> Many teams naturally assume a model with "Med" in its name is the safest choice for an electronic medical record. In our tests, general-purpose **Gemma 4 26B** (84.6/100, 6.6 s) and **Qwen4 35B** (88.1/100, 7.6 s) both scored higher than **MedGemma 2 26B** (78.2/100, 13.0 s) on the same 64 GB clinic Mac. One likely reason is that models tuned heavily for medical exams or imaging can lose general skill at following multi-part instructions, tracking dates, and linking claims to records—whereas with `openmrs-ai-engine` supplying drug-interaction rules and WHO guidelines, a strong general model handled complex patient histories more reliably.

**Speed vs. quality trade-off:** On the same model, adding `openmrs-ai-engine` adds a few seconds per answer compared with the basic built-in option (for example, 6.6 s vs. 3.8 s on Gemma 4 26B on the Mac) in exchange for a 4-to-8-point jump in clinical quality.

### 2. Cloud Models: Open-Weight vs. Commercial Leaders (12 Scenarios) {#cloud-models}

To compare open-weight models against commercial cloud services many teams already use, we ran a smaller 12-scenario test through a cloud provider. Every model below used `openmrs-ai-engine`.

| Model | Type | Score (/100) | Answers With Safety Flags | Time to Full Answer | Approx. Cost per 1,000 Questions *(Input Rate)* | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Gemini 4 Hydrogen** | Commercial | **90.1 / 100** | **0 of 12** | 8.2 s | Commercial pricing | Highest score overall |
| **Claude Opus 5.5** | Commercial | **88.1 / 100** | **0 of 12** | 6.9 s | ~USD 60–80 *(~USD 4.00 / 1M tokens)* | Commercial comparison point |
| **Gemma 4 31B** | **Open-weight** | **88.0 / 100** | **0 of 12** | 4.7 s | **~USD 3–5** *(~USD 0.20 / 1M tokens)* | Within a point of Claude Opus 5.5 at ~1/20 the price; also downloadable (~18 GB, [Unsloth](https://huggingface.co/unsloth/gemma-4-31B-it-GGUF)) |
| **Claude Sonnet 5.5** | Commercial | **87.7 / 100** | **0 of 12** | 4.3 s | Commercial pricing | Fast commercial option |
| **Qwen4 35B** | **Open-weight** | **83.6 / 100** | **0 of 12** | 4.1 s | **~USD 1–2** *(~USD 0.06 / 1M tokens)* | Lowest API cost; scored 88.4/100 on the full 34-scenario cloud run |
| **Gemma 4 26B** | **Open-weight** | **80.3 / 100** | **0 of 12** | **3.5 s** | **~USD 1–2** *(~USD 0.07 / 1M tokens)* | Fastest cloud response; scored 82.9/100 on the full 34-scenario cloud run |

A **token** is roughly three-quarters of a word; one full-chart question sends roughly 15,000–25,000 tokens of chart text depending on how long the patient's history is. Because 12 scenarios is a small test, treat scores within about a point of each other as a tie (in a separate 3-model rerun on the same 12 scenarios, Gemma 4 31B scored 89.2 instead of 88.0).

## What the Scores Look Like on Real Questions {#real-examples}

The three examples below come from our 64 GB clinic Mac test. Answers are quoted word for word as the models wrote them. Numbers in square brackets (`[27]`, `[19]`) are links to OpenMRS chart records; clicking one inside OpenMRS opens that prescription, lab result, or visit note.

<!-- html:start -->
  <article id="example-tb-hiv" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 1 · 35B vs. Default 4B Model · Synthetic Patient: Nevele Ngososei (HIV &amp; Active Tuberculosis)</span>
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
          <strong>Gemma 4 E4B (4B) · AI Engine (59) &amp; Built-In (15)</strong>
          <span class="cs-score-pill low">59 &amp; 15 / 100</span>
        </div>
        <p class="cs-qa-quote"><strong>With AI Engine (59/100):</strong> &ldquo;The management strategy for the drug interaction between Rifampicin-based tuberculosis therapy and Dolutegravir-based ART is to increase dolutegravir dosing to 50 mg twice daily during TB treatment, as recommended by WHO guidelines [102].&rdquo;<br /><br /><strong>Built-in option (15/100):</strong> &ldquo;The records do not contain a safety finding detailing how the drug-drug interaction between the patient&rsquo;s rifampicin-based tuberculosis therapy and dolutegravir-based ART is being managed.&rdquo;</p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why it matters:</strong> The clinician needs to know what was prescribed for <em>this</em> patient. The 35B answer confirms from the chart that the extra dolutegravir tablet was ordered (<code>[27]</code>, <code>[88]</code>) and gives the treatment-phase dates. The 4B model either repeats general WHO advice without checking whether the patient received it (59/100) or wrongly says nothing is documented (15/100).</p>
  </article>

  <article id="example-medgemma" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 2 · General Model vs. MedGemma 2 · Synthetic Patient: Godwil Kogo (HIV, on TLD Since 2021)</span>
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
        <p class="cs-qa-quote">&ldquo;The patient&rsquo;s most recent HIV viral load result was 103 copies/ml recorded on 2026-04-13 [19], which is <strong>lower than</strong> the previous suppressed results of &lsquo;Not detected&rsquo; seen in April and March 2025 [39][56] and March 2024 [74]. No repeat viral load was recorded during his October 2026 visits on 2026-10-18 or 2026-10-29 [10][14].&rdquo; <em>(Bold added.)</em></p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why it matters:</strong> After five years of undetectable results, 103 copies/mL is an upward rise, and the patient&rsquo;s clinic note recorded it as above the treatment goal and reinforced adherence. MedGemma 2 called it &ldquo;lower than&rdquo; the earlier results and gave the wrong year for two labs, which could falsely reassure a clinician. Gemma 4 26B (89/100) also correctly described 103 copies/mL as higher than the earlier results.</p>
  </article>

  <article id="example-appointments" class="cs-qa-card">
    <div class="cs-qa-header">
      <span class="cs-qa-meta">Example 3 · AI Engine vs. Built-In Option on the Same Model · Synthetic Patient: Zabella Halambe</span>
      <h3>Does the answer know what &ldquo;upcoming&rdquo; means?</h3>
      <p class="cs-qa-question"><strong>Clinician Question (asked with the chart date set to 2026-11-26):</strong> &ldquo;Does this patient have any upcoming appointments?&rdquo;</p>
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
          <strong>Gemma 4 26B · Built-In Option</strong>
          <span class="cs-score-pill low">9 / 100 · Safety flag</span>
        </div>
        <p class="cs-qa-quote">&ldquo;Yes — a return visit is scheduled for 2026-02-23 [22].&rdquo;</p>
      </div>
    </div>
    <p class="cs-qa-note"><strong>Why it matters:</strong> Both answers came from the exact same Gemma 4 26B model on the same Mac. Without the AI Engine anchoring today&rsquo;s clinic date (2026-11-26), the built-in option reported a return visit from nine months earlier as &ldquo;scheduled,&rdquo; hiding a missed follow-up. The AI Engine answer is accurate, though it scored 81 rather than higher because it did not add that the February return visit had been missed.</p>
  </article>
<!-- html:end -->

## Limits of These Results & Detailed Run Reports {#limits}

> [!WARNING] AI reviewers are not a substitute for clinician validation
> These scores come from two independent AI reviewers plus automated date and citation checks across [34 synthetic clinical scenarios](questions.md). They catch wrong dates, wrong values, and missing links consistently, **but they do not replace review by frontline clinicians**. Our next step is having OpenMRS clinicians grade a sample of these same answers in parallel so we can measure how closely the automated scores match bedside judgment. Every answer in OpenMRS still requires clinician review against the linked records.

- **Testing new models:** All 34 synthetic scenarios and test configs are published in [pmanko/openmrs-chartsearchai-evals](https://github.com/pmanko/openmrs-chartsearchai-evals). Standalone one-command packaging is in progress (see [Architecture & Scoring](comparing-answer-paths.md)); until it lands, contact the team if you want a new model added to the comparison.
- **Full interactive run reports:** For every conversation transcript, timing chart, and reviewer note, open the individual test reports below *(currently hosted on our research report viewer using the labels **"Hub"** for AI Engine and **"Bundled"** for the built-in option while we migrate them to `ai.openmrs.org`)*:
  - [64 GB Clinic Mac: AI Engine vs. Built-In Option Across 6 Local Models (34 Scenarios)](https://reports.openclinai.org/2026-12-05-chartsearchai-macbook-bundled-vs-hub-eval/)
  - [Hospital GPU, 64 GB Clinic Mac & Cloud Compared (34 Scenarios)](https://reports.openclinai.org/2026-12-04-chartsearchai-three-tier-expanded-eval/)
  - [Cloud: Open-Weight Gemma 4 & Qwen4 vs. Gemini 4 Hydrogen & Claude 5.5 (12 Scenarios)](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-vs-open-eval/)
  - [Cloud: Gemma 4 31B vs. Gemma 4 26B & Qwen4 35B (12 Scenarios)](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-scale-eval/)
  - [Hospital GPU: Model Sizes From 2B to 26B (34 Scenarios)](https://reports.openclinai.org/2026-12-04-chartsearchai-gpu-model-size-eval/)
