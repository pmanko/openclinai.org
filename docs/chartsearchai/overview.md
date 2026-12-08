---
title: Ask plain-language questions inside an OpenMRS patient chart.
meta_title: OpenMRS ChartSearchAI · Overview & Setup · OpenClinAI
description: OpenMRS ChartSearchAI lets clinicians ask plain-language questions about a patient's chart and get answers linked directly to OpenMRS visits, labs, medications, and notes.
canonical: https://openclinai.org/chartsearchai/
nav_key: overview
kicker: OpenMRS ChartSearchAI · Point-of-Care EHR Assistant
lead: Instead of clicking through years of visits, lab results, prescriptions, and free-text notes during a brief appointment, clinicians can ask direct questions inside OpenMRS 3 and verify every claim in one click while keeping patient records private.
actions:
  - label: Choose a Model & View Rankings →
    href: models.md
    primary: true
  - label: Try Locally with Docker ↓
    href: "#quickstart"
  - label: Browse All 34 Test Questions →
    href: questions.md
---

## What Clinicians Can Ask {#what-clinicians-can-ask}

ChartSearchAI runs directly inside the OpenMRS 3 patient chart workspace and from the `/ask` bar. Every clinical claim links back to the specific OpenMRS observation, order, allergy, or visit note it came from.

<!-- html:start -->
  <div class="cs-grid-3">
    <article class="cs-card">
      <span class="cs-badge">Longitudinal Trends</span>
      <h3>Multi-Year Lab &amp; Condition History</h3>
      <p><em>&ldquo;How have this patient&rsquo;s viral loads, CD4 counts, and weights changed since the last regimen switch?&rdquo;</em></p>
      <p>Summarizes multi-year records in clear prose or dated tables, with clickable links to each underlying OpenMRS encounter and lab result.</p>
    </article>
    <article class="cs-card">
      <span class="cs-badge teal">Medication Safety</span>
      <h3>Active Orders &amp; Drug Interactions</h3>
      <p><em>&ldquo;Which medications is this patient still taking today, and how is the rifampicin interaction being managed?&rdquo;</em></p>
      <p>Separates completed short courses from active prescriptions, translates local OpenMRS and CIEL terms, and checks drug interactions and WHO guidance.</p>
    </article>
    <article class="cs-card">
      <span class="cs-badge amber">Missing Data Honesty</span>
      <h3>Says &ldquo;Not in the Chart&rdquo; Instead of Guessing</h3>
      <p><em>&ldquo;What is this patient&rsquo;s blood type, and are potassium labs documented?&rdquo;</em></p>
      <p>When tests, allergies, or history are absent from OpenMRS, ChartSearchAI states clearly what is not recorded rather than inventing plausible values.</p>
    </article>
  </div>
<!-- html:end -->

### Recorded OpenMRS 3 Walkthrough {#recorded-walkthrough}

<!-- html:start -->
  <div class="video-grid" style="margin-top: 18px;">
    <article class="video-item">
      <video
        controls
        playsinline
        preload="metadata"
        poster="/media/openmrs-answer-poster.webp"
        aria-label="OpenMRS 3 multi-turn ChartSearchAI demonstration using Gemma 4 12B with source record links"
      >
        <source src="https://storage.googleapis.com/openclinai-media/catalyst/openmrs-12b-multiturn-demo.mp4" type="video/mp4" />
        Your browser does not support embedded video.
      </video>
      <div>
        <p class="video-meta">OpenMRS 3 Patient Chart <span>Gemma 4 12B · Multi-turn Q&amp;A</span></p>
        <h3>Multi-turn chart conversation with linked evidence</h3>
        <p>Shows a clinician asking follow-up questions inside an OpenMRS patient chart, streaming answers live, and inspecting the cited chart records behind each statement.</p>
        <details class="transcript">
          <summary>Transcript (silent recording)</summary>
          <ol>
            <li>A clinician opens ChartSearchAI inside an OpenMRS patient chart and asks an initial clinical question.</li>
            <li>The answer streams live into the panel, followed by clickable reference tiles pointing to the source OpenMRS records.</li>
            <li>The clinician asks follow-up questions in the same session, keeping prior chart context across turns.</li>
          </ol>
        </details>
      </div>
    </article>
    <article class="video-item screenshot-item">
      <img
        src="/media/openmrs-evidence-poster.webp"
        alt="OpenMRS patient chart showing the ChartSearchAI side panel with verified source record tiles for a longitudinal weight question"
        width="1280"
        height="720"
        loading="lazy"
      />
      <div>
        <p class="video-meta">Source Verification <span>OpenMRS 3</span></p>
        <h3>One-click chart record verification</h3>
        <p>Each reference tile displays the OpenMRS record type, clinical date, recorded value, and direct link back to the patient chart entry.</p>
      </div>
    </article>
  </div>
<!-- html:end -->

## How It Works in OpenMRS 3 {#how-it-works}

ChartSearchAI separates patient permissions and record indexing inside OpenMRS from the language model that drafts answers, so clinics can swap models or move between local hardware and cloud services without changing their OpenMRS workflow.

<!-- html:start -->
  <figure class="cs-diagram-figure">
    <div class="cs-diagram-scroll" tabindex="0">
      <svg class="cs-diagram-svg" viewBox="0 0 960 300" role="img" aria-labelledby="cs-arch-title cs-arch-desc" xmlns="http://www.w3.org/2000/svg">
        <title id="cs-arch-title">OpenMRS ChartSearchAI modular architecture</title>
        <desc id="cs-arch-desc">A clinician asks a question in the OpenMRS 3 frontend, which passes through the ChartSearchAI backend module for permissions and audit logging. Patient records come from the QueryStore index. Questions are answered either through the recommended OpenMRS AI Engine (adding timeline, terminology, WHO guideline, and drug-interaction checks) or the simpler built-in Java option, calling a language model on an offline clinic computer, hospital GPU server, or cloud API.</desc>
        <defs>
          <marker id="cs-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M0,1 L9,5 L0,9 z" fill="#4b2e83" />
          </marker>
          <marker id="cs-arrow-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M0,1 L9,5 L0,9 z" fill="#6b7280" />
          </marker>
        </defs>

        <!-- Column 1: OpenMRS 3 UI -->
        <rect x="16" y="42" width="196" height="196" rx="12" fill="#fcfaff" stroke="#4b2e83" stroke-width="2" />
        <text x="114" y="72" text-anchor="middle" font-size="11.5" font-weight="700" fill="#4b2e83">OPENMRS 3 FRONTEND</text>
        <text x="114" y="102" text-anchor="middle" font-size="15" font-weight="700" fill="#202124">Patient Chart UI</text>
        <text x="114" y="122" text-anchor="middle" font-size="13" fill="#5f6368">Chat panel &amp; /ask bar</text>
        <line x1="40" y1="142" x2="188" y2="142" stroke="#e5e7eb" />
        <text x="114" y="168" text-anchor="middle" font-size="12.5" fill="#202124">Streams answers live</text>
        <text x="114" y="188" text-anchor="middle" font-size="12.5" fill="#202124">&amp; opens cited chart</text>
        <text x="114" y="208" text-anchor="middle" font-size="12.5" fill="#202124">records in one click</text>

        <!-- Arrow 1 -> 2 -->
        <line x1="212" y1="122" x2="246" y2="122" stroke="#4b2e83" stroke-width="2" marker-end="url(#cs-arrow)" />

        <!-- Column 2: OpenMRS Core Modules -->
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

        <!-- Arrows 2 -> 3 -->
        <line x1="468" y1="88" x2="508" y2="88" stroke="#4b2e83" stroke-width="2.2" marker-end="url(#cs-arrow)" />
        <line x1="468" y1="116" x2="508" y2="202" stroke="#6b7280" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#cs-arrow-muted)" />

        <!-- Column 3: Answer Orchestration -->
        <rect x="512" y="32" width="224" height="122" rx="10" fill="#fcfaff" stroke="#4b2e83" stroke-width="2.2" />
        <text x="624" y="56" text-anchor="middle" font-size="11" font-weight="700" fill="#4b2e83">RECOMMENDED PATH</text>
        <text x="624" y="79" text-anchor="middle" font-size="14.5" font-weight="700" fill="#202124">OpenMRS AI Engine</text>
        <text x="624" y="100" text-anchor="middle" font-size="12.5" fill="#202124">Active vs. stopped order timeline,</text>
        <text x="624" y="118" text-anchor="middle" font-size="12.5" fill="#202124">OpenMRS/CIEL terms, WHO</text>
        <text x="624" y="136" text-anchor="middle" font-size="12.5" fill="#202124">guidance &amp; drug-interaction checks</text>

        <rect x="512" y="172" width="224" height="78" rx="10" fill="#ffffff" stroke="#9ca3af" stroke-width="1.5" />
        <text x="624" y="195" text-anchor="middle" font-size="11" font-weight="700" fill="#5f6368">SIMPLER FALLBACK</text>
        <text x="624" y="216" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">Built-In Java Option</text>
        <text x="624" y="235" text-anchor="middle" font-size="12.5" fill="#5f6368">Single-prompt call inside OpenMRS</text>

        <!-- Arrows 3 -> 4 -->
        <line x1="736" y1="94" x2="774" y2="112" stroke="#4b2e83" stroke-width="2" marker-end="url(#cs-arrow)" />
        <line x1="736" y1="210" x2="774" y2="174" stroke="#6b7280" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#cs-arrow-muted)" />

        <!-- Column 4: Language Model Hosting -->
        <rect x="778" y="42" width="166" height="196" rx="12" fill="#ffffff" stroke="#202124" stroke-width="1.8" />
        <text x="861" y="70" text-anchor="middle" font-size="11" font-weight="700" fill="#5f6368">MODEL HOSTING</text>
        <text x="861" y="96" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">1. Offline Clinic PC</text>
        <text x="861" y="114" text-anchor="middle" font-size="12" fill="#5f6368">64 GB Mac / workstation</text>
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

1. **Patient Chart Index (`openmrs-module-querystore`):** Keeps a fast, read-only summary of each patient's visits, lab observations, medication orders, allergies, and clinical notes ready to query without slowing down the live OpenMRS database.
2. **Clinical Context & Safety (`openmrs-ai-engine`):** Before calling a language model, this companion service places events on an explicit date timeline, separates active prescriptions from finished courses, translates OpenMRS and CIEL concept names, and adds drug-interaction checks (from the DDInter 2.0 database) and WHO clinical guidelines. *(OpenMRS also includes a built-in Java option for basic setups, though adding the AI Engine raised clinical quality scores by 4 to 8 points across local models.)*
3. **Direct Links Back to the Chart:** Every clinical statement carries numbered links back to the exact OpenMRS record so clinicians can double-check facts immediately.
4. **Fast Follow-Up Turns:** Reuses the patient's chart context across a conversation session so follow-up questions respond much faster than the initial turn.

## Deployment Options & Starter Models {#deployment-options}

Implementers can choose where the language model runs based on local privacy rules, internet reliability, and available hardware.

| Deployment Setup | Hardware Needed | Patient Data Privacy | Recommended Starter Models |
| :--- | :--- | :--- | :--- |
| **Offline Clinic Computer** | 64 GB unified-memory Mac or workstation (~16 GB memory for 12B setups) | Patient data stays 100% inside the clinic | **Qwen4 35B** or **Gemma 4 26B** with `openmrs-ai-engine` (**Gemma 4 12B** on smaller machines) |
| **Hospital or Regional Server** | On-premise or private-cloud server with 16–24 GB+ GPU memory | Patient data stays on your hospital network or private cloud | **Gemma 4 26B** (24 GB+ GPU) or **Gemma 4 12B** (16–24 GB GPU) with `openmrs-ai-engine` |
| **Cloud AI Service** | No local GPU hardware required | Requires cloud data agreement and policy approval | Open-weight **Gemma 4 31B** or **Qwen4 35B**, or commercial frontier models (**Gemini 4 Hydrogen**, **Claude Opus 5.5**) |

> [!WARNING] Important Default Configuration Note (`4B` vs. `12B+` Models)
> The standalone Java fallback in `openmrs-module-chartsearchai` currently lists `gemma-4-E4B` (a compact 4-billion-parameter model) as its default file path in `config.xml`. In our 34-scenario clinical tests, Gemma 4 E4B scored 59–76/100 depending on setup and often missed the patient's own prescriptions and dates. For multi-medication patient charts, configure **12B or larger open-weight models** with `openmrs-ai-engine`—see the [Model Selection & Ranked Benchmark Guide](models.md) for side-by-side examples and memory requirements.

## Try It Locally with Docker {#quickstart}

You can spin up a complete local OpenMRS 3 demo stack loaded with synthetic patient charts (zero real patient data) in three steps:

1. Start the `emr-3-ai-hub` Docker Compose stack from [openmrs-contrib-ansible-docker-compose PR #81](https://github.com/openmrs/openmrs-contrib-ansible-docker-compose/pull/81):

```bash
docker compose up -d
```

2. Point `openmrs-ai-engine` to a local model runner (`llama.cpp` or Ollama on your host machine or GPU server) or an OpenAI-compatible cloud API key, following the setup examples in the [openmrs-ai-engine README](https://github.com/pmanko/openmrs-ai-engine).
3. Open OpenMRS 3 at `http://localhost:8889/openmrs`, open any synthetic demo patient chart, and launch **ChartSearchAI** from the side rail or the `/ask` bar.

## Repositories {#repositories}

| Component | Repository | Role in OpenMRS |
| :--- | :--- | :--- |
| **OpenMRS 3 Frontend** | [openmrs/openmrs-esm-chartsearchai](https://github.com/openmrs/openmrs-esm-chartsearchai) · [PR #93](https://github.com/openmrs/openmrs-esm-chartsearchai/pull/93) | Patient-chart AI chat workspace, `/ask` bar, live streaming UI, and clickable chart and WHO citation cards |
| **OpenMRS Backend Module** | [openmrs/openmrs-module-chartsearchai](https://github.com/openmrs/openmrs-module-chartsearchai) · [PR #630](https://github.com/openmrs/openmrs-module-chartsearchai/pull/630) · [PR #631](https://github.com/openmrs/openmrs-module-chartsearchai/pull/631) | User permissions, audit logging, conversation streaming, 5,945-patient synthetic demo dataset, built-in Java fallback, and AI Engine connector |
| **Patient Chart Index** | [openmrs/openmrs-module-querystore](https://github.com/openmrs/openmrs-module-querystore) | Read-only per-patient clinical record summary and search index |
| **Docker Compose Stack** | [openmrs/openmrs-contrib-ansible-docker-compose (PR #81)](https://github.com/openmrs/openmrs-contrib-ansible-docker-compose/pull/81) | Ready-to-run OpenMRS 3 + ChartSearchAI + QueryStore + AI Engine environment |
| **Clinical AI Engine** | [pmanko/openmrs-ai-engine](https://github.com/pmanko/openmrs-ai-engine) *(extracted from [med-agent-hub](https://github.com/pmanko/med-agent-hub))* | Companion Python service for active medication timelines, OpenMRS/CIEL terminology, WHO guidelines, and DDInter 2.0 drug-interaction checks |
| **Clinical Benchmark Suite** | [pmanko/openmrs-chartsearchai-evals](https://github.com/pmanko/openmrs-chartsearchai-evals) · [34 Test Questions](questions.md) | 34 synthetic clinical scenarios across 8 synthetic OpenMRS demo patients (no real patient data) and reproducible model evaluation configs |
