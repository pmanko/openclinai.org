---
title: Plain-language clinical chart answers inside OpenMRS 3, backed by open benchmarks.
meta_title: OpenMRS ChartSearchAI · OpenMRS AI (ai.openmrs.org Preview)
description: OpenMRS ChartSearchAI lets clinicians ask plain-language questions inside a patient's chart and verify every answer against linked OpenMRS records, running on local clinic hardware or cloud services.
canonical: https://openclinai.org/chartsearchai/
nav_key: overview
kicker: OpenMRS AI · Point-of-Care EHR Assistant & Evaluation Hub
lead: ChartSearchAI lets clinicians ask direct questions inside an OpenMRS 3 patient chart and open the exact visit, lab result, prescription, or note behind every claim—while giving implementers transparent, model-by-model benchmarks across offline clinic hardware, hospital GPU servers, and cloud services.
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

ChartSearchAI runs directly inside the OpenMRS 3 patient chart panel and from the `/ask` bar. Instead of clicking through years of encounters and free-text notes during a brief visit, clinicians ask plain-language questions and verify each cited record in one click.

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
      <p>Separates finished short courses from ongoing prescriptions, translates OpenMRS and CIEL terms, and adds drug-interaction checks (DDInter 2.0) and WHO guidelines.</p>
    </article>
    <article class="cs-card">
      <span class="cs-badge amber">Missing Data Honesty</span>
      <h3>Says &ldquo;Not Recorded&rdquo; Instead of Guessing</h3>
      <p><em>&ldquo;What is this patient&rsquo;s blood type, and are potassium labs documented?&rdquo;</em></p>
      <p>When tests, allergies, or history are absent from OpenMRS, ChartSearchAI states clearly what is not recorded rather than inventing values.</p>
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
        <p class="video-meta">OpenMRS 3 Patient Chart <span>Gemma 4 12B · Follow-Up Q&amp;A</span></p>
        <h3>Chart conversation with linked source records</h3>
        <p>Shows a clinician asking follow-up questions inside an OpenMRS patient chart, streaming answers live, and inspecting the cited chart entries behind each statement.</p>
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
        alt="OpenMRS patient chart showing the ChartSearchAI side panel with verified source record tiles for a weight history question"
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

## What Our Community Benchmarks Show at a Glance {#benchmark-highlights}

Because new AI models arrive every month, this hub tests free downloadable ("open-weight") models and commercial cloud models against the same [34 clinical scenarios](questions.md) on eight computer-generated OpenMRS demo patients (no real patient data).

<!-- html:start -->
  <div class="cs-grid-3">
    <article class="cs-card featured">
      <span class="cs-badge">100% On-Site Privacy</span>
      <h3>Offline Clinic Hardware Works</h3>
      <p>Running free open-weight <strong>Qwen4 35B</strong> (88.1/100) or <strong>Gemma 4 26B</strong> (84.6/100) on a single 64 GB clinic Mac produced <strong>0 safety flags</strong> across all 34 scenarios in 7–8 seconds per answer—keeping patient records completely on site.</p>
      <p><a href="/chartsearchai/models/index.html#local-models">Compare local &amp; hospital GPU models →</a></p>
    </article>
    <article class="cs-card featured">
      <span class="cs-badge teal">Open-Weight vs. Commercial</span>
      <h3>Open Models Rival Cloud Leaders</h3>
      <p>On a 12-question cloud comparison, open-weight <strong>Gemma 4 31B</strong> (88.0/100) scored within a point of commercial <strong>Claude Opus 5.5</strong> (88.1/100) at roughly one-twentieth of the token cost (~USD 4 vs. ~USD 80 per 1,000 chart questions).</p>
      <p><a href="/chartsearchai/models/index.html#cloud-models">See cloud &amp; frontier scores →</a></p>
    </article>
    <article class="cs-card">
      <span class="cs-badge amber">Clinical Preparation Matters</span>
      <h3>Context Beats Narrow Specialization</h3>
      <p>Preparing the chart with active-prescription timelines and drug-interaction rules lifted local model scores by 4 to 8 points—and helped general models (<strong>Gemma 4 26B</strong>, 84.6) outperform medical-specialty <strong>MedGemma 2 26B</strong> (78.2).</p>
      <p><a href="/chartsearchai/models/index.html#real-examples">Read 3 side-by-side answer examples →</a></p>
    </article>
  </div>
<!-- html:end -->

## How ChartSearchAI Fits Into OpenMRS 3 {#how-it-works}

OpenMRS keeps control of user permissions, audit logs, and patient record indexing, while letting each site choose where the language model runs.

<!-- html:start -->
  <figure class="cs-diagram-figure">
    <div class="cs-diagram-scroll" tabindex="0">
      <svg class="cs-diagram-svg" viewBox="0 0 960 300" role="img" aria-labelledby="cs-arch-title cs-arch-desc" xmlns="http://www.w3.org/2000/svg">
        <title id="cs-arch-title">OpenMRS ChartSearchAI modular architecture</title>
        <desc id="cs-arch-desc">A clinician asks a question in the OpenMRS 3 frontend, which passes through the ChartSearchAI backend module for permissions and audit logging. Patient records come from the QueryStore index. Questions are answered either through the recommended OpenMRS AI Engine (adding timeline, terminology, WHO guideline, and drug-interaction checks) or the simpler built-in option, calling a language model on an offline clinic computer, hospital GPU server, or cloud API.</desc>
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
        <text x="624" y="79" text-anchor="middle" font-size="14.5" font-weight="700" fill="#202124">OpenMRS AI Engine</text>
        <text x="624" y="100" text-anchor="middle" font-size="12.5" fill="#202124">Active vs. finished prescriptions,</text>
        <text x="624" y="118" text-anchor="middle" font-size="12.5" fill="#202124">OpenMRS/CIEL terms, WHO</text>
        <text x="624" y="136" text-anchor="middle" font-size="12.5" fill="#202124">guidance &amp; drug-interaction checks</text>

        <rect x="512" y="172" width="224" height="78" rx="10" fill="#ffffff" stroke="#9ca3af" stroke-width="1.5" />
        <text x="624" y="195" text-anchor="middle" font-size="11" font-weight="700" fill="#5f6368">SIMPLER FALLBACK</text>
        <text x="624" y="216" text-anchor="middle" font-size="14" font-weight="700" fill="#202124">Built-In Option</text>
        <text x="624" y="235" text-anchor="middle" font-size="12.5" fill="#5f6368">Single-prompt call inside OpenMRS</text>

        <line x1="736" y1="94" x2="774" y2="112" stroke="#4b2e83" stroke-width="2" marker-end="url(#cs-arrow)" />
        <line x1="736" y1="210" x2="774" y2="174" stroke="#6b7280" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#cs-arrow-muted)" />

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

## Deploy ChartSearchAI or Explore the Data {#deploy-and-explore}

Step-by-step installation, Docker quickstart instructions, and OpenMRS repository links live on the **OpenMRS Wiki**, while this hub maintains the living model benchmarks, clinical test scenarios, and scoring methodology:

<!-- html:start -->
  <div class="cs-grid-2">
    <article class="cs-card featured">
      <span class="cs-badge">Implementation &amp; Setup</span>
      <h3>OpenMRS Wiki Guide</h3>
      <p>Deployment options, three-step Docker Compose quickstart (<code>emr-3-ai-hub</code>), configuration settings, and links to all OpenMRS frontend, backend, and index repositories.</p>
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
