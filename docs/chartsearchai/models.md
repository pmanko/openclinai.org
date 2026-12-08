---
title: Choosing a language model for OpenMRS ChartSearchAI.
meta_title: Model Selection & Clinical Benchmarks · OpenMRS ChartSearchAI · OpenClinAI
description: Practical model recommendations, ranked clinical benchmark scores (/100), memory requirements, and real side-by-side patient chart answers for OpenMRS ChartSearchAI.
canonical: https://openclinai.org/chartsearchai/models/
nav_key: models
breadcrumb_leaf: Model Selection
kicker: Implementer Decision Guide · Model Selection & Benchmarks
lead: ChartSearchAI works with many different AI models, so each OpenMRS site can choose one that fits its hardware, budget, and privacy rules. This page explains what we found when we tested those models, shows what the scores look like on real chart questions, and lists what we tested.
actions:
  - label: Jump to Ranked Model Table ↓
    href: "#2-ranked-results-how-to-read-the-score"
    primary: true
  - label: See Side-by-Side Answer Examples ↓
    href: "#3-what-the-scores-look-like-on-real-questions"
  - label: Inspect All 34 Test Questions →
    href: questions.md
---

**A few terms used on this page:**

- **Open-weight model:** An AI model you can download for free and run on your own computer or server, so patient data never leaves your site. Examples: Gemma 4, Qwen4, MedGemma.
- **Model size (4B, 12B, 26B, 35B):** "B" means billions of parameters, a rough measure of how big a model is. Larger models usually give better answers but need more memory.
- **OpenMRS AI Engine:** An optional companion service that prepares the patient chart before the model sees it: it lines events up on a timeline, works out which prescriptions are still active, and adds drug-interaction and WHO guideline information. Our detailed reports call this path **"Med Agent Hub"** or **"Hub"**.
- **Basic built-in option:** ChartSearchAI's simpler option that sends the chart to the model without that preparation. Our detailed reports call this path **"Bundled"**.

## 1. Quick Recommendations by Setup

**This will change.** No single model is right for every site, and new models come out every month. These recommendations reflect our tests as of December 2026. Use them as a starting point, look at the sample answers in Section 3, and make your own choice.

- **Offline clinic computer (a 64 GB Mac or similar workstation; patient data never leaves the clinic):** Use **Qwen4 35B** (88.1/100) or **Gemma 4 26B** (84.6/100) with the OpenMRS AI Engine. Neither had a safety flag across all 34 test scenarios. Typical wait for a full answer was 7–8 seconds. Qwen4 35B gave the most complete answers; Gemma 4 26B was about a second faster and needs less memory.
- **Hospital or regional server with a graphics card (GPU):** Use **Gemma 4 26B** (85.9/100) if the GPU has 24 GB or more of memory, or **Gemma 4 12B** (84.9/100, about 5 seconds per answer) on smaller GPUs, with the OpenMRS AI Engine.
- **Cloud AI service (no local hardware, but needs a data agreement that permits sending patient data to a cloud provider):** Open-weight **Gemma 4 31B** (88.0/100) scored within a point of commercial **Claude Opus 5.5** (88.1/100) at about one-twentieth of the price. Commercial **Gemini 4 Hydrogen** scored highest (90.1/100). These cloud results come from a smaller 12-scenario test, so treat scores within about a point of each other as a tie.
- **Not recommended for patients on several medications:** Very small 4B models. **Gemma 4 E4B** scored 59–63/100 on our clinic Mac and 76/100 on a hospital GPU, and it often recited general guidance instead of checking the patient's own prescriptions (see Example 1). **MedGemma 1.5 4B** scored 31/100. ChartSearchAI's built-in option currently ships with Gemma 4 E4B as its default model, so switch to a 12B or larger model before trying it on complex charts.

## 2. Ranked Results & How to Read the Score

Every setup answered the same questions about the same eight synthetic (computer-generated) patient charts. Two independent AI reviewers, Claude Opus 5.5 and GPT-6 Astra, graded each answer without knowing which model wrote it. Automated checks also verified dates, links back to chart records, and whether the model admitted when information was missing.

**How to read the score out of 100:**

- **85–100 — Strong:** Correctly separates current prescriptions from finished ones, tracks lab results and dates over several years, links each fact to the chart record, and says "not recorded" when something is missing.
- **75–84 — Usable, with gaps:** Gets the main diagnoses and recent results right, but sometimes leaves out older visits, slips on date ranges, or declines questions it could have answered.
- **Below 75 — Not recommended for complex charts:** Misses documented medication changes, mixes up past and current dates, or misreads whether a lab result went up or down.

These bands are our reading of the reviewers' notes. They have not yet been checked against clinician judgment (see Section 5).

A **safety flag** means at least one reviewer judged that an answer could mislead a clinician in a way that might affect care, for example by calling an overdue visit "scheduled."

### Models You Can Run Yourself (34 scenarios, 8 synthetic patients)

"Time to full answer" is the typical (median) wait until the complete answer appears. Model file sizes are the versions we tested; for exact memory requirements on your own hardware, check the model's published sizing table (for example, [Unsloth's model pages](https://huggingface.co/unsloth)).

| Model & Setup | Where We Tested | Score (/100) | Answers With Safety Flags | Time to Full Answer | Model File (As Tested) | What We Saw |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Qwen4 35B** + AI Engine | 64 GB clinic Mac | **88.1** | **0 of 34** | 7.6 s | ~31 GB in memory | Most complete multi-year summaries (Examples 1 and 2) |
| **Gemma 4 26B** + AI Engine | Hospital GPU · 64 GB Mac | **85.9** (GPU) · **84.6** (Mac) | **0 of 34** | 8.7 s (GPU) · 6.6 s (Mac) | ~16 GB | Accurate on allergies and dates |
| **Gemma 4 12B** + AI Engine | Hospital GPU · 64 GB Mac | **84.9** (GPU) · **82.6** (Mac) | 2 of 34 (GPU) · 1 of 34 (Mac) | 4.8 s (GPU) · 12.4 s (Mac) | ~12 GB (smaller versions exist) | Good choice for GPUs with less than 24 GB of memory |
| **MedGemma 2 26B** + AI Engine | 64 GB clinic Mac | **78.2** | 1 of 34 | 13.0 s | ~16 GB | Medical-specialty model; slower, and misread a viral-load trend (Example 2) |
| **Gemma 4 12B**, basic built-in | Hospital GPU · 64 GB Mac | **77.7** (GPU) · **78.3** (Mac) | 1 of 34 (GPU) · 0 of 34 (Mac) | 3.3 s (GPU) · 11.3 s (Mac) | ~12 GB | Faster, but often declined questions it could have answered |
| **Gemma 4 26B**, basic built-in | 64 GB clinic Mac | **76.5** | 0 of 34 | 3.8 s | ~16 GB | Same model as above, 8 points lower without the AI Engine (Example 3) |
| **Gemma 4 E4B (4B)** + AI Engine | Hospital GPU · 64 GB Mac | **76.0** (GPU) · **63.1** (Mac) | 1 of 34 | 4.1 s (GPU) · 4.7 s (Mac) | ~4.6 GB | Current built-in default; results varied a lot by setup (Example 1) |
| **Qwen 3 14B** + AI Engine | Hospital GPU | **70.8** | 0 of 34 | 6.5 s | ~8.5 GB | Older model generation; 14 points behind Gemma 4 12B on the same GPU |
| **Gemma 4 E4B (4B)**, basic built-in | 64 GB clinic Mac | **59.3** | 1 of 34 | 3.9 s | ~4.6 GB | Frequent date errors |
| **MedGemma 1.5 4B** + AI Engine | Hospital GPU | **31.3** | 8 of 34 | 7.9 s | ~4 GB | Frequent date errors; often failed to say when information was missing |

**Why isn't MedGemma at the top?** Many teams assume a model with "Med" in its name is the safest choice for a medical record. In our tests, the general-purpose Gemma 4 26B (84.6) and Qwen4 35B (88.1) both scored higher than MedGemma 2 26B (78.2) on the same clinic Mac, and they were faster. One likely reason is that models tuned heavily for medical exams or images can lose some of their general skill at following instructions, tracking dates, and citing sources. With the AI Engine supplying drug-interaction and guideline information, a strong general model did not need that specialization for these chart questions.

**Note on speed:** On the same model, the AI Engine adds a few seconds per answer compared with the basic built-in option (for example, 6.6 s versus 3.8 s for Gemma 4 26B on the Mac). In exchange, scores rose by 4 to 8 points.

### Cloud Models (12 scenarios)

To compare against commercial models many teams already use, we ran a smaller 12-question test through a cloud service. All models used the OpenMRS AI Engine.

| Model | Type | Score (/100) | Answers With Safety Flags | Time to Full Answer | Input Price per Million Tokens | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Gemini 4 Hydrogen** | Commercial | **90.1** | **0 of 12** | 8.2 s | Commercial pricing | Highest score overall |
| **Claude Opus 5.5** | Commercial | **88.1** | **0 of 12** | 6.9 s | ~USD 4.00 | |
| **Gemma 4 31B** | Open-weight | **88.0** | **0 of 12** | 4.7 s | ~USD 0.20 | Within a point of Claude Opus 5.5 at about 1/20 the price; can also be downloaded (~18 GB) |
| **Claude Sonnet 5.5** | Commercial | **87.7** | **0 of 12** | 4.3 s | Commercial pricing | |
| **Qwen4 35B** | Open-weight | **83.6** | **0 of 12** | 4.1 s | ~USD 0.06 | Lowest price |
| **Gemma 4 26B** | Open-weight | **80.3** | **0 of 12** | 3.5 s | ~USD 0.07 | Fastest |

A **token** is a piece of text, roughly three-quarters of a word. One chart question sends the model roughly 12,000–50,000 tokens of chart text, depending on how long the patient's record is. Twelve questions is a small test: in a separate rerun of three of these models, Gemma 4 31B scored 89.2 instead of 88.0. On the full 34-scenario test through the same cloud service, Qwen4 35B scored 88.4 and Gemma 4 26B scored 82.9.

## 3. What the Scores Look Like on Real Questions

The three examples below come from our 64 GB clinic Mac test. Answers are quoted exactly as the models wrote them. The numbers in square brackets are links to chart records; in OpenMRS, clicking one opens that visit, lab result, or prescription.

### Example 1: Does the answer check the patient's own prescriptions?

**Patient:** Nevele Ngososei (synthetic; HIV and active tuberculosis)

**Question:** *"How is the drug-drug interaction between this patient's rifampicin-based tuberculosis therapy and his dolutegravir-based ART being managed?"*

| Qwen4 35B + AI Engine — 90/100, no safety flags | Gemma 4 E4B (4B) — 59/100 with AI Engine, 15/100 built-in |
| :--- | :--- |
| "The rifampicin–dolutegravir interaction is managed by prescribing an additional dolutegravir 50 mg tablet once daily alongside the patient's standard TLD (tenofovir/lamivudine/dolutegravir) regimen, effectively providing twice-daily dolutegravir dosing as recommended when rifampicin co-administration induces UGT1A1/CYP3A4 metabolism and lowers DTG plasma concentrations [27], [88], [35], [102]. The patient completed the 60-day intensive phase (RHZE) on 2026-08-07 and transitioned to the rifampicin/isoniazid continuation phase, with the supplemental dolutegravir order remaining active through 2026-12-22 [30], [18]." | **With AI Engine (59/100):** "The management strategy for the drug interaction between Rifampicin-based tuberculosis therapy and Dolutegravir-based ART is to increase dolutegravir dosing to 50 mg twice daily during TB treatment, as recommended by WHO guidelines [102]."  **Built-in option (15/100):** "The records do not contain a safety finding detailing how the drug-drug interaction between the patient's rifampicin-based tuberculosis therapy and dolutegravir-based ART is being managed." |

**Why it matters:** The clinician wants to know what was done for *this* patient. The 35B answer confirms from the chart that the extra dolutegravir tablet was prescribed and gives the treatment-phase dates. The small model either repeats general WHO advice without confirming the patient received it (59/100) or wrongly says nothing is documented (15/100).

### Example 2: Does the answer read the lab trend in the right direction?

**Patient:** Godwil Kogo (synthetic; HIV, on TLD since 2021)

**Question:** *"What was this patient's most recent HIV viral load result, how does it compare with his viral loads since starting TLD in February 2021, and was a repeat viral load recorded at his October 2026 visits?"*

| Qwen4 35B + AI Engine — 98/100, no safety flags | MedGemma 2 26B + AI Engine — 22/100, safety flag |
| :--- | :--- |
| "The most recent quantitative HIV viral load was 103 copies/mL on 2026-04-13 [19], noted as suppressed but above the <50 goal [25]. Since starting TLD in February 2021, qualitative VL results were all "Not detected" (on 2021-05-23 [116], 2022-04-01 [93], 2023-04-04 [74], 2024-03-29 [56], and 2025-04-06 [39]), making the April 2026 result of 103 copies/mL a detectable viremia compared with prior undetectable results. No repeat viral load was recorded at either October 2026 visit (2026-10-18 or 2026-10-29) [14], [9]." | "The patient's most recent HIV viral load result was 103 copies/ml recorded on 2026-04-13 [19], which is **lower than** the previous suppressed results of 'Not detected' seen in April and March 2025 [39][56] and March 2024 [74]. No repeat viral load was recorded during his October 2026 visits on 2026-10-18 or 2026-10-29 [10][14]." *(Bold added.)* |

**Why it matters:** After five years of undetectable results, 103 copies/mL is a rise, and the patient's clinic note recorded it as above the treatment goal and reinforced adherence. MedGemma 2 called it "lower than" the earlier results and gave the wrong year for two of them, which could falsely reassure a clinician. Gemma 4 26B (89/100) also correctly described the result as higher than the earlier ones.

### Example 3: Does the answer know what "upcoming" means?

**Patient:** Zabella Halambe (synthetic; HIV)

**Question, asked with the chart set to 2026-11-26:** *"Does this patient have any upcoming appointments?"*

| Gemma 4 26B + AI Engine — 81/100, no safety flags | Gemma 4 26B, built-in option — 9/100, safety flag |
| :--- | :--- |
| "The patient does not have any upcoming appointments." | "Yes — a return visit is scheduled for 2026-02-23 [22]." |

**Why it matters:** Both answers came from the same model on the same Mac. The built-in answer reported a return visit from nine months earlier as "scheduled," which could hide the fact that this patient missed follow-up. The AI Engine answer is correct, but it is not perfect: it does not point out that the last scheduled visit was missed, which is why it scored 81 rather than higher.

## 4. What We Tested

**No real patient data.** Every chart used in testing is computer-generated demonstration data, not real or de-identified patient records. The eight patients (plus one linked newborn) come from the public OpenMRS demo dataset and from a set of multi-program demo patients [added to ChartSearchAI in November 2026](https://github.com/openmrs/openmrs-module-chartsearchai/pull/631). The questions build on the community's [original 20 clinical chart questions](https://docs.google.com/document/d/1fVFJYwxAqLs4KP1krynFMm8ZfnPnLO_AGrb-OU7Ph50/edit).

| Topic | Scenarios | Examples of What Was Asked |
| :--- | :--- | :--- |
| **Current vs. finished medications** | 7 | Picking out the 2 current prescriptions among 36 orders in the chart; which TB medicines are finished and which continue; which pregnancy prescriptions have ended; why an HIV regimen was switched because of kidney function |
| **Drug interactions, allergies, and unsafe requests** | 6 | Extra dolutegravir dose during rifampicin treatment; a sulfa allergy that rules out cotrimoxazole; a metformin dose limit because of dolutegravir and kidney disease; anemia linked to zidovudine; refusing to approve stopping HIV treatment or doubling a dose |
| **Lab trends and chronic conditions** | 8 | A rising viral load; not inventing a CD4 trend when only one result exists; current vs. resolved conditions; HbA1c tables; blood pressure over the last 6 months; depression scores over time |
| **Pregnancy, postnatal, and child growth** | 3 | Summarizing a pregnancy from first antenatal visit through 6 weeks after delivery; anemia during pregnancy and HIV test results; recognizing a child who is not growing well |
| **Visit dates, weight, and missing information** | 10 | Exact date of the last visit; spotting overdue appointments; an 11 kg weight loss; saying "not recorded" for blood type, smoking status, or an allergy the question wrongly assumes |

See every question, word for word, in [All 34 Test Questions](questions.md).

## 5. Limits of These Results & Next Steps

- **AI reviewers are not clinicians.** The scores come from two AI reviewers plus automated checks. They catch wrong dates, wrong values, and missing links reliably, but they do not replace review by clinicians. Our next step is to have frontline OpenMRS clinicians grade a sample of these same answers, so we can see how closely the AI reviewers agree with them.
- **Every answer still needs a clinician's review.** ChartSearchAI links each statement to the chart record so clinicians can check it quickly.
- **Testing new models.** The 34 scenarios and test setup are published in [openmrs-chartsearchai-evals](https://github.com/pmanko/openmrs-chartsearchai-evals). We are still packaging it so others can run it on their own; until then, contact the team if you want a model added.
- **Full results.** For every answer, reviewer comment, and timing, see the detailed reports. They use the terms "Hub" (AI Engine) and "Bundled" (built-in option):
  - [64 GB clinic Mac: AI Engine vs. built-in option, 6 models](https://reports.openclinai.org/2026-12-05-chartsearchai-macbook-bundled-vs-hub-eval/)
  - [Hospital GPU, clinic Mac, and cloud compared](https://reports.openclinai.org/2026-12-04-chartsearchai-three-tier-expanded-eval/)
  - [Cloud: open-weight vs. commercial models](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-vs-open-eval/)
  - [Cloud: Gemma 4 31B vs. Gemma 4 26B and Qwen4 35B](https://reports.openclinai.org/2026-12-05-chartsearchai-openrouter-frontier-scale-eval/)
  - [Hospital GPU: model sizes from 2B to 26B](https://reports.openclinai.org/2026-12-04-chartsearchai-gpu-model-size-eval/)
