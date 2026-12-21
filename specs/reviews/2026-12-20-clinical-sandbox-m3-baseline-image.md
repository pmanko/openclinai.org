# Clinical sandbox Checkpoint 3 verification: pre-baked GHCR multi-store baseline

**Date:** 2026-12-20 ·
**Branch / PR:** `s1/sandbox-baseline-image` (`pmanko/openclinai.org#88`) ·
**Spec:** [../../environments/README.md](../../environments/README.md) (consolidated from `clinical-sandbox.md`) ·
**Result:** pass

## Scope verified

Checkpoint 3 of the integrated clinical sandbox:

1. Extended [../../scripts/hiv-baseline.py](../../scripts/hiv-baseline.py) with `--mode sandbox` (`openclinai_sandbox_baseline.v1`) while keeping default `--mode hiv` backwards-compatible. Restore runs all three database units in parallel, restores OpenMRS Lucene indexes and dynamically generated `openmrs-runtime.properties`, restores QueryStore Elasticsearch snapshots, copies `sandbox.html`, and verifies zero re-embedding (`documents_written() == 0`).
2. Baked the full 5,404-patient `sandbox-baseline:v0.2.0` `FROM scratch` multi-arch image (`linux/amd64,linux/arm64`), published it privately to GHCR, and pinned it by digest in [../../environments/clinical-sandbox/sandbox-baseline.json](../../environments/clinical-sandbox/sandbox-baseline.json).
3. Verified warm-start state retention without re-indexing, clean reset from zero volumes with zero re-embedding, the 14-service M1 smoke suite, cross-store parity invariants, and live IPS `Patient/$summary`.

## Pinned GHCR baseline image

- **Image:** `ghcr.io/pmanko/sandbox-baseline@sha256:003e7aea3da965cbed131a87fbaf22c7b44b0e69025c6ad1e495e8b445882276`
- **Tag:** `v0.2.0` (`visibility: private`, awaiting owner sign-off on `clinical-fhir-datasets` `M5` public flip)
- **Source release:** `datasets-v0.2.0` (`openclinai_sandbox_baseline.v1`, created `2026-12-21T06:49:05.369982+00:00`)
- **Embedding model SHA-256:** `6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452`
- **Embedding vocab SHA-256:** `07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3`
- **Elasticsearch version:** `8.13.4`

## Baked store and index counts

All 12 QueryStore resource types passed `check-querystore-drift.py` (`patient` `5,453 / 5,454`, drift `1`; `obs` `448,163 / 448,170`, drift `7` or `0.0016%`; remaining 10 types at `0` drift). Total indexed QueryStore documents: `516,038`.

| Store / Index | Metric | Count |
| --- | --- | ---: |
| OpenMRS MariaDB | Patients / Encounters / Obs / Orders | 5,454 / 15,728 / 448,170 / 22,426 |
| OpenMRS Lucene | Index files (`lucene-indexes.tar.gz`) | 150 |
| QueryStore ES | `querystore_patient` / `querystore_visit` / `querystore_encounter` | 5,453 / 15,724 / 15,728 |
| QueryStore ES | `querystore_obs` / `querystore_drug_order` / `querystore_test_order` | 448,163 / 16,875 / 5,551 |
| QueryStore ES | `querystore_condition` / `querystore_program` / `querystore_diagnosis` / `querystore_allergy` | 4,618 / 3,921 / 3 / 2 |
| OpenELIS `clinlims` | Patients / Samples / Results / Pending `eOrders` | 5,404 / 27,075 / 27,075 / 1,062 |
| Central HAPI v8 SHR | Patients / Observations / Pending `Task`s | 5,404 / 423,942 / 1,062 |

### Packaged baseline artifacts (manifest recorded in `m3-export-manifest.json`)

| Artifact | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `openmrs.sql.gz` | 61,467,124 | `28562a35449435dd896b753c486ee5a7a002ad504c308eabd73acc200b1c8165` |
| `lucene-indexes.tar.gz` | 8,225,265 | `349470a4f1b1b697cc2cda1f97dc2fd4be950a9e8285c22733bb15a3e62c6cdd` |
| `openelis.sql.gz` | 5,832,310 | `58f869c976bd42bce6250345b25b462df9f5ca4578465470a6cdf81f2d1c4a77` |
| `shr-hapi.sql.gz` | 214,969,288 | `9da701410f859db96af4611068f593173465c4fb1b2c12dc9179ecb146261820` |
| `sandbox.html` | 8,989,524 | `a84fdd571577dac307d8ba77cd35f940c383fedf2686a894fa1171d13b2f22a8` |

## Live clean-reset and warm-start verification

Measured on Apple Silicon macOS with the digest-pinned image cached locally:

| Scenario | Measured time | Result |
| --- | ---: | --- |
| Clean reset from zero volumes (`make sandbox-reset`) | 548.04s total (122–133s for 13 services; 416.2s for `openelis-app`) | `OK: 516038 QueryStore docs, Lucene ready, 27075 OpenELIS samples, 5404 SHR patients (0 documents re-embedded)` |
| Idempotent `make sandbox-up` while running | 7.02s | All 14 services retained, no restore triggered |
| Warm restart (`make sandbox-down` then `make sandbox-up`) | 345.18s total (48–58s for 13 services; 344.2s for `openelis-app`) | `Basic/m3-warm-start-sentinel` HTTP `200`, `0` documents re-embedded |

The `openelis-app` container runs under `linux/amd64` Rosetta emulation on Apple Silicon (`Catalina start Server startup in [374318] milliseconds`), which accounts for the gap between the ~2-minute clean reset of OpenMRS, Central SHR, QueryStore, Hub, and the OpenELIS sidecar/proxy and the full 14-service wall time.

### Live checks on the restored 5,404-patient baseline

| Check | Result |
| --- | --- |
| `make sandbox-smoke` (`artifacts/clinical-sandbox/m1-smoke.json`) | Pass: 14/14 core services, 0 leaked profile services, 0 non-loopback ports, `sidecar_dns_blocked: true` |
| Stratified 20-patient presence across MariaDB, OpenMRS FHIR2, OpenELIS, and SHR | 20 / 20 |
| `CIEL:162169` visit-note observations on smoke slice | 139 / 139 |
| Leaked unreturned or transfer-in outside labs in OpenMRS `obs` | 0 |
| OpenMRS orphan `obs` / orphan `orders` FKs | 0 / 0 |
| Full-baseline pending `Task` ↔ OpenELIS `electronic_order` UUID parity | 1,062 / 1,062 |
| OpenELIS negative draw-to-release turnaround lags | 0 |
| Live `Patient/$summary` on `openmrs-1016` (`dd66df66-1691-11df-97a5-7038c432aabf`) | HTTP `200` `Bundle` (`type: "document"`, `32` entries) |

## Bake and restore fixes folded into PR `#88`

1. **Boolean observations and pre-1970 audit timestamps:** Added `valueBoolean` to `CIEL:1065`/`1066` (`771`/`770`) mapping and `safe_audit_dt()` clamping administrative `date_created >= 1970-01-02 00:00:00` in [../../scripts/build-sandbox-corpus.py](../../scripts/build-sandbox-corpus.py) (preserving clinical `obs_datetime`), resolving `76,352` omitted boolean rows and `3` negative-epoch Elasticsearch `EXTERNAL_GTE` errors.
2. **Byte-based Elasticsearch disk watermarks:** Set `3gb` / `2gb` / `1gb` watermarks in [../../compose/clinical-sandbox.yml](../../compose/clinical-sandbox.yml) so laptop virtual disks do not block primary shard allocation at 85% full.
3. **Single-boot OpenMRS restore:** Pre-wrote `openmrs-runtime.properties` dynamically with fresh random encryption parameters (keeping secrets out of the image) and extracted `lucene-indexes.tar.gz` via the shared `/openmrs/data` volume (`--user 0`), skipping the first-boot install wizard and TRUNK-6418 Appointments race.
4. **PostgreSQL restore shell and purge hygiene:** Switched `_restore_postgres_dump` from Debian `sh` (`dash`) to `bash` for `set -o pipefail`, passed `OMRS_CONFIG_CREATE_TABLES=false` consistently on `compose_cmd create`, and removed `corpus-provenance.json` on `down --volumes`.

## Cleanup

Temporary sandbox containers, networks, and volumes were removed via `SANDBOX_PURGE=1 ./scripts/clinical-sandbox.sh down` (`corpus-provenance.json` removed, `120Gi` free disk on `/`). Pre-existing host containers (`harness-*`, `oe2-multiple-bridges-*`, `oe-remote-proof-*`, `csim-client-*`, `emr-3-ai-hub-*`, `bridge-*`) remained running untouched.
