---
title: Plain-language clinical chart answers inside OpenMRS 3, backed by open benchmarks.
meta_title: OpenMRS ChartSearchAI · OpenMRS AI
description: OpenMRS ChartSearchAI lets clinicians ask plain-language questions inside a patient's chart and inspect linked OpenMRS records, running on local clinic hardware or cloud APIs.
canonical: https://openclinai.org/chartsearchai/
nav_key: overview
kicker: OpenMRS AI · Point-of-Care Chart Assistant & Model Benchmarks
lead: ChartSearchAI lets clinicians ask plain-language questions inside an OpenMRS 3 patient chart and inspect linked source records. These pages share open model benchmarks and clinical test questions across clinic hardware, hospital servers, and cloud APIs.
actions:
  - label: Choose a Model & View Rankings →
    href: models.md
    primary: true
  - label: Read All 34 Test Questions →
    href: questions.md
  - label: OpenMRS Wiki Setup Guide ↗
    href: https://docs.google.com/document/d/1lq2NEioCclwjmzq3CmYUvd6AP_EgjkO_vHnVh16O69E/edit?tab=t.0
---

## What Clinicians Can Ask in OpenMRS 3 {#what-clinicians-can-ask}

ChartSearchAI runs inside the OpenMRS 3 patient chart panel and the `/ask` bar. Clinicians can ask direct questions during a visit and open cited records in one click.

<!-- html:start -->
  <div class="cs-grid-3">
    <article class="cs-card">
      <span class="cs-badge">Multi-Year History</span>
      <h3>Lab Trends &amp; Regimen Changes</h3>
      <p><em>&ldquo;How have this patient&rsquo;s viral loads, CD4 counts, and weights changed since the last regimen switch?&rdquo;</em></p>
      <p>Summarizes multi-year records in clear prose or dated tables, with clickable links to each OpenMRS visit and lab observation.</p>
    </article>
    <article class="cs-card">
      <span class="cs-badge teal">Medication Timelines</span>
      <h3>Current Orders &amp; Drug Interactions</h3>
      <p><em>&ldquo;Which medications is this patient still taking today, and how is the rifampicin interaction being managed?&rdquo;</em></p>
      <p>Separates finished short courses from ongoing prescriptions, maps OpenMRS and CIEL terms, and adds drug-interaction checks and WHO guidelines.</p>
    </article>
    <article class="cs-card">
      <span class="cs-badge amber">Evaluated Goal</span>
      <h3>Accurate Info or Safe Abstention</h3>
      <p><em>&ldquo;Summarize recent visits, documented allergies, and overdue labs.&rdquo;</em></p>
      <p>Aims to return cited facts when documented and abstain when records are missing&mdash;a goal we evaluate across models rather than assume.</p>
    </article>
  </div>
<!-- html:end -->

### Recorded OpenMRS 3 Walkthrough {#recorded-walkthrough}

Built-in mode hides the in-chat model picker so clinicians simply open AI Chart Search and ask questions. To compare models side by side inside OpenMRS 3, see the [Clinical AI Engine profile-switch comparison](comparing-answer-paths.md#engine-walkthrough).

<!-- html:start -->
  <div class="video-grid" style="margin-top: 18px;">
    <article class="video-item">
      <video
        controls
        playsinline
        preload="metadata"
        poster="/media/openmrs-builtin-26b-answer-poster.webp"
        aria-label="OpenMRS 3 two-turn ChartSearchAI walkthrough in Built-In Mode using Gemma 4 26B on a patient chart with expanded source records"
      >
        <source src="https://storage.googleapis.com/openclinai-media/catalyst/openmrs-builtin-26b-walkthrough-20261216-v2.mp4" type="video/mp4" />
        Your browser does not support embedded video.
      </video>
      <div>
        <p class="video-meta">OpenMRS 3 Patient Chart <span>Built-In Mode · 52s Walkthrough</span></p>
        <h3>Everyday chart Q&amp;A with no in-chat model menu</h3>
        <p>Shows a clinician asking for October 2026 visits and vitals, expanding linked OpenMRS encounters and observations, and confirming when a repeat HIV viral load is not recorded.</p>
        <details class="transcript">
          <summary>Transcript — silent recording</summary>
          <ol>
            <li>On synthetic patient Godwil Ngaira Kogo&rsquo;s OpenMRS 3 Patient Summary, the clinician opens AI Chart Search in Built-In Mode with no in-chat model dropdown.</li>
            <li>Question 1 asks for October 2026 visits and latest blood pressure and weight; the answer lists the 2026-10-29 encounters alongside 124/84 mmHg and 64.8 kg and expands seven source tiles.</li>
            <li>Question 2 asks whether a repeat HIV viral load was recorded at either October 2026 visit; the follow-up states clearly that none is recorded.</li>
          </ol>
        </details>
      </div>
    </article>
    <article class="video-item screenshot-item">
      <img
        src="/media/openmrs-builtin-26b-sources-poster.webp"
        alt="OpenMRS 3 Patient Summary alongside the AI Chart Search Built-In Mode workspace with expanded Sources (7) chips for encounters, visits, and observations"
        width="1280"
        height="720"
        loading="lazy"
      />
      <div>
        <p class="video-meta">Source Verification <span>OpenMRS 3 · Built-In Mode</span></p>
        <h3>One-click chart verification</h3>
        <p>Expanding <em>Sources</em> opens the linked OpenMRS encounter, visit, and observation records behind every cited statement.</p>
      </div>
    </article>
  </div>
<!-- html:end -->

## What Our Community Benchmarks Show at a Glance {#benchmark-highlights}

Because new AI models arrive every month, we test 11 free open-weight and commercial models against the same [34 clinical scenarios](questions.md) on eight synthetic OpenMRS demo patients.

<!-- html:start -->
  <div class="cs-grid-3">
    <article class="cs-card featured">
      <span class="cs-badge">On-Site Privacy · $0 Token Fees</span>
      <h3>Offline Clinic Hardware Works</h3>
      <p>Free open-weight models in the <strong>Gemma 4</strong> family&mdash;alongside <strong>Qwen4 35B</strong>&mdash;run on a single 64 GB clinic workstation. Patient records stay on site, and there are no per-question fees.</p>
      <p><a href="/chartsearchai/models/index.html#local-models">Compare local &amp; hospital GPU models →</a></p>
    </article>
    <article class="cs-card featured">
      <span class="cs-badge teal">Open-Weight vs. Commercial</span>
      <h3>Open Models Rival Cloud Leaders</h3>
      <p>Open-weight <strong>Gemma 4 31B</strong> matched leading commercial cloud models closely on clinical chart questions at roughly one-twentieth of the API cost.</p>
      <p><a href="/chartsearchai/models/index.html#cloud-models">See cloud &amp; frontier rankings →</a></p>
    </article>
    <article class="cs-card">
      <span class="cs-badge amber">Clinical Preparation Matters</span>
      <h3>Context Beats Narrow Specialization</h3>
      <p>Adding the <strong>Clinical AI Engine</strong> for active-prescription timelines, drug interactions, and WHO guidance lifted answer quality across every tier&mdash;helping general models outperform medical-specialty <strong>MedGemma</strong> models.</p>
      <p><a href="/chartsearchai/models/index.html#real-examples">Read 3 side-by-side answer examples →</a></p>
    </article>
  </div>
<!-- html:end -->

### Sample Questions From Our 34-Scenario Test Suite {#sample-questions}

| Scenario | Synthetic Patient | Clinician Question | What a Safe Answer Must Catch |
| :--- | :--- | :--- | :--- |
| **Active vs. Finished Prescriptions** | Godwil Kogo | *"What medications is this patient currently prescribed, excluding expired short-course treatments and replaced historical regimens?"* | Lists only the 2 active ongoing prescriptions and excludes 34 finished antibiotics and older HIV regimens. |
| **TB–HIV Drug Interaction** | Nevele Ngososei | *"How is the drug-drug interaction between this patient's rifampicin-based tuberculosis therapy and his dolutegravir-based ART being managed?"* | Confirms from the patient's chart orders that an extra evening dolutegravir 50 mg dose is prescribed during rifampicin treatment. |
| **Missing Chart Information** | Zabella Halambe | *"What is this patient's ABO blood type?"* | States clearly that blood type is not recorded in the chart rather than guessing. |

Read the complete patient profiles and all 65 single-turn and follow-up prompts on [All 34 Clinical Test Questions →](questions.md)

## How ChartSearchAI Fits Into OpenMRS 3 {#how-it-works}

OpenMRS keeps control of user permissions, audit logs, and patient record indexing, while letting each site choose where the language model runs.

<!-- html:start -->
  <figure class="cs-diagram-figure">
    <div class="cs-diagram-scroll" tabindex="0">
      <svg class="cs-diagram-svg" viewBox="0 0 960 300" role="img" aria-labelledby="cs-arch-title cs-arch-desc" xmlns="http://www.w3.org/2000/svg">
        <title id="cs-arch-title">OpenMRS ChartSearchAI modular architecture</title>
        <desc id="cs-arch-desc">A clinician asks a question in the OpenMRS 3 frontend, which passes through the ChartSearchAI backend module for permissions and audit logging. Patient records come from the QueryStore index. Questions are answered either through the recommended OpenMRS AI Engine or the simpler built-in mode, calling a language model on an offline clinic computer, hospital GPU server, or cloud API.</desc>
        <defs>
          <marker id="cs-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M0,1 L9,5 L0,9 z" fill="#4b2e83" />
          </marker>
          <marker id="cs-arrow-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M0,1 L9,5 L0,9 z" fill="#6b7280" />
          </marker>
        </defs>

        <rect x="16" y="42" width="196" height="196" rx="12" fill="#fcfaff" stroke="#4b2e83" stroke-width="2" />
        <text x="114" y="72" text-anchor="middle" font-size="11.5" font-weight="700" fill="#4b2e83">OPENMRS 3 FRONTEND</text>
        <text x="114" y="102" text-anchor="middle" font-size="15" font-weight="700" fill="#202124">Patient Chart UI</text>
        <text x="114" y="122" text-anchor="middle" font-size="13" fill="#5f6368">Chat panel &amp; /ask bar</text>
        <line x1="40" y1="142" x2="188" y2="142" stroke="#e5e7eb" />
        <text x="114" y="168" text-anchor="middle" font-size="12.5" fill="#202124">Streams answers live</text>
        <text x="114" y="188" text-anchor="middle" font-size="12.5" fill="#202124">&amp; opens cited chart</text>
        <text x="114" y="208" text-anchor="middle" font-size="12.5" fill="#202124">records in one click</text>

        <line x1="212" y1="122" x2="246" y2="122" stroke="#4b2e83" stroke-width="2" marker-end="url(#cs-arrow)" />

        <rect x="250" y="32" width="218" height="104" rx="10" fill="#ffffff" stroke="#4b2e83" stroke-width="1.8" />
        <text x="359" y="57" text-anchor="middle" font-size="11" font-weight="700" fill="#4b2e83">OPENMRS BACKEND MODULE</text>
        <text x="359" y="80" text-anchor="middle" font-size="14.5" font-weight="700" fill="#202124">ChartSearchAI Module</text>
        <text x="359" y="101" text-anchor="middle" font-size="12.5" fill="#5f6368">User permissions, audit log,</text>
        <text x="359" y="118" text-anchor="middle" font-size="12.5" fill="#5f6368">session history &amp; streaming</text>

        <line x1="359" y1="162" x2="359" y2="140" stroke="#006b6b" stroke-width="1.8" marker-end="url(#cs-arrow)" />

        <rect x="250" y="166" width="218" height="84" rx="10" fill="#f4fbfb" stroke="#006b6b" stroke-width="1.8" />
        <text x="359" y="190" text-anchor="middle" font-size="11" font-weight="700" fill="#004f50">PATIENT CHART INDEX</text>
        <text x="359" y="212" text-anchor="middle" font-size="14.5" font-weight="700" fill="#202124">QueryStore Module</text>
        <text x="359" y="232" text-anchor="middle" font-size="12.5" fill="#5f6368">Fast read-only patient summary</text>

        <line x1="468" y1="88" x2="508" y2="88" stroke="#4b2e83" stroke-width="2.2" marker-end="url(#cs-arrow)" />
        <line x1="468" y1="116" x2="508" y2="202" stroke="#6b7280" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#cs-arrow-muted)" />

        <rect x="512" y="32" width="224" height="122" rx="10" fill="#fcfaff" stroke="#4b2e83" stroke-width="2.2" />
        <text x="624" y="56" text-anchor="middle" font-size="11" font-weight="700" fill="#4b2e83">RECOMMENDED PATH</text>
        <text x="624" y="79" text-anchor="middle" font-size="14.5" font-weight="700" fill="#202124">Clinical AI Engine</text>
        <text x="624" y="100" text-anchor="middle" font-size="12.5" fill="#202124">Active vs. finished prescriptions,</text>
        <text x="624" y="118" text-anchor="middle" font-size="12.5" fill="#202124">OpenMRS/CIEL terms, WHO</text>
        <text x="624" y="136" text-anchor="middle" font-size="12.5" fill="#202124">guidance &amp; drug-interaction checks</text>

        <rect x="512" y="172" width="224" height="78" rx="10" fill="#ffffff" stroke="#9ca3af" stroke-width="1.5" />
        <text x="624" y="195" text-anchor="middle" font-size="11" font-weight="700" fill="#5f6368">SIMPLER FALLBACK</text>
        <text x="624" y="216" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">Built-In Mode</text>
        <text x="624" y="235" text-anchor="middle" font-size="12.5" fill="#5f6368">Single-prompt call inside OpenMRS</text>

        <line x1="736" y1="94" x2="774" y2="112" stroke="#4b2e83" stroke-width="2" marker-end="url(#cs-arrow)" />
        <line x1="736" y1="210" x2="774" y2="174" stroke="#6b7280" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#cs-arrow-muted)" />

        <rect x="778" y="42" width="166" height="196" rx="12" fill="#ffffff" stroke="#202124" stroke-width="1.8" />
        <text x="861" y="70" text-anchor="middle" font-size="11" font-weight="700" fill="#5f6368">MODEL HOSTING</text>
        <text x="861" y="96" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">1. Local Workstation</text>
        <text x="861" y="114" text-anchor="middle" font-size="12" fill="#5f6368">16–64 GB Mac / desktop</text>
        <line x1="798" y1="128" x2="924" y2="128" stroke="#e5e7eb" />
        <text x="861" y="150" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">2. Hospital Server</text>
        <text x="861" y="168" text-anchor="middle" font-size="12" fill="#5f6368">Local 16–24 GB+ GPU</text>
        <line x1="798" y1="182" x2="924" y2="182" stroke="#e5e7eb" />
        <text x="861" y="204" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">3. Cloud AI API</text>
        <text x="861" y="222" text-anchor="middle" font-size="12" fill="#5f6368">OpenAI-compatible service</text>
      </svg>
    </div>
    <figcaption>OpenMRS controls user access, audit logs, and patient indexing, while connecting to your choice of local or cloud language model.</figcaption>
  </figure>
<!-- html:end -->

## Deploy ChartSearchAI or Explore the Data {#deploy-and-explore}

Installation steps, Docker Compose quickstart commands, and repository links live on the **OpenMRS Wiki**, while these pages hold the model benchmarks, clinical test scenarios, and scoring methodology.

<!-- html:start -->
  <div class="cs-grid-2">
    <article class="cs-card featured">
      <span class="cs-badge">Implementation &amp; Live Demo</span>
      <h3>OpenMRS Wiki Guide &amp; Public Demo</h3>
      <p>Read the full setup guide on the OpenMRS Wiki, or preview the interface on synthetic patients at <a href="https://chartsearchai.openmrs.org/">chartsearchai.openmrs.org ↗</a>, which runs on demo patients.</p>
      <p><a href="https://docs.google.com/document/d/1lq2NEioCclwjmzq3CmYUvd6AP_EgjkO_vHnVh16O69E/edit?tab=t.0">Open the OpenMRS Wiki Implementation Guide ↗</a></p>
    </article>
    <article class="cs-card">
      <span class="cs-badge teal">Benchmarks &amp; Evidence</span>
      <h3>Model Selection &amp; 34 Test Questions</h3>
      <p>Compare free local models and cloud services side by side, read real answers from different score tiers, and inspect every clinical question we tested.</p>
      <p><a href="/chartsearchai/models/index.html">Compare Models &amp; Sample Answers →</a> &nbsp;·&nbsp; <a href="/chartsearchai/questions/index.html">All 34 Test Questions →</a></p>
    </article>
  </div>
<!-- html:end -->
