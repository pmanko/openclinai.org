# ChartSearchAI Audience-Layered Documentation Sources

This folder holds the canonical Markdown sources for the four `/chartsearchai/*` pages on `openclinai.org`:

| Source File | Compiled Target | Audience & Role |
| :--- | :--- | :--- |
| [overview.md](overview.md) | `landing/chartsearchai/index.html` | **Layer 1 (Clinicians, Program Leads & Implementers):** Product overview, architecture diagram, deployment options, Docker quickstart, and repositories. |
| [models.md](models.md) | `landing/chartsearchai/models/index.html` | **Layer 2 (Implementers & Decision-Makers):** Hardware/privacy TL;DR, ranked `/100` model table with three-band clinical score key, Unsloth memory sizing links, MedGemma vs. generalist data, and three verbatim side-by-side Q&A examples. |
| [questions.md](questions.md) | `landing/chartsearchai/questions/index.html` | **Layer 3a (Clinicians & Domain Reviewers):** Complete 34-scenario clinical catalog across 8 zero-PHI synthetic OpenMRS patients, grouped by clinical task. |
| [comparing-answer-paths.md](comparing-answer-paths.md) | `landing/chartsearchai/comparing-answer-paths/index.html` | **Layer 3b (Engineers & Benchmark Contributors):** Technical comparison of built-in ChartSearchAI vs. `openmrs-ai-engine` / `Med Agent Hub`, `/100` scoring rubric, blind dual-judge methodology, and CLI instructions. |

## Rebuilding the Static HTML Pages

From the repository root:

```bash
python3 scripts/build-chartsearchai-pages.py
python3 scripts/build-landing-sitemap.py
```

Keeping prose, rankings, and scenario catalogs in these Markdown files lets the same content move directly to the OpenMRS Wiki and `ai.openmrs.org` without rewriting HTML.
