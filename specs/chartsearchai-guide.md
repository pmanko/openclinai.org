# ChartSearchAI Audience-Layered Guide & Evaluation Hub

**Thread:** `openclinai.org/chartsearchai/*` audience-separated documentation, model-selection guide, and 34-question clinical scenario catalog (portable to the OpenMRS Wiki and `ai.openmrs.org`) · **Status:** Implementation on `s4/chartsearchai-audience-pages` · **Owner:** umbrella

## Target Path

- [ ] **Markdown-first portable page source & deterministic builder:** Canonical Markdown content and data-driven table builders under `docs/chartsearchai/` compile deterministically into static HTML under `landing/chartsearchai/` via `scripts/build-chartsearchai-pages.py`, keeping prose and tables ready for direct reuse on the OpenMRS Wiki and `ai.openmrs.org`.
- [ ] **Layer 1 (`/chartsearchai/` — Overview & Implementation Quickstart):** Plain-English introduction to ChartSearchAI in OpenMRS 3, inline SVG modular architecture diagram, three deployment options, three-step `emr-3-ai-hub` Docker quickstart, repository map, and a concise model-selection summary linking to `/chartsearchai/models/`.
- [ ] **Layer 2 (`/chartsearchai/models/` — Model Selection & Ranked Benchmark Guide):** Hardware/privacy TL;DR recommendations with living-ecosystem framing, overall `/100` ranked model table paired with a three-band clinical score key, Unsloth memory-sizing links, response-speed and unsafe-answer columns, MedGemma 2 vs. generalist Gemma 4 / Qwen4 comparison, commercial frontier reference (`Gemini 4 Hydrogen`, `Claude Opus 5.5`), default `gemma-4-E4B` configuration warning, and three verbatim side-by-side Q&A comparisons (`~88`, `~78`, `~60`).
- [ ] **Layer 3a (`/chartsearchai/questions/` — 34 Synthetic Clinical Test Questions):** Human-readable catalog of all 34 synthetic clinical scenarios across the 8 zero-PHI OpenMRS demo patients (`large-demo-data-2-7-0` and `demo-data-5945-2026-11-26`), grouped by clinical task with verbatim clinician prompts and expected clinical facts.
- [ ] **Layer 3b (`/chartsearchai/comparing-answer-paths/` — Architecture & Evaluation Methodology):** Updated technical reference comparing built-in ChartSearchAI with `openmrs-ai-engine` / `Med Agent Hub`, documenting the `/100` composite rubric, blind dual-judge protocol (`Claude Opus 5.5` + `GPT-6 Astra`), deterministic temporal/citation checks, active-order-gated DDI design, and instructions for running `openmrs-chartsearchai-evals`.
- [ ] **Audience vocabulary, link, and preview verification:** Automated check confirms zero quantization/MoE/harness shorthand leaks onto Layers 1–3a; `tests/website`, `scripts/check-website-links.py`, and `scripts/check_workspace.py` pass; isolated live preview deployed via `scripts/publish-landing.sh --preview chartsearchai-guide`.

## Guardrails

1. **Vocabulary boundary:** Layers 1, 2, and 3a (`/chartsearchai/`, `/chartsearchai/models/`, `/chartsearchai/questions/`) omit quantization tags (`Q4_K_M`, `Q8_0`, `BF16`, `FP8`), MoE active-parameter codes (`A3B`, `A4B`), and harness internals (`cells`, `arms`, `TTFT`, `TPOT`, `n_ctx`, `KV-cache`, `Krippendorff`). Technical parameters live in Layer 3b and the linked evaluation reports.
2. **Anchored `/100` rankings:** Every `/100` ranking table sits alongside the three-band clinical score key (`85–100`, `75–84`, `<70`), unsafe-answer counts, response times in seconds, memory sizing links, and verbatim Q&A examples.
3. **Epistemic clarity:** All tested charts are explicitly identified as 100% synthetic OpenMRS records (zero PHI). Automated blind dual-LLM scores are distinguished from human clinician bedside validation.
