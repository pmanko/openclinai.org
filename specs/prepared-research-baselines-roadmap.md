# Prepared Research Baselines

Status: proposed implementation contract; saved for owner review on 2026-10-09.
Owner: openclinai.org. This roadmap owns the baseline work linked from the
[umbrella roadmap](roadmap.md). The [environment guide](../environments/README.md)
continues to describe commands that actually work today.

## Goal

One command returns the local OpenMRS/ChartSearchAI environment to a named,
ready-to-use baseline. The default contains the established HIV dataset, seven
evaluation accounts, Elasticsearch-backed QueryStore and checked Gemma 4 12B.
First installation and repeated resets restore precomputed data and indexes;
they do not rebuild them. Users can also save their current environment as a
different local baseline and return to it later.

This is reusable setup tooling, not a backup service, database migration system,
experiment runner or new environment framework.

## Current Gap

- [Research setup](../scripts/chartsearch-research-setup.sh) currently imports the
  database and rebuilds indexes. It does not restore a prepared environment.
- [Compose](../compose/openmrs-2.8-refapp.yml) supplies Elasticsearch, but the
  research path omitted the backend selection after import. A local correction
  in [seed-local.sh](../scripts/seed-local.sh) sets it before module startup;
  deployment and fresh-start proof are still incomplete.
- The old cache script archived Elasticsearch's raw data directory and SQL
  completion records, not OpenMRS's search index. Native snapshot restore must
  replace that mechanism; do not resurrect it or the abandoned MySQL cache draft.
- OpenMRS keeps its own search files in `/openmrs/data/lucene/indexes` in the
  inspected installation. Core also records `search.indexVersion` in MariaDB.
  Restoring a database marker alone cannot restore a missing index.
- Appointments startup remains a separate prerequisite for a healthy baseline.
  Fix the native failure through the approved component path, never skip the module.

## User Contract

These are proposed interfaces, not claims that the commands are implemented.
Extend the existing Make/script entry points; do not create another launcher.

| Action | Proposed command | Required behavior |
| --- | --- | --- |
| First install or reset to default | `make chartsearch-research-setup` | Obtain the published HIV package if needed, replace only this stack's data/indexes, configure local endpoints and boot. No indexing. |
| Reset to another baseline | `make chartsearch-research-setup BASELINE=my-case` | Same restore path, using the explicitly named package. No indexing. |
| Ordinary start/stop | `make local-stack-up` / `make local-stack-down` | Keep current patients, accounts, conversations and indexes. No import or full rebuild. |
| Save current state | `make research-baseline-save BASELINE=my-case` | Finish pending native index updates, briefly stop writers, capture consistent state, then resume. Save locally; do not publish or reimport HIV. |
| Recompute and save current state | `make research-baseline-save BASELINE=my-case REBUILD=1` | Explicitly rebuild both indexes from the current database, then capture. Clinical records are not replaced. |
| Reproduce the canonical package from source | `make chartsearch-research-setup REBUILD=1` | Explicitly import the original HIV baseline, configure accounts/providers, build both indexes and save a new local candidate. Never overwrite the published package. |

Reset is explicitly destructive and prints the selected baseline and affected
stack. No additional questionnaire, manual SQL, multi-command restart sequence or
backup is required. Download and check the selected package before replacing
working data. Missing or incompatible packages fail clearly; never silently turn
a normal reset into a multi-hour rebuild. Saving refuses an existing local name;
choose another name instead of silently overwriting a usable baseline.

```mermaid
flowchart TD
    A[Setup or reset] --> B[Obtain selected prepared package]
    B --> C[Stop this stack's writers]
    C --> D[Restore database and both indexes]
    D --> E[Apply local endpoints and start stack]
    E --> F[OpenMRS and ChartSearchAI usable]
```

## What Is Saved

One baseline folder, with one small manifest and three related artifacts:

| Artifact | Contents and native mechanism |
| --- | --- |
| Database | MariaDB logical dump: clinical data, module schema, accounts/roles, application state and actual index-completion/version records. |
| OpenMRS index | Complete search-index files, captured with OpenMRS stopped and restored with compatible Core/search libraries before startup. |
| QueryStore index | Elasticsearch native snapshot of only `querystore_*` indexes, including embeddings. No raw Elasticsearch volume copy. |

The manifest records the baseline name, source dataset or parent baseline,
producer component/image revisions, native index versions, embedding model and
indexing settings, and the artifact references. Reuse existing provenance fields;
do not introduce a separate version-history database or hash every clinical row.

Stop all writers belonging to this stack for the final coordinated capture. Save
the database, OpenMRS files and Elasticsearch snapshot from that quiescent state.
Wait for snapshot success before marking the package complete. Resume services
on capture failure; incomplete packages must not be offered for restore.

Use a dedicated Elasticsearch snapshot repository for the exported package.
Finish and unregister it before packaging its files; never copy a repository
while Elasticsearch is writing it. Restore through the native snapshot API.
Restore the matching SQL completion records before allowing QueryStore to start.
Do not fabricate completion markers or disable normal change synchronization.

Named local baselines include local application state, including test edits and
conversations. They are not automatically safe to publish. Canonical HIV packages
are built before evaluation, without evaluation conversations or generated patients.
Machine-specific paths, runtime credentials and model weights are not part of the
package; existing setup configuration and cached downloads supply them.

## Reuse Rules

- Same baseline and compatible indexes: restore, even after containers/volumes
  were deleted. Keep downloaded packages outside the resettable runtime volumes.
- Ordinary restart: use the existing volumes directly, including while offline
  when required images and models are already present.
- Changed clinical data in a working environment: keep normal incremental indexing.
  Capture only after it catches up; saving alone must not force a full rebuild.
- Changed dataset, embedding representation or incompatible search/index format:
  explicitly prepare a new compatible package. Rebuild only affected indexes
  unless the operator explicitly requests a full rebuild.
- Prompt changes, answer-model selection, frontend changes and unrelated commits
  do not invalidate a prepared index. Producer revisions are provenance, not an
  automatic rule to reindex whenever any source hash changes.
- A component upgrade must pass a restore smoke against the declared baseline.
  If incompatible, explain which artifact needs rebuilding; no automatic downgrade,
  silent fallback to MySQL or custom migration compatibility layer.

## Distribution Decision

Prefer Git LFS for a small, infrequently updated canonical synthetic baseline:
keep its manifest and LFS pointers under `environments/baselines/hiv/`. Keep local
alternatives under ignored `artifacts/baselines/<name>/`. Do not add LFS tracking
or upload binary artifacts during the planning step.

Before selecting LFS, measure the first compressed package, inspect the account's
per-file limit and storage/download budget, and report the expected cost. GitHub
currently documents 2 GB per file for Free/Pro, 4 GB for Team and 5 GB for
Enterprise Cloud. Each changed LFS binary consumes storage for the whole new file;
downloads consume the owner's bandwidth ([file limits][1], [billing][2]). The account plan and package size
have not yet been verified. Do not assume LFS is free or unbounded.

If LFS does not fit, propose pinned [GitHub Release assets][3] and obtain the owner's
distribution decision before publishing. Check their limits too. Choose one
transport, not an adapter framework or automatic fallback between providers.
Do not invent chunking/storage infrastructure merely to evade a size limit.

The setup command fetches only the selected baseline when absent and otherwise
uses its local copy. A clean checkout must fetch actual artifacts, not mistake
LFS pointer text for data. Do not download all historical baselines in normal CI.
Never upload a locally captured database automatically. Public publication needs
an explicit synthetic-data/credentials review and owner approval; retain the
existing public demo passwords, not real user secrets. Transport integrity uses
LFS object verification or published artifact checksums, not database-wide auditing.

## Small Delivery Steps

| Step | Work and exit evidence |
| --- | --- |
| Make the real stack correct | Finish Elasticsearch selection and native module-startup remediation. Observe all installed modules started, Elasticsearch-backed retrieval, the HIV sample and seven account logins. No baseline is called ready before this. |
| Prepare one local baseline | Reuse existing import/configuration/build tools; add coordinated capture through native mechanisms. Restore into this stack's fresh storage and prove both indexes work without rebuilding. Measure package size; review the distribution choice. |
| Support reset and alternatives | Wire the proposed commands through one restore path. Save a small local clinical edit under another name; reset to HIV, then restore the alternative. Prove explicit recomputation and that ordinary save/reset do not recompute. |
| Distribute and hand off | Publish only the approved canonical package; verify a clean checkout can fetch and restore it. Update user/agent instructions, remove obsolete paths, and perform final scope/security/code review. |

Use small commit groups in the existing umbrella PR unless its scope requires an
owner-approved split. After each step report observed results and remaining gaps;
do not claim completion from unit tests or pause at an arbitrary commit boundary.
Owner approval is required for this implementation contract, paid distribution,
public package publication and any material expansion of scope.

## Acceptance

All rows are required for completion. Record results and links in the PR; this is
not a new test framework. Use real setup runs and short browser/API smoke checks.

| Requirement | Observable pass condition |
| --- | --- |
| Fresh machine path | After documented prerequisites, a clean checkout uses one setup command to fetch and restore the canonical package, with no manual data/index commands and no local embedding/index build. |
| Repeatable reset | Make a temporary synthetic chart change and conversation; one default reset removes both and returns the sampled chart, accounts and settings to the defined HIV baseline. No generated patients appear. |
| No recomputation | Cached setup, repeated reset and ordinary restart show no mass-index/bootstrap build or embedding-generation activity in native logs/status. Index identity and sampled search/chart results survive. Record timings, but impose no arbitrary speed threshold. |
| Correct services | All installed OpenMRS modules start; QueryStore reports Elasticsearch; patient/concept search and known HIV chart retrieval succeed; ChartSearchAI opens with both configured providers and checked 12B as default. |
| Alternative baseline | Save a completed local edit as `my-case`, reset to HIV, then restore `my-case`; the edit and intended local application state return. Saving did not reimport data or change the canonical package. |
| Explicit recomputation | Rebuild indexes from the current alternative state, save and restore it; the clinical edit remains and native indexing ran only when requested. A source-HIV rebuild also produces a restorable canonical candidate. |
| Safe failure | Missing, incomplete or incompatible packages fail before replacing working data; they do not trigger a hidden rebuild. Capture failure leaves no selectable partial package. No unrelated stack or cache is deleted. |
| Distribution | A separate clean checkout retrieves the approved published artifacts, restores them successfully, and does not need the producer's disk paths or credentials. Local alternatives remain unpublished. |
| Lean delivery | Final code-qa-style scope, simplicity, comments/docs and security review has no blocking findings. User guide, AGENTS and Make targets agree. Applicable existing repository checks pass; no tests assert Docker command spelling or container-name minutiae. |

No clinical-quality score, model latency target, benchmark/report publication,
token-counting suite or broad OpenMRS regression campaign is a setup gate. Do not
add a scheduler, background monitor, cache database, plugin registry, automatic
backup, migration engine or a second launcher. Keep dataset/index artifacts out
of ordinary Git blobs. Do not change unrelated services or inference behavior.

## Code and References

Reuse [Makefile](../Makefile), [research setup](../scripts/chartsearch-research-setup.sh),
[seed/import](../scripts/seed-local.sh), [start](../scripts/local-stack-up.sh),
[stop](../scripts/local-stack-down.sh), [index rebuild](../scripts/querystore-recreate-index.sh),
[Compose](../compose/openmrs-2.8-refapp.yml), [account setup](../scripts/provision-evaluation-users.py),
[baseline export precedent](../scripts/snapshot-baseline.sh) and
[`.gitattributes`](../.gitattributes). QueryStore owns
[bootstrap completion](../targets/querystore/api/src/main/java/org/openmrs/module/querystore/bootstrap/BootstrapServiceImpl.java)
and [backend selection](../targets/querystore/api/src/main/java/org/openmrs/module/querystore/backend/BackendStoreSelector.java).
Do not move this environment coordination into those product modules.

[1]: https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage
[2]: https://docs.github.com/en/billing/concepts/product-billing/git-lfs
[3]: https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases
[4]: https://www.elastic.co/guide/en/elasticsearch/reference/8.13/snapshot-restore.html
[5]: https://www.elastic.co/guide/en/elasticsearch/reference/8.13/snapshots-filesystem-repository.html

Elasticsearch's [native snapshot/restore][4] and [filesystem repository instructions][5]
govern cache export, consistency and compatibility, not raw volume copying.
The inspected [Core 2.9 search-index initialization](https://github.com/openmrs/openmrs-core/blob/3707c909e0dab4eb329cdd3ac866cfa6ffaff30a/api/src/main/java/org/openmrs/api/db/hibernate/HibernateContextDAO.java#L611) checks
`search.indexVersion`; prove reuse with the pinned runtime's actual files and
version marker, not just that database flag. Do not promise cross-version index
portability without a successful restore.
