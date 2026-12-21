# OpenClinAI

OpenClinAI brings together tools for clinical AI, patient-chart search, health-data
analysis, and reproducible evaluation. This repository connects the projects and
provides a shared development workspace.

**[Project website](https://openclinai.org)** ·
**[Explore the projects](#explore-the-projects)** ·
**[Contribute](#contribute)**

## Projects

| Project | What it does | Setup and source |
| --- | --- | --- |
| **ChartSearchAI** | Lets clinicians ask questions about an OpenMRS patient chart and inspect answers with source citations. | [Backend](https://github.com/pmanko/openmrs-module-chartsearchai) · [OpenMRS frontend](https://github.com/pmanko/openmrs-esm-chartsearchai) |
| **Med Agent Hub** | A shared service for applications to configure and call language models, including clinical-answer workflows. | [Repository](https://github.com/pmanko/med-agent-hub) |
| **Catalyst** | A supervised SQL workbench and dashboard builder for exploring health data, reviewing queries and publishing results to Apache Superset. | [Repository](https://github.com/DIGI-UW/catalyst-ai) |
| **QueryStore** | Retrieves and organizes OpenMRS clinical records for chart search and AI applications. | [Repository](https://github.com/pmanko/openmrs-module-querystore) |
| **Clinical AI Validation Harness** | Runs clinical-AI experiments, collects outputs and evidence, and produces evaluation and review reports. | [Repository](https://github.com/pmanko/clinical-ai-validation-harness) |

ChartSearchAI integrates with [OpenMRS](https://openmrs.org/). Catalyst supports
SQL-connected data sources, including reporting workflows for
[OpenELIS Global](https://openelis-global.org/). Each project provides installation
and usage documentation in its repository.

For ChartSearchAI background and community discussion, see the
[OpenMRS project page](https://openmrs.atlassian.net/wiki/spaces/projects/pages/373325839/Chart+Search+aka+ChartSearchAI).
The OpenMRS repository links above point to the development forks used by this workspace.

## Explore the projects

- [ChartSearchAI overview](https://openclinai.org/chartsearchai/): patient-chart
  search and clinical-answer workflows.
- [Catalyst overview](https://openclinai.org/catalyst/) and
  [screenshot walkthrough](https://openclinai.org/catalyst/hiv-gallery/): query
  workbench and reporting workflows.
- [Evaluation reports](https://reports.openclinai.org/): published experiments
  and supporting evidence.

To install a project, follow its setup guide in the repositories listed above.

## Contribute

For product development, use that project's repository and contributor instructions.
For component integration and shared development tooling, use this workspace.
The [architecture](specs/architecture.md) explains how the projects fit together;
the [roadmap index](specs/roadmap.md) lists current priorities and links each
delivery stream's focused spec. Read the [repository instructions](AGENTS.md) before editing.

### Workspace checkout

Cloning requires Git and authenticated GitHub access to this private repository.
The checkout uses the component revisions recorded by the workspace.

```sh
git clone --recurse-submodules https://github.com/pmanko/openclinai.org.git
cd openclinai.org
```

For an existing clone, check for local changes before updating its submodules:

```sh
git submodule update --init --recursive
```

### Workspace checks

Requires Python 3.10+:

```sh
python3 -m unittest discover -s tests -v
python3 scripts/check_workspace.py
```

These commands check documentation links and component checkout consistency.
Each product supplies its own build and test instructions.

### Shared development

For the default local clinical environment—all 5,404 `datasets-v0.2.0` HIV charts across OpenMRS 3, OpenELIS Global 2, and a Central HAPI FHIR v8 Shared Health Record with one shared Med Agent Hub—follow the [local environments guide](environments/README.md) and run `make sandbox-up`.

The root `Makefile` provides the shared environment and product build commands:

| Command | Purpose |
| --- | --- |
| `make sandbox-up` | Start the default 3-system Clinical Sandbox (first boot restores pre-baked `sandbox-baseline:v0.2.0`). |
| `make sandbox-down` | Stop the Clinical Sandbox (including optional `ips` / `analytics` profiles). |
| `make sandbox-reset` | Reset the Clinical Sandbox back to the clean pre-baked baseline. |
| `make medlog-up` | Start the optional local MedLog v0.1 telemetry stack (ClickHouse + HyperDX). |
| `make openmrs-source-pair-build` | Build QueryStore, then ChartSearchAI, and stage their modules. |
| `make chartsearch-esm-build` | Build and stage the OpenMRS frontend. |
| `make local-stack-up` | Start the legacy standalone OpenMRS + Hub stack for isolated module work. |
| `make catalyst-mvp-up` | Start the legacy standalone Catalyst environment, retaining existing data. |
| `make validate-run SET=demo` | Run the selected validation experiment against prepared services. |

Read the component's setup instructions before building or starting it. Product
builds require the component-specific Java, Node, Docker or model-service tools.
Connection settings and credentials belong in ignored environment files.

### Website

Website pages and assets live in `landing/`, published evaluation reports live in
`reports/`, and the interactive WA Health Summary demo lives in `wahs/demo/`.
The [website guide](landing/README.md) covers local checks and publication.
Static hosting configuration lives in `compose/website/`.
