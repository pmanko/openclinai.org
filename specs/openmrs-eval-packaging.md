# OpenMRS ChartSearchAI Evaluation Packaging Specification

**Stream:** Track A (OpenMRS Packaging & Google AI Closeout) · **Status:** Specification & Initial Scaffold · **Owner:** OpenClinAI umbrella for methodology; `clinical-ai-validation-harness` owns the generic runner; `openmrs-chartsearchai-evals` owns OpenMRS evaluation configs

## 1. Architectural Goal: Generic Runner vs. OpenMRS Config Pack

`clinical-ai-validation-harness` powers evaluations across multiple clinical AI streams
(ChartSearchAI, WAHS, Catalyst SQL notebooks, and legacy OpenMRS 2.7→2.8 SQLMesh data
migrations). Historically, its core `[project.dependencies]` installed heavy database
and ETL packages (`sqlmesh`, `PyMySQL`, `psycopg[binary]`, `fhir.resources`, `rfc8785`,
`jsonschema`) even when a caller only needed the HTTP/SSE `validate` benchmark runner,
LLM judge orchestrator, and v2 JSON report compiler.

To give the OpenMRS community and Google AI closeout reviewers a lightweight,
reproducible evaluation workflow under the OpenMRS umbrella without forking the
validation engine:

1. **Slim `clinical-ai-validation-harness` Core:** Restrict `[project.dependencies]` to
   the two lightweight packages actually imported by `harness.validate` (`PyYAML` and
   `requests`), moving Catalyst, WAHS, and SQLMesh/ETL dependencies into explicit
   `[project.optional-dependencies]` extras (`catalyst`, `etl`, `wahs`, `all`, `dev`).
2. **Publish `openmrs-chartsearchai-evals`:** Provide a standalone, OpenMRS-focused
   evaluation configuration repository containing 100% synthetic OpenMRS demo patient
   slices, scenario definitions, hardware/model arm manifests, and reproducible
   `harness-cli validate` commands—with **zero** OpenClinAI, WAHS, Catalyst, or PhD
   coupling.

---

## 2. `clinical-ai-validation-harness` Dependency Split

### Core vs. Optional Extras (`pyproject.toml`)

| Dependency group | Packages | Modules served |
| --- | --- | --- |
| `[project.dependencies]` *(default slim install)* | `PyYAML>=6.0`, `requests>=2.32` | `harness.cli` (`validate` subcommands: `check`, `run`, `judge`, `report`, `expect`, `score-citations`, `adjudicate`, `concurrency`), `harness.validate.*`, `harness.metadata`, `harness.schema_diff` |
| `[project.optional-dependencies].catalyst` | `psycopg[binary]>=3.2,<4`, `rfc8785>=0.1.4,<0.2`, `jsonschema>=4.20` | `harness.catalyst.*` (`notebook_validation`, Postgres execution checks, canonical JSON hashing, judge schema checks) |
| `[project.optional-dependencies].etl` | `sqlmesh>=0.234.1,<0.235`, `duckdb>=1.0`, `PyMySQL>=1.1`, `fhir.resources>=7.0` | `harness.transform.*`, `harness.load.*`, `harness.conceptmap.*` (OpenMRS 2.7→2.8 SQLMesh migration & FHIR ConceptMap pipeline) |
| `[project.optional-dependencies].wahs` | `PyYAML>=6.0`, `requests>=2.32` | `harness.wahs.*` (explicit extra target for WAHS workflows) |
| `[project.optional-dependencies].all` | Union of `catalyst`, `etl`, and `wahs` | Complete cross-project research environment |
| `[project.optional-dependencies].dev` | `pytest>=8.0`, `tdd-guard`, `pytest-cov>=7`, `diff-cover`, plus `all` | Full test suite backward compatibility (`uv run --extra dev pytest` installs every adapter and passes unchanged) |

### Lazy CLI Import Invariant

`harness/cli.py` must not eagerly import optional database, FHIR, or sibling-stream
modules when constructing its `argparse` parser or dispatching `validate` commands:

- `run_import_smoke_stub` and `write_schema_diff` are imported lazily inside their
  respective `if args.command == ...:` branches rather than at module top level.
- `catalyst` and `wahs` subparser registrations guard against `ImportError` if optional
  packages are absent (their `cli.py` modules themselves remain stdlib-only and defer
  runtime imports until `dispatch()`).
- A dedicated unit test (`tests/test_slim_core_imports.py`) blocks `sqlmesh`, `duckdb`,
  `pymysql`, `psycopg`, `fhir`, `rfc8785`, and `jsonschema` in `sys.modules` via a
  `sys.meta_path` finder inside a clean subprocess and verifies that `harness-cli
  validate --help` and `harness.validate` core modules import and execute cleanly.

---

## 3. `openmrs-chartsearchai-evals` Repository Architecture

`openmrs-chartsearchai-evals` is a pure declarative configuration and synthetic-fixture
pack consumed by `harness-cli validate --data-root datasets/chartsearchai`:

```text
openmrs-chartsearchai-evals/
  pyproject.toml                     # Lightweight wrapper pinning clinical-ai-validation-harness
  README.md                          # Quickstart, 3-tier benchmark guide & CLI reference
  ARCHITECTURE.md                    # Data-root contract, metrics & provenance design
  MIGRATION_CHECKLIST.md             # Phase 2 fixture & scenario sync steps
  .gitignore
  .github/workflows/ci.yml           # JSON schema, hygiene scan & `harness-cli validate check`
  datasets/
    chartsearchai/
      backends.json                  # Bundled & OpenMRS AI Engine arm definitions
      model_registry.json            # Open-weight model family & parameter metadata
      demo_631_slice.json.gz         # Synthetic PR #631 5-patient + 1-infant MariaDB slice
      charts/                        # Exported synthetic QueryStore chart snapshots (JSON)
      scenarios/                     # Single-turn & multi-turn clinical scenarios (JSON)
      comparison_sets/
        smoke-6.json                 # 6-scenario pre-flight check (1 HIV + 5 PR #631 patients)
        three-tier-closeout-200.json # 34 scenarios × 6 hardware/model arms = 204 cells
  arm_metadata/
    three-tier-closeout-200.json     # Hardware tier, quantization, context budget & engine cards
  scripts/
    seed_demo_slice.py               # Loads synthetic slice into OpenMRS MariaDB & reindexes QueryStore
    run_evaluation.sh                # Reproducible check -> run -> expect -> judge -> report pipeline
```

### Comparison Set Matrix

1. **`smoke-6` (`comparison_sets/smoke-6.json`):** Fast pre-flight verification across
   1 canonical synthetic HIV chart (`date-aloice-last-visit-exact`) and 5 clinical-breadth
   scenarios from PR `#631` (`d631-anc-progression-delivery`, `d631-ckd-art-switch`,
   `d631-tb-hiv-ddi-dtg`, `d631-allergy-sulfa-contraindication`,
   `d631-asthma-active-meds-only`).
2. **`three-tier-closeout-200` (`comparison_sets/three-tier-closeout-200.json`):**
   Full 34-scenario × 6-arm benchmark (204 judged cells, 390 turns at fixed
   `--reference-date 2026-11-26`) spanning:
   - **Tier 1 — Dedicated GPU Server:** `gpu-engine-gemma4-12b`, `gpu-bundled-gemma4-12b`
     (controlled engine parity pair), `gpu-engine-gemma4-26b`.
   - **Tier 2 — Local Clinic Apple Silicon (64 GB Unified Memory):**
     `mac-engine-gemma4-12b`, `mac-engine-gemma4-e4b`.
   - **Tier 3 — Hosted OpenAI-Compatible Cloud API:** `api-engine-gemma4-26b`.

*(Note: Comparison set manifests in `openmrs-chartsearchai-evals` omit umbrella-specific
`openclinai.org` `context.url` links; public report editorial framing remains owned by
`openclinai.org` when publishing to the research catalog, or by the OpenMRS Wiki for
community summaries.)*

---

## 4. Synthetic Dataset Licensing and Provenance

Every patient record referenced by `openmrs-chartsearchai-evals` is **100% synthetic**
OpenMRS demonstration data containing zero real patient health information (PHI/PII):

1. **Canonical Synthetic HIV Cohort (3 patients):** `Aloice Mukangu`
   (`dd5558ed-1691-11df-97a5-7038c432aabf`), `Zabella Halambe`
   (`dd75c020-1691-11df-97a5-7038c432aabf`), and `Ellcky Minayo`
   (`dd8b9076-1691-11df-97a5-7038c432aabf`) from the public OpenMRS Reference
   Application synthetic large demo dataset (`large-demo-data-2-7-0`).
2. **PR `#631` Clinical-Breadth Synthetic Cohort (5 patients + 1 linked newborn):**
   Extracted deterministically from the upstream OpenMRS release
   [`demo-data-5945-2026-11-26`](https://github.com/openmrs/openmrs-module-chartsearchai/releases/tag/demo-data-5945-2026-11-26)
   (`sha256:3d4e1e5b2b01c110251d93ccaef285aa5555de4fb216769cc34b192f7c7cb42d`):
   - `Adhiambo Simiyu` (`ae9ad92d-2df1-566b-83c3-4ef4219fe347`) + newborn `Hassan Simiyu`
     (`8ee8e008-430d-568d-a4e1-3f44b53a633e`) — antenatal care through delivery, anaemia,
     IPTp-SP, postnatal follow-up.
   - `Edda Kesho` (`dd8c2a6e-1691-11df-97a5-7038c432aabf`) — HTN, T2DM, CKD, HIV
     renal TDF-to-TAF switch, longitudinal HbA1c and creatinine.
   - `Nevele Ngososei` (`dd74bff5-1691-11df-97a5-7038c432aabf`) — HIV + pulmonary TB
     co-infection, RHZE-to-RH transition, rifampicin–dolutegravir DDI dose adjustment.
   - `Jecynter Otwane` (`dd808ed9-1691-11df-97a5-7038c432aabf`) — sulfonamide allergy,
     stopped co-trimoxazole & TPT, depression on fluoxetine with PHQ-9 trajectory.
   - `Godwil Kogo` (`dd661f3d-1691-11df-97a5-7038c432aabf`) — chronic asthma + HIV on
     TLD, 5 resolved acute conditions (`INACTIVE`), 35 stopped historical orders, viral
     load blip.

Repository configuration, scenarios, and helper scripts are licensed under **MPL-2.0
with Healthcare Disclaimer** (Apache-2.0 compatible).

---

## 5. Reproducible Workflow and Cutover Checklist

### End-to-End CLI Execution

```bash
# 1. Install slim validation runner (lightweight PyYAML + requests only)
pip install clinical-ai-validation-harness

# 2. Validate comparison set transport & backend arm contracts offline
harness-cli validate check smoke-6 --data-root datasets/chartsearchai

# 3. Seed synthetic PR #631 slice into local OpenMRS stack & reindex QueryStore
python3 scripts/seed_demo_slice.py --apply

# 4. Run evaluation at fixed reference date
harness-cli validate run smoke-6 \
  --data-root datasets/chartsearchai \
  --arm-metadata arm_metadata/three-tier-closeout-200.json \
  --reference-date 2026-11-26 \
  --output-dir artifacts/validate

# 5. Deterministic turn assertions, blind LLM judging, and v2 JSON report emission
harness-cli validate expect <run_id> --output-dir artifacts/validate
harness-cli validate judge <run_id> --output-dir artifacts/validate --blind
harness-cli validate report <run_id> --output-dir artifacts/validate

# 6. Multi-user SSE concurrency & TTFT/TPOT goodput benchmark
harness-cli validate concurrency smoke-6 \
  --data-root datasets/chartsearchai \
  --backend-id mac-engine-gemma4-12b \
  --users 4 --turns-per-user 2 \
  --output-dir artifacts/concurrency
```

### Step-by-Step Cutover Checklist

- [x] **Step 1 (Umbrella Specs):** Publish [engine extraction](openmrs-engine-extraction.md)
      and evaluation packaging specifications in `openclinai.org/specs/`.
- [x] **Step 2 (Harness Slimming):** Split optional extras (`catalyst`, `etl`, `wahs`,
      `all`, `dev`) in `clinical-ai-validation-harness/pyproject.toml`, make `harness/cli.py`
      imports lazy, and gate slim-core imports in CI.
- [x] **Step 3 (Clean Repo Scaffolds):** Initialize standalone `openmrs-ai-engine` and
      `openmrs-chartsearchai-evals` scaffolds with CI hygiene gates and zero OpenClinAI/PhD
      strings.
- [ ] **Step 4 (Fixture & Module Population):** Copy the 34 verified scenario JSONs,
      8 synthetic chart snapshots, `demo_631_slice.json.gz`, and core/engine/extension
      modules into the standalone repositories following each repo's `MIGRATION_CHECKLIST.md`.
- [ ] **Step 5 (Compose & Wiki Publication):** Point `openmrs-contrib-ansible-docker-compose#81`
      `CHARTSEARCH_HUB_ENDPOINT_URL` at `openmrs-ai-engine` and link `openmrs-ai-engine` +
      `openmrs-chartsearchai-evals` from the OpenMRS ChartSearchAI Wiki summary.
