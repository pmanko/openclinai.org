# OpenClinAI roadmap

One row per active delivery thread, and the current priorities across them. Each active thread has a single spec under `specs/` written as a target path with checkboxes; completed plans close into dated evidence records under [`reviews/`](reviews/). [Architecture](architecture.md) owns component boundaries, [`environments/README.md`](../environments/README.md) owns local stacks, product repositories own application behavior, and the harness owns experiments.

## Threads

| Thread | Spec | State | Next |
| --- | --- | --- | --- |
| Local environments & clinical sandbox | [environments/README.md](../environments/README.md) | Integrated 3-system clinical sandbox (`make sandbox-up`, public `ghcr.io/pmanko/sandbox-baseline:v0.2.0` across OpenMRS 3, OpenELIS 2, Central HAPI v8 SHR, optional `ips` & `analytics` profiles) complete and live at `/architecture/sandbox/` ([M5 acceptance](reviews/2026-12-21-clinical-sandbox-m5-acceptance.md)); legacy standalone stacks kept for component pin work | Keep baseline aligned with future dataset releases |
| Runtime auditability & standards (`MedLog v0.1`) | [architecture.md](architecture.md) | Pinned `MedLog-system` stack (`make medlog-up`), Hub `TurnTrace`, `MEDLOG_CONTENT_MODE=redacted\|full`, SSE `x_medlog`, `POST /v1/medlog/feedback`, `wahs-engine` `AI-Provenance` binding, and `/architecture/standards/` live ([record](reviews/2026-12-14-medlog-hub-eval-integration.md)) | Consume traces in Aim 1–3 benchmarks and clinician review |
| Provider parity and local inference efficiency | [provider-parity.md](provider-parity.md) | Hub reads its context once per answer: checked answers take 16–56 s when the router reuses temporal facts, 83–204 s when it does not, against 7–51 s built-in | Cross-question temporal reuse; OpenRouter comparison |
| OpenMRS contribution (Track A) | [openmrs-contribution.md](openmrs-contribution.md) | Core stacks merged upstream (`QueryStore #92–#98`, backend `#615–#623`, `#628`, frontend `#84–#85`); fork mains mirror upstream ([record](reviews/2026-11-02-upstream-sync.md)) | Frontend `provider_not_permitted` PR and release acceptance |
| Review process and gates | [review-process.md](review-process.md) | Hooks, probes, and source review implemented; evidence safeguards active | Maintain stack-order review discipline |
| Judging | [judging.md](judging.md) | Judge cards, repeated passes, cross-family panel, blinded per-scenario sessions, and per-pass drill-down active across evaluation runs | Add per-case `+/-` criterion scoring and HealthBench/NOHARM AC1 calibration (Aim 1) |
| Checked answers | [checked-answers.md](checked-answers.md) | Model-decoupled `quick` and `verified` modes live in `med-agent-hub` v2; findings-not-rewrites policy active ([D4 record](reviews/2026-10-28-confidence-labels-run-d4.md), [MedLog validation](reviews/2026-12-14-medlog-hub-eval-integration.md)) | Run B with 31B writer and L9 frontend findings view |
| Confidence labels | [confidence-labels.md](confidence-labels.md) | Findings-not-grades policy decided; LG1 active; local entailment scorer closed (L6) ([D4 record](reviews/2026-10-28-confidence-labels-run-d4.md)) | L9 frontend findings view and deterministic answer rules |
| Answer rules | [answer-rules.md](answer-rules.md) | Deterministic rules verified on 15 held-out patients ([R10](reviews/2026-10-29-answer-rules-r10.md)) | Missed-return-visit rule; merge remaining Hub rules |
| Catalyst delivery | [catalyst-delivery.md](catalyst-delivery.md) | Four journeys demonstrated; acceptance open | FP-009 and FP-010 |
| Website and publication | [website-publication.md](website-publication.md) | Landing site (`/`, `/architecture/`, `/architecture/standards/`, `/architecture/sandbox/`, `/experiments/`, `/wahs/`) and `reports.openclinai.org` live | Audit item W04 |
| WA Health Summary (WAHS) | [wahs.md](wahs.md) | Standalone `wahs-engine`, unified `/api/health-chat`, 5-page `/wahs/` site, and H200 ablation studies live | Shared CIRG compose integration, `/share` skills, EHIgnite Phase 2 readiness |
| Compact classifiers & post-training lab | [openclinai.org/experiments/](https://openclinai.org/experiments/) | 8-module training and `85:1` calibration pipeline built in `the-laboratory` ([tutorial](https://tutorials.pmanko.dev/laya-decision-layer/)); execution consolidated into PhD Aim 3 (`hq/streams/03b`) | Four-role dataset expansion, teacher distillation, and trace-replay gates |
| Clinical knowledge bases | Harness [research notes](https://github.com/pmanko/clinical-ai-validation-harness/blob/main/specs/artifacts/planning/clinical-kb-research.md) | Static KB source + offline CIEL glossary live in Hub | Expand modular WHO SMART HIV L1–L3 pack (Aim 2) |
| Validation methodology and ChartSearchAI audit | [chartsearch-validation.md](chartsearch-validation.md) | V1–V10 complete ([audit record](reviews/2026-11-03-chartsearch-validation-audit.md)) | Multi-tier benchmark sweeps (Aim 2) |

## Current priorities

1. **Aim 1 evaluation & judging** ([judging.md](judging.md)): per-case `+/-` criterion scoring, direct API judge runner, HealthBench/NOHARM AC1 calibration, and stratified HIV benchmark scenarios over `make sandbox-up`.
2. **Aim 2 cross-tier engineering** ([checked-answers.md](checked-answers.md), [answer-rules.md](answer-rules.md), [provider-parity.md](provider-parity.md)): visit-wide cached vs. question-specific chart preparation, modular WHO SMART HIV L1–L3 pack, and deterministic pre-display guardrails.
3. **Aim 3 compact classifiers** ([openclinai.org/experiments/](https://openclinai.org/experiments/)): four-role dataset expansion, `85:1` prior-shift calibration, and offline trace-replay gates before live cascade integration.
4. **Applied endpoints** ([openmrs-contribution.md](openmrs-contribution.md), [wahs.md](wahs.md), [catalyst-delivery.md](catalyst-delivery.md)): upstream OpenMRS PRs, WAHS EHIgnite Phase 2 handoff, and Catalyst acceptance.

Upstream merging, deployment changes, and clinical signoffs are not authorized by any item here; each thread spec names its signoffs.

## Standing checks

- `Workspace` workflow: `python3 -m unittest discover -s tests -v` and `python3 scripts/check_workspace.py` on a recursive checkout.
- `operations` workflow: workspace operation tests, assembled QueryStore and ChartSearchAI source build, and ESM verification.
- Pages workflow: website tests, build, rendered link and asset checks, deploy.
- Harness independence is asserted by `tests/test_operation_ownership.py`. Product, deployed-runtime, and clinical acceptance need real-interface evidence recorded in dated reviews under `specs/reviews/`.

## Outstanding decisions

- **Fork-main pushes:** fork mains mirror upstream mains ([AGENTS.md](../AGENTS.md)). Since 2 November each fork's `main` is guarded by a ruleset (required checks, no force pushes) with admin bypass for `gh repo sync --force` ([record](reviews/2026-11-02-upstream-sync.md#fork-mains)).
- **Data tooling:** assign a maintained owner for reusable migration and terminology utilities outside the validation runner.
- **Public hosting:** decide repository organization, visibility, or hosting changes separately from documentation cleanup.
