# Clinical sandbox Checkpoint 2 verification: three-way projector and static scenario launchpad

**Date:** 2026-12-20 ·
**Branch / PR:** `s1/sandbox-projector` (`pmanko/openclinai.org#87`) ·
**Spec:** [../../environments/README.md](../../environments/README.md) (consolidated from `clinical-sandbox.md`) ·
**Result:** pass

## Scope verified

Checkpoint 2 of the integrated clinical sandbox:

1. Added `scripts/build-sandbox-corpus.py` projecting `datasets-v0.2.0` (`5,284` upgraded OpenMRS charts + `120` Kenyan Synthea charts) with shared deterministic UUIDs into MariaDB (`openmrs-sandbox.sql`), OpenELIS `clinlims` PostgreSQL (`openelis-sandbox.sql`), and Central HAPI FHIR v8 transaction bundles (`shr-transactions.ndjson`).
2. Generated static `sandbox.html` from `corpus-manifest.json` with pathway filters, deep links to OpenMRS, OpenELIS, and Central SHR, and an optional ground-truth manifest peek drawer.
3. Added `make sandbox-project-smoke` (`./scripts/clinical-sandbox.sh project-smoke`) to load a stratified 20-patient smoke slice across all three live stores and assert cross-store parity, zero leaked unreturned/outside labs, zero orphan FKs, and matching pending `Task`s.

## Full 5,404-patient offline projection

Projected from local `clinical-fhir-datasets` `v0.2.0` build outputs against the cached OpenMRS SQLite dictionary (`119f2775ee588037.sqlite`) in `23.2s` with zero unmapped concepts.

| Metric | Count |
| --- | ---: |
| Total patients (`openmrs` / `synthea`) | 5,404 (`5,284` / `120`) |
| Encounters / `CIEL:162169` clinic notes | 15,722 / 15,722 |
| Returned labs (OpenMRS + OpenELIS + SHR) | 22,815 |
| Unreturned 21-day delayed labs (OpenELIS + SHR; open `test_order` in OpenMRS) | 4,260 |
| Pending `Task` / OpenELIS `electronic_order` pairs | 1,062 |
| Transfer-in outside labs (SHR only, `Outside Referring CCC Facility`) | 655 |
| Missing baseline facts recorded in manifest | 1,934 |
| OpenELIS samples | 27,075 |
| Central SHR resources | 501,348 |
| Drug orders / conditions / allergies | 16,875 / 4,615 / 2 |

### Generated full-corpus artifacts (git-ignored under `artifacts/clinical-sandbox/corpus-full/`)

| Artifact | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `openmrs-sandbox.sql` | 196,555,165 | `eea4af76275217f38d166be947ed0b14c0c8e2f3fc69425233700408a76c9822` |
| `openelis-sandbox.sql` | 83,086,515 | `ecce23d7b0d1a2ff9d67ccf4cd633ea6c56f120f0de351d727c2633cc402b421` |
| `shr-transactions.ndjson` | 563,827,202 | `5492405929266cb033e4be0ff3caa381784fd80ff941b129accf4e7f18fde3d0` |
| `corpus-manifest.json` | 12,124,468 | `a18f8ad32ec30823244b8f737d5ac3fdc9d2b45a67590b44a07e90df8bb4bf78` |
| `sandbox.html` | 8,989,524 | `9bc9a4ab14e847b9780ac9d30aa9dbc4873af1044b807bdd1715624c97798998` |

The stratified 20-patient smoke slice (`corpus-smoke-20/`) produced a `48,830`-byte `sandbox.html` covering `14` OpenMRS and `6` Synthea charts (`139` encounters/notes, `146` returned labs, `10` delayed 21-day labs, `4` pending `Task`s, `5` transfer-in outside labs, `156` OpenELIS samples, `1,911` SHR resources).

## Live 20-patient three-way Docker verification

Command:

```bash
make sandbox-project-smoke
```

Smoke receipt (`artifacts/clinical-sandbox/m2-projection-smoke.json`, `2026-12-21T03:36:28.152027Z`):

| Invariant | Result |
| --- | --- |
| Patients matched across MariaDB, OpenMRS FHIR2, OpenELIS `clinlims`, and Central SHR | 20 / 20 |
| `CIEL:162169` visit-note observations matching `DocumentReference` counts | 139 / 139 |
| Leaked unreturned or transfer-in outside labs in OpenMRS `obs` | 0 |
| OpenMRS orphan `obs` / orphan `orders` FKs | 0 / 0 |
| OpenELIS delayed 21-day labs present in `clinlims.result` | 10 / 10 |
| OpenELIS negative draw-to-release turnaround lags | 0 |
| Pending `Task` UUID parity between Central SHR and OpenELIS `electronic_order` (`status_id = 21`) | 4 / 4 |
| Transfer-in outside labs in Central SHR with `Outside Referring CCC Facility` performer | 5 / 5 |

- **SHR transaction load:** `21` transaction bundles loaded cleanly into `http://127.0.0.1:8090/fhir`.
- **OpenMRS backend restart:** `clinical-sandbox-openmrs-backend` restarted healthy in `25.0s` after applying the overlay.
- **Live IPS `$summary` on projected transfer-in data:** `GET http://127.0.0.1:8090/fhir/Patient/dd66df66-1691-11df-97a5-7038c432aabf/$summary` (`openmrs-1016`, `1` transfer-in outside lab) returned HTTP `200` `Bundle` (`type: "document"`, `32` entries, starting with `Composition`; includes `Patient`, `Organization`, `25` `Observation`s, `Condition`, `AllergyIntolerance`, `DiagnosticReport`, and `MedicationRequest`).

## Live-verification fixes folded into PR `#87`

1. **Per-patient recipe UUID scoping:** `regimen_modernization` in `datasets-v0.2.0` reuses six `MedicationRequest` IDs across patients (e.g., `openmrs-med-switch-j05ar27-1`). Non-shared resource UUIDs are now hashed with `f"{dataset_id}:{resource_type}"` to prevent `orders.uuid` and HAPI FHIR `PUT` collisions. Covered by `test_projector_avoids_cross_patient_uuid_collisions_for_shared_recipe_ids`.
2. **OpenELIS 3.3.0 `clinlims` schema preamble:** Updated `_openelis_preamble_sql()` to insert localized test names via `clinlims.localization` + `clinlims.localization_value` (`locale='en'`) and use `clinlims.sample_type_test_seq`.
3. **Idempotent OpenMRS re-loads:** Switched Synthea `person_name` and `patient_identifier` inserts to `INSERT IGNORE INTO` so repeated `make sandbox-project-smoke` runs succeed cleanly without duplicate UUID errors.

## Cleanup

Temporary sandbox containers and volumes were removed via `SANDBOX_PURGE=1 ./scripts/clinical-sandbox.sh down` after recording the receipt. Pre-existing host containers (`harness-*`, `oe2-multiple-bridges-*`, `oe-remote-proof-*`, `csim-client-*`, `emr-3-ai-hub-*`, `bridge-*`) remained running untouched.
