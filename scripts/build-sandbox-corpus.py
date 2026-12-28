#!/usr/bin/env python3
"""Deterministic three-way projector and static scenario launchpad for the clinical sandbox.

Projects `clinical-fhir-datasets` (`datasets-v0.2.0`) patient bundles and manifests
into three synchronized stores sharing identical 36-char RFC 4122 UUIDs:

1. OpenMRS 3 MariaDB overlay SQL (`openmrs-sandbox.sql`):
   - Preserves original `person.uuid` for OpenMRS charts and assigns deterministic
     UUIDv5 IDs + `patient_id >= 20001` (`SYN-0001..`) for Kenyan Synthea charts.
   - Decodes `DocumentReference` progress notes into `obs` rows (`CIEL:162169`).
   - Projects returned labs (`issued` absent or `<= latest_encounter_end`) into `obs`.
   - Converts `pending_lab` `ServiceRequest`s and unreturned delayed-release labs
     (`issued > latest_encounter_end`) into open `orders` + `test_order` rows with
     zero result `obs` rows.
   - Omits `missing_baseline` and `transfer_in` outside baseline labs completely.
2. OpenELIS Global 2 PostgreSQL `clinlims` SQL (`openelis-sandbox.sql`):
   - Projects completed lab `Observation`s (including delayed-release labs) while
     preserving draw-to-release turnaround lags.
   - Projects every `pending_lab` `Task` + `ServiceRequest` into `clinlims.electronic_order`
     with `external_id = <task_uuid>` and `status_id = 21` (`Entered`).
3. Central HAPI FHIR v8 Consolidated SHR NDJSON (`shr-transactions.ndjson`):
   - Emits R4 `transaction` Bundles containing full longitudinal charts, notes,
     delayed-release labs, `pending_lab` `ServiceRequest`/`Task` pairs, and
     recovered `transfer_in` outside baseline labs tagged to
     `Organization/<outside_ccc_org_uuid>` ("Outside Referring CCC Facility").
4. Provenance manifest (`corpus-manifest.json`) and static `sandbox.html` launchpad.

Stdlib-only. Never mutates source bundles or writes outside `--output-dir`.
"""

from __future__ import annotations

import argparse
import base64
import copy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any
import uuid

SANDBOX_UUID_NAMESPACE = uuid.UUID("7b9e3c1a-4d52-5f8e-9a10-2c4b6e8d0f12")
CORPUS_SCHEMA = "openclinai.sandbox_corpus.v1"

OPENMRS_BASE_URI = "https://openclinai.org/fhir"
PERSON_UUID_SYSTEM = f"{OPENMRS_BASE_URI}/sid/openmrs-person-uuid"
OPENMRS_IDENTIFIER_SYSTEM = f"{OPENMRS_BASE_URI}/sid/openmrs-identifier"
PROVIDER_UUID_SYSTEM = f"{OPENMRS_BASE_URI}/sid/openmrs-provider-uuid"
SANDBOX_DATASET_ID_SYSTEM = f"{OPENMRS_BASE_URI}/sid/sandbox-dataset-id"
CIEL_SYSTEM = "https://openconceptlab.org/orgs/CIEL/sources/CIEL"
LOINC_SYSTEM = "http://loinc.org"
CVX_SYSTEM = "http://hl7.org/fhir/sid/cvx"
RXNORM_SYSTEM = "http://www.nlm.nih.gov/research/umls/rxnorm"
OUTSIDE_CCC_ORG_ID = str(uuid.uuid5(SANDBOX_UUID_NAMESPACE, "Organization:outside-referring-ccc"))
OUTSIDE_CCC_ORG_NAME = "Outside Referring CCC Facility"
DEFAULT_PROVIDER_UUID = "f9badd80-ab76-11e2-9e96-0800200c9a66"

SYNTHEA_PATIENT_ID_OFFSET = 20000
VISIT_ID_START = 100000
ENCOUNTER_ID_START = 100000
ENCOUNTER_PROVIDER_ID_START = 100000
OBS_ID_START = 1000000
ORDER_ID_START = 1000000
CONDITION_ID_START = 100000
ALLERGY_ID_START = 10000

OVERLAY_VISIT_ID_START = 500000
OVERLAY_ENCOUNTER_ID_START = 500000
OVERLAY_ENCOUNTER_PROVIDER_ID_START = 500000
OVERLAY_OBS_ID_START = 5000000
OVERLAY_ORDER_ID_START = 5000000
OVERLAY_CONDITION_ID_START = 500000
OVERLAY_ALLERGY_ID_START = 50000
OVERLAY_OE_SAMPLE_SEQ_START = 500001

CLEAN_COHORT_VARIANTS = frozenset({"enriched", "control", "structured"})
SHR_PATIENT_RESOURCE_TYPES = (
    "Task",
    "DiagnosticReport",
    "DocumentReference",
    "MedicationDispense",
    "MedicationRequest",
    "ServiceRequest",
    "Observation",
    "Procedure",
    "Condition",
    "AllergyIntolerance",
    "Encounter",
)

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_VL_CHANGE_RE = re.compile(
    r"Generated Observation/(?P<obs_id>\S+)\s*=\s*(?P<value>[0-9]+(?:\.[0-9]+)?)\s*(?P<unit>\S+)\s+on\s+(?P<draw>\d{4}-\d{2}-\d{2})"
    r"(?:.*?issued\s+(?P<issued>\d{4}-\d{2}-\d{2}))?"
)
_MYSQL_ESCAPES = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "0": "\0",
    "b": "\b",
    "Z": "\x1a",
    "'": "'",
    '"': '"',
    "\\": "\\",
}
_DICT_TABLES = frozenset(
    {
        "concept",
        "concept_name",
        "encounter_type",
        "order_frequency",
        "concept_reference_map",
        "concept_reference_term",
        "concept_reference_source",
        "drug",
    }
)
_SYS_TO_OMRS_SOURCES: dict[str, tuple[str, ...]] = {
    CIEL_SYSTEM: ("CIEL",),
    LOINC_SYSTEM: ("LOINC",),
    "http://snomed.info/sct": ("SNOMED CT", "SNOMED MVP", "SNOMED NP", "SNOMED-US", "SNOMED-UK"),
    RXNORM_SYSTEM: ("RxNORM", "OMOP-RxNORM", "RxNORM Comb"),
    "http://www.whocc.no/atc": ("WHOATC",),
    "http://hl7.org/fhir/sid/icd-10": ("ICD-10-WHO", "ICD-10", "ICD-10-WHO-2nd"),
    CVX_SYSTEM: ("HL-7-CVX",),
}

# Curated CIEL fallbacks for the Synthea background items not linked via SAME-AS maps in RefApp 2.8.
_CURATED_CIEL_FALLBACKS: dict[tuple[str, str], str] = {
    # Antihypertensives (RxNorm -> CIEL drug concepts)
    (RXNORM_SYSTEM, "310798"): "77696",  # Hydrochlorothiazide
    (RXNORM_SYSTEM, "308136"): "71137",  # Amlodipine
    (RXNORM_SYSTEM, "314076"): "78945",  # Lisinopril
    # CBC LOINCs -> CIEL lab concepts
    (LOINC_SYSTEM, "6690-2"): "678",     # White blood cells
    (LOINC_SYSTEM, "789-8"): "679",      # Red blood cells
    (LOINC_SYSTEM, "20570-8"): "1015",   # Hematocrit
    (LOINC_SYSTEM, "787-2"): "851",      # MCV
    (LOINC_SYSTEM, "785-6"): "1018",     # MCH
    (LOINC_SYSTEM, "786-4"): "1017",     # MCHC
    (LOINC_SYSTEM, "777-3"): "729",      # Platelets
    # Vital BP components
    (LOINC_SYSTEM, "8480-6"): "5085",    # Systolic BP
    (LOINC_SYSTEM, "8462-4"): "5086",    # Diastolic BP
    # Common Synthea CVX vaccines -> CIEL vaccine concepts
    (CVX_SYSTEM, "140"): "78032",        # Influenza vaccine
    (CVX_SYSTEM, "113"): "84879",        # Tetanus toxoid
    (CVX_SYSTEM, "52"): "77424",         # Hepatitis A vaccine
    (CVX_SYSTEM, "83"): "77424",         # Hepatitis A vaccine (ped/adol)
    (CVX_SYSTEM, "08"): "782",           # Hepatitis B vaccine
    (CVX_SYSTEM, "133"): "82215",        # Pneumococcal vaccine
    (CVX_SYSTEM, "33"): "82215",         # Pneumococcal vaccine
    (CVX_SYSTEM, "49"): "5261",          # Hib / other childhood vaccine fallback
    (CVX_SYSTEM, "121"): "5622",         # Zoster / other vaccine
}

# Stock OpenELIS test catalog mapping (LOINC -> (guid, name, section_hint, uom_hint, sample_type_key)).
OPENELIS_STOCK_TEST_BY_LOINC: dict[str, tuple[str, str, str, str, str]] = {
    "20447-9": ("b50d156e-0f6f-40cd-921c-4e831602a623", "Viral Load", "Molecular", "copies/mL", "sample.type.Sang"),
    "25836-8": ("b50d156e-0f6f-40cd-921c-4e831602a623", "Viral Load", "Molecular", "copies/mL", "sample.type.Sang"),
    "24467-3": ("a6718123-8d56-4103-9bbe-26b19306b83d", "CD4 absolute count", "Immunology", "cells/uL", "sample.type.Sang"),
    "8123-2": ("614652de-5e04-4fe7-a897-77d976317d2b", "CD4 percentage", "Immunology", "%", "sample.type.Sang"),
    "718-7": ("466b3775-e117-4268-92a7-3d3de95d43b3", "Hemoglobin", "Hematology", "g/dL", "sample.type.Sang"),
    "14682-9": ("d7f672c4-52ea-4c26-bdf0-e9527d2ba95f", "Creatinine", "Biochemistry", "umol/L", "sample.type.Serum"),
    "2160-0": ("d7f672c4-52ea-4c26-bdf0-e9527d2ba95f", "Creatinine", "Biochemistry", "umol/L", "sample.type.Serum"),
    "1742-6": ("3a3661a1-a166-4590-90bc-937912789739", "ALT", "Biochemistry", "U/L", "sample.type.Serum"),
    "1920-8": ("71a02f4a-70b8-47da-9527-b6d604a92921", "AST", "Biochemistry", "U/L", "sample.type.Serum"),
    "777-3": ("17ff4ca7-b8b6-44a1-bae0-97f38affc35c", "Platelets", "Hematology", "10^3/uL", "sample.type.Sang"),
    "6690-2": ("e08bdd35-b7e4-4910-ae73-da5b6447e901", "WBC", "Hematology", "10^3/uL", "sample.type.Sang"),
    "789-8": ("25249ec2-0dbb-4a45-8c97-836c175ab183", "RBC", "Hematology", "10^6/uL", "sample.type.Sang"),
    "20570-8": ("4dea29d7-09aa-4ae4-92e9-aed3cde44462", "Hematocrit", "Hematology", "%", "sample.type.Sang"),
    "787-2": ("8980331d-7d69-4364-a793-e1855ea58360", "MCV", "Hematology", "fL", "sample.type.Sang"),
    "785-6": ("78e49ba2-72f8-49df-99f1-5fc2a3c0914c", "MCH", "Hematology", "pg", "sample.type.Sang"),
    "786-4": ("a7d20177-a559-4829-ad77-94b9b1ff025b", "MCHC", "Hematology", "g/dL", "sample.type.Sang"),
    "2345-7": ("8410a83b-d09a-475d-a71c-1fcbcca94e58", "Glucose", "Biochemistry", "mg/dL", "sample.type.Plasma"),
}

# Extra lab tests inserted idempotently into clinlims.test when absent.
OPENELIS_EXTRA_TESTS: tuple[tuple[str, str, str, str], ...] = (
    ("31790-9", "Serum CrAg", "sample.type.Serum", "8f3c5c10-2a41-5f44-9a08-111111110001"),
    ("95127-7", "Urine TB-LAM", "sample.type.Urines", "8f3c5c10-2a41-5f44-9a08-111111110002"),
    ("85362-2", "GeneXpert MTB/RIF", "sample.type.Sang", "8f3c5c10-2a41-5f44-9a08-111111110003"),
    ("20507-0", "VDRL/RPR", "sample.type.Serum", "8f3c5c10-2a41-5f44-9a08-111111110004"),
    ("62238-1", "eGFR CKD-EPI", "sample.type.Serum", "8f3c5c10-2a41-5f44-9a08-111111110005"),
    ("29576-6", "Generic Lab Panel", "sample.type.Sang", "8f3c5c10-2a41-5f44-9a08-111111110099"),
)
OPENELIS_FALLBACK_TEST_GUID = "8f3c5c10-2a41-5f44-9a08-111111110099"


def deterministic_uuid(resource_type: str, original_id: str) -> str:
    return str(uuid.uuid5(SANDBOX_UUID_NAMESPACE, f"{resource_type}:{original_id}"))


def is_uuid(value: str | None) -> bool:
    return bool(value and _UUID_RE.match(value.strip()))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_fhir_timestamp(raw: str | None) -> datetime | None:
    if not raw or not str(raw).strip():
        return None
    s = str(raw).strip()
    if len(s) == 10:
        try:
            d = datetime.fromisoformat(s)
            return d.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        except ValueError:
            return None
    iso = s[:-1] + "+00:00" if s.endswith("Z") else s
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_mysql_dt(raw: str | None, fallback: str = "2025-01-01 09:00:00") -> str:
    if not raw or not str(raw).strip():
        return fallback
    s = str(raw).strip()
    if len(s) == 10:
        return f"{s} 09:00:00"
    iso = s[:-1] + "+00:00" if s.endswith("Z") else s
    try:
        dt = datetime.fromisoformat(iso)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return fallback


MIN_AUDIT_DT = "1970-01-02 00:00:00"


def safe_audit_dt(dt_str: str) -> str:
    """Clamp administrative date_created >= Unix epoch so ES EXTERNAL_GTE versions stay positive."""
    return MIN_AUDIT_DT if dt_str < MIN_AUDIT_DT else dt_str


def to_pg_ts(raw: str | None, fallback: str = "2025-01-01 09:00:00") -> str:
    return to_mysql_dt(raw, fallback=fallback)


def to_mysql_date(raw: str | None) -> str | None:
    if not raw or not str(raw).strip():
        return None
    s = str(raw).strip()[:10]
    return s if re.match(r"^\d{4}-\d{2}-\d{2}$", s) else None


def sql_str(value: Any, *, max_len: int | None = None) -> str:
    if value is None:
        return "NULL"
    text = str(value)
    if max_len is not None and len(text) > max_len:
        text = text[:max_len]
    escaped = (
        text.replace("\\", "\\\\")
        .replace("\x00", "")
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("'", "\\'")
    )
    return f"'{escaped}'"


def pg_str(value: Any, *, max_len: int | None = None) -> str:
    if value is None:
        return "NULL"
    text = str(value).replace("\x00", "")
    if max_len is not None and len(text) > max_len:
        text = text[:max_len]
    return "'" + text.replace("'", "''") + "'"


def sql_num(value: Any) -> str:
    if value is None or value == "":
        return "NULL"
    return str(int(value)) if isinstance(value, bool) else str(value)


def _parse_mysql_tuple_line(line: str) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []
    i = 0
    n = len(line)
    while i < n:
        while i < n and line[i] != "(":
            i += 1
        if i >= n:
            break
        i += 1
        row: list[Any] = []
        while i < n:
            while i < n and line[i] in " \t":
                i += 1
            if i < n and line[i] == "'":
                i += 1
                buf: list[str] = []
                while i < n:
                    ch = line[i]
                    if ch == "\\" and i + 1 < n:
                        nxt = line[i + 1]
                        buf.append(_MYSQL_ESCAPES.get(nxt, nxt))
                        i += 2
                    elif ch == "'":
                        if i + 1 < n and line[i + 1] == "'":
                            buf.append("'")
                            i += 2
                        else:
                            i += 1
                            break
                    else:
                        buf.append(ch)
                        i += 1
                row.append("".join(buf))
            else:
                start = i
                while i < n and line[i] not in ",)":
                    i += 1
                tok = line[start:i].strip()
                if tok == "NULL":
                    row.append(None)
                elif tok.startswith("b'") and tok.endswith("'"):
                    row.append(int(tok[2:-1], 2))
                else:
                    try:
                        row.append(float(tok) if ("." in tok or "e" in tok or "E" in tok) else int(tok))
                    except ValueError:
                        row.append(tok)
            while i < n and line[i] in " \t":
                i += 1
            if i < n and line[i] == ",":
                i += 1
                continue
            if i < n and line[i] == ")":
                i += 1
                break
        rows.append(tuple(row))
        while i < n and line[i] in ",;\r\n \t":
            i += 1
    return rows


def ensure_concept_sqlite(source_path: Path, cache_dir: Path | None = None) -> Path:
    resolved = source_path.expanduser().resolve()
    if resolved.suffix in (".sqlite", ".db"):
        return resolved
    if not resolved.is_file():
        raise FileNotFoundError(f"OpenMRS SQL dump not found: {resolved}")
    digest = sha256_file(resolved)[:16]
    base_cache = cache_dir or (Path.home() / ".cache" / "clinical-fhir-datasets" / "openmrs")
    db_path = base_cache / f"dict-v2-{digest}.sqlite"
    if db_path.is_file() and db_path.stat().st_size > 0:
        return db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = db_path.with_suffix(".sqlite.tmp")
    tmp_db.unlink(missing_ok=True)
    opener = (
        (lambda: gzip.open(resolved, "rt", encoding="utf-8", errors="replace"))
        if resolved.suffix == ".gz"
        else (lambda: resolved.open("rt", encoding="utf-8", errors="replace"))
    )
    conn = sqlite3.connect(tmp_db)
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA synchronous = OFF")
        cur.execute("PRAGMA journal_mode = MEMORY")
        cols_by_tbl: dict[str, list[str]] = {}
        in_create: str | None = None
        in_insert: str | None = None
        batch: list[tuple[Any, ...]] = []

        def flush() -> None:
            nonlocal batch
            if batch and in_insert:
                ph = ",".join("?" for _ in cols_by_tbl[in_insert])
                cur.executemany(f'INSERT INTO "{in_insert}" VALUES ({ph})', batch)
                batch = []

        with opener() as fh:
            for line in fh:
                if in_insert:
                    if line.startswith("("):
                        batch.extend(_parse_mysql_tuple_line(line))
                        if len(batch) >= 5000:
                            flush()
                        if line.rstrip().endswith(";"):
                            flush()
                            in_insert = None
                    else:
                        flush()
                        in_insert = None
                    continue
                if in_create:
                    if line.startswith(")"):
                        cols_sql = ", ".join(f'"{c}"' for c in cols_by_tbl[in_create])
                        cur.execute(f'CREATE TABLE "{in_create}" ({cols_sql})')
                        in_create = None
                    else:
                        m = re.match(r"^\s+`([^`]+)`\s+", line)
                        if m:
                            cols_by_tbl[in_create].append(m.group(1))
                    continue
                if line.startswith("CREATE TABLE `"):
                    m = re.match(r"^CREATE TABLE `([^`]+)`", line)
                    if m and m.group(1) in _DICT_TABLES:
                        in_create = m.group(1)
                        cols_by_tbl[in_create] = []
                elif line.startswith("INSERT INTO `"):
                    m = re.match(r"^INSERT INTO `([^`]+)` VALUES(.*)$", line)
                    if m and m.group(1) in cols_by_tbl:
                        in_insert = m.group(1)
                        rest = m.group(2).strip()
                        if rest:
                            batch.extend(_parse_mysql_tuple_line(rest))
                            if rest.endswith(";"):
                                flush()
                                in_insert = None
        flush()
        conn.commit()
    finally:
        conn.close()
    tmp_db.replace(db_path)
    return db_path


@dataclass(frozen=True)
class ResolvedConcept:
    concept_id: int
    datatype_id: int
    class_id: int
    uuid: str


class OpenMRSConceptResolver:
    """Resolves FHIR CodeableConcepts to OpenMRS `concept_id` integers without assuming CIEL==ID."""

    def __init__(self, sqlite_path: Path) -> None:
        conn = sqlite3.connect(sqlite_path)
        try:
            self.by_ref: dict[tuple[str, str], ResolvedConcept] = {}
            self.by_uuid: dict[str, ResolvedConcept] = {}
            for cid, dt, cl, cuuid in conn.execute(
                "SELECT concept_id, datatype_id, class_id, uuid FROM concept ORDER BY retired ASC, concept_id ASC"
            ):
                rc = ResolvedConcept(int(cid), int(dt), int(cl), str(cuuid))
                self.by_uuid.setdefault(rc.uuid, rc)

            for cid, dt, cl, cuuid, src, code in conn.execute(
                """
                SELECT c.concept_id, c.datatype_id, c.class_id, c.uuid, crs.name, crt.code
                FROM concept c
                JOIN concept_reference_map crm ON crm.concept_id = c.concept_id
                JOIN concept_reference_term crt ON crt.concept_reference_term_id = crm.concept_reference_term_id
                JOIN concept_reference_source crs ON crs.concept_source_id = crt.concept_source_id
                ORDER BY c.retired ASC, crm.concept_map_type_id ASC, c.concept_id ASC
                """
            ):
                rc = ResolvedConcept(int(cid), int(dt), int(cl), str(cuuid))
                self.by_ref.setdefault((str(src), str(code)), rc)

            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.frequencies = {}
            if "order_frequency" in tables:
                self.frequencies = dict(conn.execute(
                    "SELECT concept_id, min(order_frequency_id) FROM order_frequency "
                    "WHERE retired = 0 GROUP BY concept_id HAVING count(*) = 1"
                ))
            self.encounter_types = {}
            if "encounter_type" in tables:
                self.encounter_types = dict(conn.execute(
                    "SELECT name, encounter_type_id FROM encounter_type WHERE retired = 0"
                ))
            # A concept can cover several strengths. Only bind a unique exact product.
            self.products = {}
            if any(col[1] == "name" for col in conn.execute("PRAGMA table_info(drug)")):
                for cid, name, did in conn.execute(
                    "SELECT concept_id, lower(trim(name)), min(drug_id) FROM drug "
                    "WHERE retired = 0 AND concept_id IS NOT NULL AND trim(name) != '' "
                    "GROUP BY concept_id, lower(trim(name)) HAVING count(*) = 1"
                ):
                    self.products[cid, name] = did
            self.labels = set()
            if "concept_name" in tables:
                self.labels = set(conn.execute(
                    "SELECT concept_id, lower(trim(name)) FROM concept_name WHERE voided = 0 AND locale = 'en'"
                ))
        finally:
            conn.close()

        note_rc = self.resolve_ciel("162169")
        if note_rc is None:
            raise RuntimeError("Required OpenMRS note concept CIEL:162169 not found in dictionary")
        self.visit_note_concept_id = note_rc.concept_id
        other_rc = self.resolve_ciel("5622")
        if other_rc is None:
            raise RuntimeError("Required OpenMRS fallback concept CIEL:5622 (Other) not found in dictionary")
        self.other_concept_id = other_rc.concept_id
        yes_rc = self.resolve_ciel("1065")
        no_rc = self.resolve_ciel("1066")
        self.yes_concept_id = yes_rc.concept_id if yes_rc else None
        self.no_concept_id = no_rc.concept_id if no_rc else None

    def resolve_ciel(self, code: str) -> ResolvedConcept | None:
        cleaned = str(code).strip()
        if not cleaned:
            return None
        padded = f"{cleaned}{'A' * max(0, 36 - len(cleaned))}"
        if len(padded) == 36 and padded in self.by_uuid:
            return self.by_uuid[padded]
        return self.by_ref.get(("CIEL", cleaned))

    def resolve(self, cc: dict[str, Any] | None) -> tuple[ResolvedConcept | None, bool]:
        if not isinstance(cc, dict):
            return None, False
        codings = sorted(
            [c for c in (cc.get("coding") or []) if isinstance(c, dict)],
            key=lambda item: 0 if item.get("system") == CIEL_SYSTEM else 1,
        )
        for coding in codings:
            sys_url = str(coding.get("system") or "")
            code = str(coding.get("code") or "").strip()
            if not code:
                continue
            if sys_url == f"{OPENMRS_BASE_URI}/CodeSystem/openmrs-concept":
                # Legacy numeric IDs are local. Require matching target terminology as well.
                hit = self.resolve_ciel(code)
                label = (coding.get("display") or cc.get("text") or "").strip().lower()
                # The original adult form predates the current SpO2 label.
                if code == "5092" and label == "blood oxygen saturation":
                    label = "spo2"
                if hit and (hit.concept_id, label) in self.labels:
                    return hit, True
            if sys_url == CIEL_SYSTEM:
                hit = self.resolve_ciel(code)
                if hit:
                    return hit, True
            for src_name in _SYS_TO_OMRS_SOURCES.get(sys_url, ()):
                hit = self.by_ref.get((src_name, code))
                if hit:
                    return hit, True
        for coding in codings:
            key = (str(coding.get("system") or ""), str(coding.get("code") or "").strip())
            fb = _CURATED_CIEL_FALLBACKS.get(key)
            if fb:
                hit = self.resolve_ciel(fb)
                if hit:
                    return hit, True
        return None, False


def _is_lab_observation(obs: dict[str, Any]) -> bool:
    for cat in obs.get("category") or []:
        for coding in cat.get("coding") or []:
            if coding.get("code") == "laboratory":
                return True
    return False


def _extract_loinc_code(cc: dict[str, Any] | None) -> str | None:
    if not isinstance(cc, dict):
        return None
    for coding in cc.get("coding") or []:
        if coding.get("system") == LOINC_SYSTEM and coding.get("code"):
            return str(coding["code"]).strip()
    return None


def _extract_openelis_test_meta(cc: dict[str, Any] | None) -> tuple[str, str]:
    loinc = _extract_loinc_code(cc)
    if loinc and loinc in OPENELIS_STOCK_TEST_BY_LOINC:
        guid, _name, _sec, _uom, sample_key = OPENELIS_STOCK_TEST_BY_LOINC[loinc]
        return guid, sample_key
    for extra_loinc, _name, sample_key, guid in OPENELIS_EXTRA_TESTS:
        if loinc == extra_loinc:
            return guid, sample_key
    text = str((cc or {}).get("text") or "").lower()
    if "viral load" in text:
        return OPENELIS_STOCK_TEST_BY_LOINC["20447-9"][0], "sample.type.Sang"
    if "cd4%" in text or "cd4 percent" in text:
        return OPENELIS_STOCK_TEST_BY_LOINC["8123-2"][0], "sample.type.Sang"
    if "cd4" in text:
        return OPENELIS_STOCK_TEST_BY_LOINC["24467-3"][0], "sample.type.Sang"
    if "crag" in text or "cryptococ" in text:
        return "8f3c5c10-2a41-5f44-9a08-111111110001", "sample.type.Serum"
    if "tb-lam" in text or "lipoarabinomannan" in text:
        return "8f3c5c10-2a41-5f44-9a08-111111110002", "sample.type.Urines"
    if "genexpert" in text or "mtb/rif" in text:
        return "8f3c5c10-2a41-5f44-9a08-111111110003", "sample.type.Sang"
    if "vdrl" in text or "rpr" in text:
        return "8f3c5c10-2a41-5f44-9a08-111111110004", "sample.type.Serum"
    return OPENELIS_FALLBACK_TEST_GUID, "sample.type.Sang"


def _rewrite_references(obj: Any, ref_map: dict[str, str]) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k == "reference" and isinstance(v, str) and v in ref_map:
                out[k] = ref_map[v]
            else:
                out[k] = _rewrite_references(v, ref_map)
        return out
    if isinstance(obj, list):
        return [_rewrite_references(item, ref_map) for item in obj]
    return obj


def _clean_plain_note_text(note_text: str) -> str:
    """Strip Markdown bold/heading syntax so CIEL:162169 plain-text observations render cleanly."""
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", note_text)
    cleaned = re.sub(r"(?m)^#{1,6}\s+", "", cleaned)
    return cleaned


def _extract_patient_identity(
    dataset_id: str,
    patient_res: dict[str, Any],
    baseline_patient_res: dict[str, Any] | None = None,
) -> tuple[str, int, str, str]:
    """Return `(patient_uuid, openmrs_patient_id, chart_number, display_name)`.

    Falls back to `baseline_patient_res` when a `cfd cohort` overlay stripped
    `openmrs-person-uuid` or `openmrs-identifier`.
    """
    names = patient_res.get("name") or []
    display_name = dataset_id
    if names:
        n0 = names[0]
        if n0.get("text"):
            display_name = str(n0["text"]).strip()
        else:
            parts = [*(n0.get("given") or []), n0.get("family") or ""]
            joined = " ".join(str(p).strip() for p in parts if str(p).strip())
            if joined:
                display_name = joined

    chart_number = dataset_id
    openmrs_uuid = None
    sources = [patient_res] + ([baseline_patient_res] if baseline_patient_res else [])
    for src in sources:
        for ident in src.get("identifier") or []:
            sys_url = ident.get("system")
            val = str(ident.get("value") or "").strip()
            if sys_url == PERSON_UUID_SYSTEM and is_uuid(val) and openmrs_uuid is None:
                openmrs_uuid = val.lower()
            elif sys_url == OPENMRS_IDENTIFIER_SYSTEM and val and chart_number == dataset_id:
                chart_number = val

    if dataset_id.startswith("openmrs-"):
        num = int(dataset_id.split("-", 1)[1])
        pat_uuid = openmrs_uuid or deterministic_uuid("Patient", dataset_id)
        return pat_uuid, num, chart_number, display_name

    if dataset_id.startswith("synthea-"):
        num = int(dataset_id.split("-", 1)[1])
        pat_uuid = deterministic_uuid("Patient", dataset_id)
        return pat_uuid, SYNTHEA_PATIENT_ID_OFFSET + num, f"SYN-{num:04d}", display_name

    raise ValueError(f"Unsupported dataset patient_id prefix: {dataset_id!r}")


def _derive_pathway_tags(manifest: dict[str, Any], bundle: dict[str, Any], unreturned_count: int) -> list[str]:
    tags: list[str] = []
    pid = str(manifest.get("patient_id") or "")
    if pid.startswith("openmrs-"):
        tags.append("openmrs")
    elif pid.startswith("synthea-"):
        tags.append("synthea")

    wf_kinds = {wf.get("kind") for wf in manifest.get("withheld_facts") or []}
    wf_ids = " ".join(str(wf.get("fact_id") or "") for wf in manifest.get("withheld_facts") or [])
    if "pending_lab" in wf_kinds:
        tags.append("pending_lab")
    if unreturned_count > 0:
        tags.append("lab_lag_21d")
    if "note-transfer-in" in wf_ids or "missing-baseline-transfer-" in wf_ids:
        tags.append("transfer_in")
    if "missing_baseline" in wf_kinds:
        tags.append("missing_baseline")
    if "note_only" in wf_kinds:
        tags.append("note_only")

    for rec in manifest.get("applied_recipes") or []:
        name = rec.get("name")
        mode = str(rec.get("mode") or "")
        if name == "regimen_modernization" and ("switch" in mode or "legacy" in mode):
            tags.append("toxicity_switch")
        if name == "viral_load_series" and "independent_failure" in mode:
            tags.append("virologic_failure")

    for entry in bundle.get("entry") or []:
        res = entry.get("resource") or {}
        rt = res.get("resourceType")
        if rt == "MedicationRequest":
            txt = str(res.get("medicationCodeableConcept", {}).get("text") or "").lower()
            if "rifampicin" in txt or "supplemental dose" in txt or "rhze" in txt:
                tags.append("tb_rifampicin_tail")
        elif rt == "Observation" and _is_lab_observation(res):
            txt = str(res.get("code", {}).get("text") or "").lower()
            if "viral load" in txt:
                val = (res.get("valueQuantity") or {}).get("value")
                try:
                    if val is not None and 50 <= float(val) < 1000:
                        tags.append("low_level_viremia")
                    elif val is not None and float(val) >= 1000:
                        tags.append("virologic_failure")
                except (TypeError, ValueError):
                    pass
        elif rt == "Patient":
            bdate = to_mysql_date(res.get("birthDate"))
            if bdate:
                year = int(bdate[:4])
                if year >= 2008:
                    tags.append("pediatric")

    return sorted(set(tags))


def _recover_transfer_outside_obs(
    manifest: dict[str, Any],
    baseline_bundle: dict[str, Any] | None,
    patient_ref: str,
    outside_org_ref: str,
) -> list[dict[str, Any]]:
    recovered: list[dict[str, Any]] = []
    base_obs_by_id: dict[str, dict[str, Any]] = {}
    if baseline_bundle:
        for entry in baseline_bundle.get("entry") or []:
            res = entry.get("resource") or {}
            if res.get("resourceType") == "Observation" and res.get("id"):
                base_obs_by_id[str(res["id"])] = res

    vl_changes: dict[str, tuple[float, str, str, str | None]] = {}
    for rec in manifest.get("applied_recipes") or []:
        if rec.get("name") == "viral_load_series":
            for line in rec.get("changes") or []:
                m = _VL_CHANGE_RE.search(str(line))
                if m:
                    vl_changes[m.group("obs_id")] = (
                        float(m.group("value")),
                        m.group("unit"),
                        m.group("draw"),
                        m.group("issued"),
                    )

    for wf in manifest.get("withheld_facts") or []:
        fid = str(wf.get("fact_id") or "")
        if not fid.startswith("missing-baseline-transfer-"):
            continue
        orig_obs_id = fid[len("missing-baseline-transfer-"):]
        if orig_obs_id in base_obs_by_id:
            obs = copy.deepcopy(base_obs_by_id[orig_obs_id])
            obs["id"] = orig_obs_id
            obs["subject"] = {"reference": patient_ref}
            obs["performer"] = [{"reference": outside_org_ref}]
            obs.setdefault("note", []).append(
                {"text": "Historical outside-facility baseline lab reconciled on transfer-in (SHR only)."}
            )
            recovered.append(obs)
        elif orig_obs_id in vl_changes:
            val, _unit, draw_date, issued_date = vl_changes[orig_obs_id]
            obs_num = int(val) if val.is_integer() else val
            obs = {
                "resourceType": "Observation",
                "id": orig_obs_id,
                "status": "final",
                "category": [
                    {
                        "coding": [
                            {
                                "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                                "code": "laboratory",
                            }
                        ]
                    }
                ],
                "code": {
                    "coding": [
                        {
                            "system": LOINC_SYSTEM,
                            "code": "20447-9",
                            "display": "HIV 1 RNA [#/volume] (viral load) in Serum or Plasma by NAA with probe detection",
                        },
                        {
                            "system": CIEL_SYSTEM,
                            "code": "856",
                            "display": "HIV viral load",
                        },
                    ],
                    "text": "HIV-1 viral load",
                },
                "subject": {"reference": patient_ref},
                "effectiveDateTime": draw_date,
                "valueQuantity": {
                    "value": obs_num,
                    "unit": "copies/mL",
                    "system": "http://unitsofmeasure.org",
                    "code": "{copies}/mL",
                },
                "performer": [{"reference": outside_org_ref}],
                "note": [
                    {"text": "Historical outside-facility baseline viral load reconciled on transfer-in (SHR only)."}
                ],
            }
            if issued_date:
                obs["issued"] = f"{issued_date}T10:00:00+03:00"
            recovered.append(obs)
    return recovered


@dataclass(frozen=True)
class PatientInput:
    cohort: str
    manifest_path: Path
    bundle_path: Path
    baseline_bundle_path: Path | None
    manifest: dict[str, Any]
    bundle: dict[str, Any]


def load_cohort_inputs(
    patients_dir: Path,
    cohort: str,
    baseline_dir: Path | None = None,
) -> list[PatientInput]:
    items: list[PatientInput] = []
    for mp in sorted(patients_dir.glob("*.manifest.json")):
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        bp = patients_dir / str(manifest["bundle_file"])
        if not bp.is_file():
            raise FileNotFoundError(f"Bundle missing for {mp}: {bp}")
        base_bp = (baseline_dir / str(manifest["bundle_file"])) if baseline_dir else None
        if base_bp is not None and not base_bp.is_file():
            base_bp = None
        items.append(
            PatientInput(
                cohort=cohort,
                manifest_path=mp,
                bundle_path=bp,
                baseline_bundle_path=base_bp,
                manifest=manifest,
                bundle=json.loads(bp.read_text(encoding="utf-8")),
            )
        )
    return items


def load_cfd_cohort_run_inputs(
    cohort_run_dir: Path,
    variant: str = "enriched",
    openmrs_baseline_dir: Path | None = None,
    synthea_baseline_dir: Path | None = None,
) -> list[PatientInput]:
    """Load clean clinical FHIR bundles from a `cfd cohort` run directory (never `altered` or `private/`)."""
    if variant not in CLEAN_COHORT_VARIANTS:
        raise ValueError(
            f"Unsupported cohort variant {variant!r}; expected one of {sorted(CLEAN_COHORT_VARIANTS)} (never 'altered')"
        )
    variant_dir = cohort_run_dir / variant
    if not variant_dir.is_dir():
        raise FileNotFoundError(f"Cohort variant directory not found: {variant_dir}")

    run_manifest: dict[str, str] = {}
    manifest_path = cohort_run_dir / "manifest.json"
    if manifest_path.is_file():
        loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            run_manifest = {str(k): str(v) for k, v in loaded.items()}

    items: list[PatientInput] = []
    for bp in sorted(variant_dir.glob("*.fhir.json")):
        rel_key = f"{variant}/{bp.name}"
        if rel_key in run_manifest:
            actual_sha = sha256_file(bp)
            if actual_sha != run_manifest[rel_key]:
                raise ValueError(
                    f"Checksum mismatch for {rel_key}: expected {run_manifest[rel_key]}, got {actual_sha}"
                )
        dataset_id = bp.name.removesuffix(".fhir.json")
        if dataset_id.startswith("openmrs-"):
            cohort = "openmrs"
            base_dir = openmrs_baseline_dir
        elif dataset_id.startswith("synthea-"):
            cohort = "synthea"
            base_dir = synthea_baseline_dir
        else:
            raise ValueError(f"Unsupported dataset patient_id prefix in {bp.name!r}")
        base_bp = (base_dir / bp.name) if base_dir else None
        if base_bp is not None and not base_bp.is_file():
            base_bp = None
        items.append(
            PatientInput(
                cohort=cohort,
                manifest_path=manifest_path if manifest_path.is_file() else bp,
                bundle_path=bp,
                baseline_bundle_path=base_bp,
                manifest={
                    "patient_id": dataset_id,
                    "bundle_file": bp.name,
                    "applied_recipes": [],
                    "withheld_facts": [],
                },
                bundle=json.loads(bp.read_text(encoding="utf-8")),
            )
        )
    return items


def select_stratified_smoke_patients(inputs: list[PatientInput], count: int = 20) -> list[PatientInput]:
    """Deterministically pick 20 stratified patients covering every clinical pathway."""
    openmrs_items = [p for p in inputs if p.cohort == "openmrs"]
    synthea_items = [p for p in inputs if p.cohort == "synthea"]
    target_omrs = min(len(openmrs_items), max(1, round(count * 0.7)))
    target_syn = min(len(synthea_items), count - target_omrs)
    if target_omrs + target_syn < count:
        target_omrs = min(len(openmrs_items), count - target_syn)

    def pick_from(pool: list[PatientInput], goal: int, required_tags: tuple[str, ...]) -> list[PatientInput]:
        chosen: list[PatientInput] = []
        chosen_ids: set[str] = set()
        tag_cache: dict[str, set[str]] = {}
        for p in pool:
            enc_ends = [
                str((e["resource"].get("period") or {}).get("end") or (e["resource"].get("period") or {}).get("start") or "")
                for e in p.bundle.get("entry") or []
                if e.get("resource", {}).get("resourceType") == "Encounter"
            ]
            latest_end = parse_fhir_timestamp(max(enc_ends)) if enc_ends else None
            unret = 0
            for e in p.bundle.get("entry") or []:
                r = e.get("resource") or {}
                if r.get("resourceType") == "Observation" and _is_lab_observation(r):
                    iss = parse_fhir_timestamp(r.get("issued"))
                    if iss and latest_end and iss > latest_end:
                        unret += 1
            tag_cache[p.manifest["patient_id"]] = set(_derive_pathway_tags(p.manifest, p.bundle, unret))

        for tag in required_tags:
            if len(chosen) >= goal:
                break
            for p in pool:
                pid = p.manifest["patient_id"]
                if pid not in chosen_ids and tag in tag_cache[pid]:
                    chosen.append(p)
                    chosen_ids.add(pid)
                    break

        for p in pool:
            if len(chosen) >= goal:
                break
            pid = p.manifest["patient_id"]
            if pid not in chosen_ids:
                chosen.append(p)
                chosen_ids.add(pid)
        return chosen

    omrs_req = (
        "pending_lab",
        "lab_lag_21d",
        "transfer_in",
        "missing_baseline",
        "toxicity_switch",
        "low_level_viremia",
        "virologic_failure",
        "note_only",
        "pediatric",
    )
    syn_req = (
        "tb_rifampicin_tail",
        "pending_lab",
        "transfer_in",
        "low_level_viremia",
        "missing_baseline",
        "pediatric",
    )
    return pick_from(openmrs_items, target_omrs, omrs_req) + pick_from(synthea_items, target_syn, syn_req)


def _openelis_preamble_sql() -> list[str]:
    lines = [
        "BEGIN;",
        "SET LOCAL search_path TO clinlims, public;",
        "DO $sbx_init$",
        "DECLARE",
        "  v_sec_id numeric(10,0);",
        "  v_tos_id numeric(10,0);",
        "  v_loc_id numeric(10,0);",
        "  v_test_id numeric(10,0);",
        "BEGIN",
        "  SELECT id INTO v_sec_id FROM clinlims.test_section ORDER BY id LIMIT 1;",
    ]
    for loinc, (guid, _name, _sec, _uom, _st) in OPENELIS_STOCK_TEST_BY_LOINC.items():
        if loinc in ("25836-8", "2160-0"):
            continue
        lines.append(
            f"  UPDATE clinlims.test SET loinc = {pg_str(loinc)}, lastupdated = GREATEST(COALESCE(lastupdated, timestamp '2026-01-01'), timestamp '2026-01-01') "
            f"WHERE guid = {pg_str(guid)} AND NULLIF(btrim(loinc), '') IS NULL;"
        )
    for loinc, name, sample_key, guid in OPENELIS_EXTRA_TESTS:
        lines.extend(
            [
                f"  IF NOT EXISTS (SELECT 1 FROM clinlims.test WHERE guid = {pg_str(guid)}) THEN",
                "    v_loc_id := nextval('clinlims.localization_seq');",
                f"    INSERT INTO clinlims.localization (id, description, lastupdated) VALUES (v_loc_id, {pg_str(name)}, now());",
                f"    INSERT INTO clinlims.localization_value (id, localization_id, locale, value, last_updated) VALUES (nextval('clinlims.localization_value_seq'), v_loc_id, 'en', {pg_str(name)}, now());",
                "    v_test_id := nextval('clinlims.test_seq');",
                f"    INSERT INTO clinlims.test (id, description, loinc, reporting_description, is_active, is_reportable, lastupdated, test_section_id, name, orderable, guid, name_localization_id, reporting_name_localization_id) "
                f"VALUES (v_test_id, {pg_str(name)}, {pg_str(loinc)}, {pg_str(name)}, 'Y', 'Y', now(), v_sec_id, {pg_str(name)}, true, {pg_str(guid)}, v_loc_id, v_loc_id);",
                f"    SELECT id INTO v_tos_id FROM clinlims.type_of_sample WHERE display_key = {pg_str(sample_key)} AND is_active = true LIMIT 1;",
                "    IF v_tos_id IS NOT NULL THEN",
                "      INSERT INTO clinlims.sampletype_test (id, sample_type_id, test_id, is_panel) VALUES (nextval('clinlims.sample_type_test_seq'), v_tos_id, v_test_id, false);",
                "    END IF;",
                "  END IF;",
            ]
        )
    lines.extend(["END $sbx_init$;", ""])
    return lines


def _prescription_fields(res: dict, resolver: OpenMRSConceptResolver) -> dict:
    """Map a single recorded regimen through the target dictionary, without inferring a schedule."""
    def concept(cc):
        resolved, _ = resolver.resolve(cc)
        return resolved.concept_id if resolved else None

    def unit(quantity):
        return concept({"coding": [quantity]}) if quantity.get("code") else None

    instructions = res.get("dosageInstruction") or []
    instruction = instructions[0] if len(instructions) == 1 else {}
    timing = instruction.get("timing") or {}
    bounds = (timing.get("repeat") or {}).get("boundsDuration") or {}
    rates = instruction.get("doseAndRate") or []
    dose = (rates[0].get("doseQuantity") or {}) if len(rates) == 1 else {}
    dispense = res.get("dispenseRequest") or {}
    quantity = dispense.get("quantity") or {}
    fields = {
        "dose": dose.get("value"),
        "dose_units": unit(dose),
        "route": concept(instruction.get("route")),
        "frequency": resolver.frequencies.get(concept(timing.get("code"))),
        "quantity": quantity.get("value"),
        "quantity_units": unit(quantity),
        "num_refills": dispense.get("numberOfRepeatsAllowed"),
    }
    if bounds.get("system") == "http://unitsofmeasure.org" and bounds.get("code") == "d":
        days = resolver.resolve_ciel("1072")
        if days and isinstance(bounds.get("value"), int):
            fields.update(duration=bounds["value"], duration_units=days.concept_id)
    if all(fields[k] is not None for k in ("dose", "dose_units", "route", "frequency")):
        fields["dosing_type"] = "org.openmrs.SimpleDosingInstructions"
    return {k: v for k, v in fields.items() if v is not None}


def project_corpus(
    inputs: list[PatientInput],
    resolver: OpenMRSConceptResolver,
    output_dir: Path,
    *,
    shr_base_url: str = "http://shr-hapi:8080/fhir",
    source_release: str = "datasets-v0.2.0",
    overlay: bool = False,
    overlay_offset: int = 0,
) -> dict[str, Any]:
    """Project selected patient inputs into OpenMRS SQL, OpenELIS SQL, SHR NDJSON, manifest & HTML."""
    output_dir.mkdir(parents=True, exist_ok=True)
    omrs_sql_path = output_dir / "openmrs-sandbox.sql"
    oe_sql_path = output_dir / "openelis-sandbox.sql"
    shr_ndjson_path = output_dir / "shr-transactions.ndjson"
    manifest_path = output_dir / "corpus-manifest.json"
    html_path = output_dir / "sandbox.html"

    if overlay_offset < 0 or (overlay_offset and not overlay):
        raise ValueError("A nonnegative overlay offset requires --overlay")
    next_visit_id = OVERLAY_VISIT_ID_START + overlay_offset if overlay else VISIT_ID_START
    next_enc_id = OVERLAY_ENCOUNTER_ID_START + overlay_offset if overlay else ENCOUNTER_ID_START
    next_enc_prov_id = OVERLAY_ENCOUNTER_PROVIDER_ID_START + overlay_offset if overlay else ENCOUNTER_PROVIDER_ID_START
    next_obs_id = OVERLAY_OBS_ID_START + overlay_offset if overlay else OBS_ID_START
    next_order_id = OVERLAY_ORDER_ID_START + overlay_offset if overlay else ORDER_ID_START
    next_cond_id = OVERLAY_CONDITION_ID_START + overlay_offset if overlay else CONDITION_ID_START
    next_allergy_id = OVERLAY_ALLERGY_ID_START + overlay_offset if overlay else ALLERGY_ID_START
    oe_sample_seq = OVERLAY_OE_SAMPLE_SEQ_START + overlay_offset if overlay else 1

    # Shared SHR resources deduplicated across patients
    shared_resources: dict[str, dict[str, Any]] = {
        f"Organization/{OUTSIDE_CCC_ORG_ID}": {
            "resourceType": "Organization",
            "id": OUTSIDE_CCC_ORG_ID,
            "active": True,
            "name": OUTSIDE_CCC_ORG_NAME,
        }
    }
    patient_records_meta: list[dict[str, Any]] = []
    totals = {
        "patients": 0,
        "openmrs_patients": 0,
        "synthea_patients": 0,
        "encounters": 0,
        "notes": 0,
        "returned_labs": 0,
        "unreturned_labs": 0,
        "pending_tasks": 0,
        "transfer_outside_labs": 0,
        "missing_baseline_facts": 0,
        "openelis_samples": 0,
        "openelis_electronic_orders": 0,
        "shr_resources": 0,
        "drug_orders": 0,
        "conditions": 0,
        "allergies": 0,
    }

    projected_omrs_pids: list[int] = []
    for p in inputs:
        pat_res = next(e["resource"] for e in p.bundle["entry"] if e["resource"]["resourceType"] == "Patient")
        _, omrs_pid, _, _ = _extract_patient_identity(str(p.manifest["patient_id"]), pat_res)
        projected_omrs_pids.append(omrs_pid)

    with (
        omrs_sql_path.open("w", encoding="utf-8") as omrs_fh,
        oe_sql_path.open("w", encoding="utf-8") as oe_fh,
        shr_ndjson_path.open("w", encoding="utf-8") as shr_fh,
    ):
        # OpenMRS header + scoped cleanup for only the projected patients
        omrs_fh.write("SET NAMES utf8mb4;\nSET autocommit=0;\nSET FOREIGN_KEY_CHECKS=0;\nSET UNIQUE_CHECKS=0;\n")
        if projected_omrs_pids:
            for chunk_start in range(0, len(projected_omrs_pids), 500):
                id_csv = ",".join(str(x) for x in projected_omrs_pids[chunk_start : chunk_start + 500])
                omrs_fh.write(f"DELETE ar FROM allergy_reaction ar JOIN allergy a ON a.allergy_id = ar.allergy_id WHERE a.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM allergy WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM encounter_diagnosis WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM conditions WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE r FROM obs_reference_range r JOIN obs o ON o.obs_id = r.obs_id WHERE o.person_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE fdr FROM fhir_diagnostic_report_results fdr JOIN obs o ON o.obs_id = fdr.obs_id WHERE o.person_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE fds FROM fhir_diagnostic_report_service_request fds JOIN orders o ON o.order_id = fds.order_id WHERE o.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM fhir_diagnostic_report WHERE subject_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM note WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE cp FROM concept_proposal cp JOIN obs o ON o.obs_id = cp.obs_id WHERE o.person_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM obs WHERE person_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM medication_dispense WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE d FROM drug_order d JOIN orders o ON o.order_id = d.order_id WHERE o.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE t FROM test_order t JOIN orders o ON o.order_id = t.order_id WHERE o.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE r FROM referral_order r JOIN orders o ON o.order_id = r.order_id WHERE o.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE oa FROM order_attribute oa JOIN orders o ON o.order_id = oa.order_id WHERE o.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM orders WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM order_group WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE ep FROM encounter_provider ep JOIN encounter e ON e.encounter_id = ep.encounter_id WHERE e.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE ps FROM patient_state ps JOIN encounter e ON e.encounter_id = ps.encounter_id WHERE e.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE fm FROM patient_appointment_fulfilling_encounter_map fm JOIN encounter e ON e.encounter_id = fm.fulfilling_encounter_id WHERE e.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM encounter WHERE patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE va FROM visit_attribute va JOIN visit v ON v.visit_id = va.visit_id WHERE v.patient_id IN ({id_csv});\n")
                omrs_fh.write(f"DELETE FROM visit WHERE patient_id IN ({id_csv});\n")
        omrs_fh.write("\n")

        # OpenELIS header + test catalog preparation
        for line in _openelis_preamble_sql():
            oe_fh.write(line + "\n")

        # Reserve line 1 of shr-transactions.ndjson after loop via separate shared list
        patient_shr_lines: list[str] = []

        for p in inputs:
            dataset_id = str(p.manifest["patient_id"])
            bundle = p.bundle
            manifest = p.manifest
            entries = bundle.get("entry") or []

            baseline_bundle = (
                json.loads(p.baseline_bundle_path.read_text(encoding="utf-8"))
                if p.baseline_bundle_path
                else None
            )
            baseline_pat_res = (
                next(
                    (
                        e["resource"]
                        for e in (baseline_bundle.get("entry") or [])
                        if (e.get("resource") or {}).get("resourceType") == "Patient"
                    ),
                    None,
                )
                if baseline_bundle
                else None
            )

            pat_res = next(e["resource"] for e in entries if e["resource"]["resourceType"] == "Patient")
            pat_uuid, omrs_pid, chart_number, display_name = _extract_patient_identity(
                dataset_id, pat_res, baseline_pat_res
            )
            gender = str(pat_res.get("gender") or "unknown").lower()
            omrs_gender = "M" if gender == "male" else ("F" if gender == "female" else "U")
            birth_date = to_mysql_date(pat_res.get("birthDate"))
            death_raw = pat_res.get("deceasedDateTime")
            dead = 1 if (pat_res.get("deceasedBoolean") is True or death_raw) else 0
            death_date = to_mysql_dt(death_raw) if death_raw else None

            # Recover outside transfer-in baseline observations (SHR only!)
            transfer_obs_raw = _recover_transfer_outside_obs(
                manifest,
                baseline_bundle,
                f"Patient/{pat_res['id']}",
                f"Organization/{OUTSIDE_CCC_ORG_ID}",
            )

            # Build reference rewrite map: every resource gets a stable 36-char RFC 4122 UUID
            ref_map: dict[str, str] = {f"Patient/{pat_res['id']}": f"Patient/{pat_uuid}"}
            res_uuid_map: dict[tuple[str, str], str] = {("Patient", str(pat_res["id"])): pat_uuid}
            for entry in entries:
                res = entry.get("resource") or {}
                rt = str(res.get("resourceType") or "")
                oid = str(res.get("id") or "")
                if not rt or not oid or rt == "Patient":
                    continue
                new_uuid = None
                if rt == "Practitioner":
                    for ident in res.get("identifier") or []:
                        if ident.get("system") == PROVIDER_UUID_SYSTEM and is_uuid(str(ident.get("value") or "")):
                            new_uuid = str(ident["value"]).lower()
                            break
                if new_uuid is None:
                    new_uuid = oid.lower() if is_uuid(oid) else deterministic_uuid(
                        rt if rt in ("Practitioner", "Organization") else f"{dataset_id}:{rt}",
                        oid,
                    )
                ref_map[f"{rt}/{oid}"] = f"{rt}/{new_uuid}"
                res_uuid_map[(rt, oid)] = new_uuid

            for t_obs in transfer_obs_raw:
                oid = str(t_obs["id"])
                new_uuid = deterministic_uuid(f"{dataset_id}:Observation", f"transfer-outside:{oid}")
                ref_map[f"Observation/{oid}"] = f"Observation/{new_uuid}"
                res_uuid_map[("Observation", oid)] = new_uuid

            # Compute encounter cutoff for returned vs unreturned delayed-release labs
            enc_ends: list[datetime] = []
            for entry in entries:
                res = entry.get("resource") or {}
                if res.get("resourceType") == "Encounter":
                    period = res.get("period") or {}
                    dt_obj = parse_fhir_timestamp(period.get("end") or period.get("start"))
                    if dt_obj is not None:
                        enc_ends.append(dt_obj)
            latest_enc_end = max(enc_ends) if enc_ends else None

            # Update/insert OpenMRS person + patient + identifier
            names = pat_res.get("name") or []
            given_list = [str(g).strip() for g in ((names[0].get("given") or []) if names else []) if str(g).strip()]
            given_name = given_list[0] if given_list else "Patient"
            middle_name = given_list[1] if len(given_list) > 1 else None
            family_name = (str(names[0].get("family") or "").strip() if names else "") or dataset_id
            if p.cohort == "synthea":
                omrs_fh.write(
                    f"INSERT IGNORE INTO person (person_id, gender, birthdate, birthdate_estimated, dead, death_date, creator, date_created, voided, uuid) "
                    f"VALUES ({omrs_pid}, {sql_str(omrs_gender)}, {sql_str(birth_date)}, 0, {dead}, {sql_str(death_date)}, 1, '2025-01-01 00:00:00', 0, {sql_str(pat_uuid)});\n"
                )
                omrs_fh.write(
                    f"INSERT IGNORE INTO person_name (preferred, person_id, given_name, middle_name, family_name, creator, date_created, voided, uuid) "
                    f"VALUES (1, {omrs_pid}, {sql_str(given_name, max_len=50)}, {sql_str(middle_name, max_len=50)}, {sql_str(family_name, max_len=50)}, 1, '2025-01-01 00:00:00', 0, {sql_str(deterministic_uuid('PersonName', dataset_id))});\n"
                )
                omrs_fh.write(
                    f"INSERT IGNORE INTO patient (patient_id, creator, date_created, voided, allergy_status) "
                    f"VALUES ({omrs_pid}, 1, '2025-01-01 00:00:00', 0, 'Unknown');\n"
                )
                omrs_fh.write(
                    f"INSERT IGNORE INTO patient_identifier (patient_id, identifier, identifier_type, preferred, location_id, creator, date_created, voided, uuid) "
                    f"VALUES ({omrs_pid}, {sql_str(chart_number, max_len=50)}, 2, 1, 5, 1, '2025-01-01 00:00:00', 0, {sql_str(deterministic_uuid('PatientIdentifier', dataset_id))});\n"
                )
            else:
                omrs_fh.write(
                    f"UPDATE person SET gender={sql_str(omrs_gender)}, birthdate={sql_str(birth_date)}, dead={dead}, death_date={sql_str(death_date)}, uuid={sql_str(pat_uuid)} WHERE person_id={omrs_pid};\n"
                )
                omrs_fh.write(
                    f"UPDATE person_name SET given_name={sql_str(given_name, max_len=50)}, middle_name={sql_str(middle_name, max_len=50)}, family_name={sql_str(family_name, max_len=50)}, preferred=1 WHERE person_id={omrs_pid} AND voided=0 LIMIT 1;\n"
                )
                omrs_fh.write(
                    f"UPDATE patient_identifier SET preferred=1 WHERE patient_id={omrs_pid} AND voided=0 LIMIT 1;\n"
                )

            # Upsert OpenELIS person & patient (and clear prior overlay rows when --overlay is set)
            oe_overlay_cleanup = ""
            if overlay:
                oe_overlay_cleanup = (
                    "SELECT array_agg(samp_id) INTO v_sids FROM clinlims.sample_human WHERE patient_id = v_pid; "
                    "DELETE FROM clinlims.electronic_order WHERE patient_id = v_pid; "
                    "IF v_sids IS NOT NULL THEN "
                    "DELETE FROM clinlims.result WHERE analysis_id IN ("
                    "SELECT a.id FROM clinlims.analysis a JOIN clinlims.sample_item si ON si.id = a.sampitem_id WHERE si.samp_id = ANY(v_sids)); "
                    "DELETE FROM clinlims.analysis WHERE sampitem_id IN (SELECT id FROM clinlims.sample_item WHERE samp_id = ANY(v_sids)); "
                    "DELETE FROM clinlims.sample_item WHERE samp_id = ANY(v_sids); "
                    "DELETE FROM clinlims.sample_human WHERE patient_id = v_pid AND samp_id = ANY(v_sids); "
                    "DELETE FROM clinlims.sample WHERE id = ANY(v_sids) AND accession_number LIKE 'SBX%' "
                    "AND NOT EXISTS (SELECT 1 FROM clinlims.sample_human sh WHERE sh.samp_id = clinlims.sample.id); "
                    "END IF; "
                )
            oe_fh.write(
                f"DO $pt_{omrs_pid}$ DECLARE v_pid numeric(10,0); v_per_id numeric(10,0); v_sids numeric(10,0)[]; BEGIN "
                f"SELECT id INTO v_pid FROM clinlims.patient WHERE fhir_uuid = {pg_str(pat_uuid)}::uuid; "
                f"IF v_pid IS NULL THEN "
                f"v_per_id := nextval('clinlims.person_seq'); "
                f"INSERT INTO clinlims.person (id, first_name, last_name, lastupdated) VALUES (v_per_id, {pg_str(given_name, max_len=255)}, {pg_str(family_name, max_len=255)}, timestamp '2026-01-01 00:00:00'); "
                f"v_pid := nextval('clinlims.patient_seq'); "
                f"INSERT INTO clinlims.patient (id, fhir_uuid, person_id, gender, birth_date, external_id, lastupdated) VALUES (v_pid, {pg_str(pat_uuid)}::uuid, v_per_id, {pg_str(omrs_gender)}, {pg_str(to_pg_ts(birth_date, '1990-01-01 00:00:00'))}::timestamp, {pg_str(chart_number, max_len=255)}, timestamp '2026-01-01 00:00:00'); "
                f"ELSE "
                f"UPDATE clinlims.patient SET gender = {pg_str(omrs_gender)}, birth_date = {pg_str(to_pg_ts(birth_date, '1990-01-01 00:00:00'))}::timestamp, external_id = {pg_str(chart_number, max_len=255)}, lastupdated = timestamp '2026-01-01 00:00:00' WHERE id = v_pid; "
                f"UPDATE clinlims.person SET first_name = {pg_str(given_name, max_len=255)}, last_name = {pg_str(family_name, max_len=255)}, lastupdated = timestamp '2026-01-01 00:00:00' WHERE id = (SELECT person_id FROM clinlims.patient WHERE id = v_pid); "
                f"{oe_overlay_cleanup}"
                f"END IF; END $pt_{omrs_pid}$;\n"
            )

            # Pass 1: Encounters -> OpenMRS visit + encounter + encounter_provider
            enc_int_by_uuid: dict[str, int] = {}
            enc_dt_by_uuid: dict[str, str] = {}
            fallback_enc_id: int | None = None
            fallback_enc_dt = "2025-01-01 09:00:00"

            # A visit can span several encounters. Never infer membership from the date.
            visits = {}
            encounters = []
            for entry in entries:
                res = entry.get("resource") or {}
                if res.get("resourceType") != "Encounter":
                    continue
                enc_uuid = res_uuid_map[("Encounter", str(res["id"]))]
                period = res.get("period") or {}
                start_dt = to_mysql_dt(period.get("start"))
                end_dt = to_mysql_dt(period.get("end"), fallback=start_dt)
                parent = (res.get("partOf") or {}).get("identifier") or {}
                key = enc_uuid
                if parent.get("system") == f"{OPENMRS_BASE_URI}/sid/openmrs-visit" and parent.get("value"):
                    key = f"{pat_uuid}:{parent['value']}"
                lo, hi = visits.get(key, (start_dt, end_dt))
                visits[key] = min(lo, start_dt), max(hi, end_dt)
                name = (res.get("type") or [{}])[0].get("text")
                encounters.append((key, enc_uuid, start_dt, resolver.encounter_types.get(name, 2)))

            visit_ids = {}
            for key, (start_dt, end_dt) in visits.items():
                vid = next_visit_id
                next_visit_id += 1
                visit_ids[key] = vid
                omrs_fh.write(
                    f"INSERT INTO visit (visit_id, patient_id, visit_type_id, date_started, date_stopped, location_id, creator, date_created, voided, uuid) "
                    f"VALUES ({vid}, {omrs_pid}, 1, {sql_str(start_dt)}, {sql_str(end_dt)}, 5, 1, {sql_str(safe_audit_dt(start_dt))}, 0, {sql_str(deterministic_uuid('Visit', key))});\n"
                )

            for key, enc_uuid, start_dt, encounter_type in encounters:
                vid = visit_ids[key]
                eid = next_enc_id
                next_enc_id += 1
                epid = next_enc_prov_id
                next_enc_prov_id += 1
                enc_int_by_uuid[enc_uuid] = eid
                enc_dt_by_uuid[enc_uuid] = start_dt
                if fallback_enc_id is None or start_dt >= fallback_enc_dt:
                    fallback_enc_id = eid
                    fallback_enc_dt = start_dt
                omrs_fh.write(
                    f"INSERT INTO encounter (encounter_id, encounter_type, patient_id, location_id, encounter_datetime, creator, date_created, voided, visit_id, uuid) "
                    f"VALUES ({eid}, {encounter_type}, {omrs_pid}, 5, {sql_str(start_dt)}, 1, {sql_str(safe_audit_dt(start_dt))}, 0, {vid}, {sql_str(enc_uuid)});\n"
                )
                omrs_fh.write(
                    f"INSERT INTO encounter_provider (encounter_provider_id, encounter_id, provider_id, encounter_role_id, creator, date_created, voided, uuid) "
                    f"VALUES ({epid}, {eid}, 1, 2, 1, {sql_str(safe_audit_dt(start_dt))}, 0, {sql_str(deterministic_uuid('EncounterProvider', enc_uuid))});\n"
                )
                totals["encounters"] += 1

            # Guarantee at least one encounter if a patient has orders/notes
            if fallback_enc_id is None:
                vid = next_visit_id
                next_visit_id += 1
                fallback_enc_id = next_enc_id
                next_enc_id += 1
                enc_uuid = deterministic_uuid("Encounter", f"synthetic-intake:{dataset_id}")
                omrs_fh.write(
                    f"INSERT INTO visit (visit_id, patient_id, visit_type_id, date_started, date_stopped, location_id, creator, date_created, voided, uuid) "
                    f"VALUES ({vid}, {omrs_pid}, 1, {sql_str(fallback_enc_dt)}, {sql_str(fallback_enc_dt)}, 5, 1, {sql_str(fallback_enc_dt)}, 0, {sql_str(deterministic_uuid('Visit', enc_uuid))});\n"
                )
                omrs_fh.write(
                    f"INSERT INTO encounter (encounter_id, encounter_type, patient_id, location_id, encounter_datetime, creator, date_created, voided, visit_id, uuid) "
                    f"VALUES ({fallback_enc_id}, 2, {omrs_pid}, 5, {sql_str(fallback_enc_dt)}, 1, {sql_str(fallback_enc_dt)}, 0, {vid}, {sql_str(enc_uuid)});\n"
                )

            def resolve_enc_id(raw_ref: str | None) -> int:
                if raw_ref and raw_ref in ref_map:
                    euuid = ref_map[raw_ref].split("/", 1)[1]
                    if euuid in enc_int_by_uuid:
                        return enc_int_by_uuid[euuid]
                return fallback_enc_id  # type: ignore[return-value]

            returned_lab_uuids: list[str] = []
            unreturned_lab_uuids: list[str] = []
            pending_task_uuids: list[str] = []
            note_obs_uuids: list[str] = []
            transfer_outside_uuids: list[str] = []
            shr_entries: list[dict[str, Any]] = []

            # Collect ServiceRequest map for pending Task pairing
            srv_by_uuid: dict[str, dict[str, Any]] = {}

            # Pass 2: Clinical resources -> OpenMRS + OpenELIS + SHR
            for entry in entries:
                res = entry.get("resource") or {}
                rt = str(res.get("resourceType") or "")
                oid = str(res.get("id") or "")
                if not rt or not oid:
                    continue

                if rt in ("Practitioner", "Organization"):
                    new_uuid = res_uuid_map[(rt, oid)]
                    rewritten = _rewrite_references(copy.deepcopy(res), ref_map)
                    rewritten["id"] = new_uuid
                    shared_resources.setdefault(f"{rt}/{new_uuid}", rewritten)
                    continue

                new_uuid = res_uuid_map[(rt, oid)]
                rewritten = _rewrite_references(copy.deepcopy(res), ref_map)
                rewritten["id"] = new_uuid
                if rt in ("Patient", "Task", "ServiceRequest"):
                    rewritten.setdefault("identifier", []).append(
                        {"system": SANDBOX_DATASET_ID_SYSTEM, "value": oid}
                    )
                shr_entries.append(
                    {
                        "fullUrl": f"{shr_base_url.rstrip('/')}/{rt}/{new_uuid}",
                        "resource": rewritten,
                        "request": {"method": "PUT", "url": f"{rt}/{new_uuid}"},
                    }
                )
                totals["shr_resources"] += 1

                if rt == "DocumentReference":
                    b64 = ((res.get("content") or [{}])[0].get("attachment") or {}).get("data") or ""
                    raw_note_text = base64.b64decode(b64).decode("utf-8", errors="replace") if b64 else ""
                    note_text = _clean_plain_note_text(raw_note_text) if raw_note_text else ""
                    if note_text:
                        enc_refs = ((res.get("context") or {}).get("encounter") or [])
                        eid = resolve_enc_id(enc_refs[0].get("reference") if enc_refs else None)
                        obs_dt = to_mysql_dt(res.get("date"), fallback=fallback_enc_dt)
                        obs_id = next_obs_id
                        next_obs_id += 1
                        omrs_fh.write(
                            f"INSERT INTO obs (obs_id, person_id, concept_id, encounter_id, obs_datetime, location_id, value_text, creator, date_created, voided, uuid, status) "
                            f"VALUES ({obs_id}, {omrs_pid}, {resolver.visit_note_concept_id}, {eid}, {sql_str(obs_dt)}, 5, {sql_str(note_text)}, 1, {sql_str(safe_audit_dt(obs_dt))}, 0, {sql_str(new_uuid)}, 'FINAL');\n"
                        )
                        note_obs_uuids.append(new_uuid)
                        totals["notes"] += 1

                elif rt == "Observation":
                    is_lab = _is_lab_observation(res)
                    eid = resolve_enc_id((res.get("encounter") or {}).get("reference"))
                    eff_raw = res.get("effectiveDateTime")
                    obs_dt = to_mysql_dt(eff_raw, fallback=fallback_enc_dt)

                    if is_lab:
                        issued_raw = res.get("issued")
                        issued_dt_obj = parse_fhir_timestamp(issued_raw)
                        is_unreturned = bool(
                            issued_dt_obj is not None and latest_enc_end is not None and issued_dt_obj > latest_enc_end
                        )
                        released_ts = to_pg_ts(issued_raw, fallback=obs_dt)
                        draw_ts = to_pg_ts(eff_raw, fallback=obs_dt)
                        test_guid, sample_key = _extract_openelis_test_meta(res.get("code"))
                        acc_no = f"SBX{oe_sample_seq:09d}"
                        oe_sample_seq += 1
                        sample_uuid = deterministic_uuid("OpenELISSample", new_uuid)
                        spec_uuid = deterministic_uuid("OpenELISSpecimen", new_uuid)
                        anal_uuid = deterministic_uuid("OpenELISAnalysis", new_uuid)

                        vq = res.get("valueQuantity") or {}
                        vcc = res.get("valueCodeableConcept") or {}
                        if vq.get("value") is not None:
                            res_type = "N"
                            res_val = str(vq["value"])
                        elif vcc.get("text") or (vcc.get("coding") or []):
                            res_type = "R"
                            res_val = str(vcc.get("text") or (vcc.get("coding") or [{}])[0].get("display") or "")
                        else:
                            res_type = "R"
                            res_val = str(res.get("valueString") or "Pending")

                        oe_fh.write(
                            f"DO $lab_{omrs_pid}_{oe_sample_seq}$ DECLARE v_pid numeric(10,0); v_tid numeric(10,0); v_sec numeric(10,0); "
                            f"v_tos numeric(10,0); v_sid numeric(10,0); v_siid numeric(10,0); v_aid numeric(10,0); v_rid numeric(10,0); BEGIN "
                            f"SELECT id INTO STRICT v_pid FROM clinlims.patient WHERE fhir_uuid = {pg_str(pat_uuid)}::uuid; "
                            f"SELECT id, test_section_id INTO STRICT v_tid, v_sec FROM clinlims.test WHERE guid = {pg_str(test_guid)} LIMIT 1; "
                            f"SELECT id INTO v_tos FROM clinlims.type_of_sample WHERE display_key = {pg_str(sample_key)} AND is_active = true LIMIT 1; "
                            f"IF v_tos IS NULL THEN SELECT id INTO STRICT v_tos FROM clinlims.type_of_sample WHERE display_key = 'sample.type.Sang' LIMIT 1; END IF; "
                            f"SELECT id INTO v_sid FROM clinlims.sample WHERE accession_number = {pg_str(acc_no)}; "
                            f"IF v_sid IS NULL THEN "
                            f"v_sid := nextval('clinlims.sample_seq'); "
                            f"INSERT INTO clinlims.sample (id, fhir_uuid, accession_number, domain, next_item_sequence, revision, entered_date, received_date, collection_date, status, released_date, sys_user_id, lastupdated, status_id) "
                            f"VALUES (v_sid, {pg_str(sample_uuid)}::uuid, {pg_str(acc_no)}, 'H', 2, 0, {pg_str(draw_ts)}::timestamp, {pg_str(draw_ts)}::timestamp, {pg_str(draw_ts)}::timestamp, '3', {pg_str(released_ts)}::timestamp, 1, {pg_str(released_ts)}::timestamp, 3); "
                            f"INSERT INTO clinlims.sample_human (id, samp_id, patient_id, lastupdated) VALUES (nextval('clinlims.sample_human_seq'), v_sid, v_pid, {pg_str(released_ts)}::timestamp); "
                            f"v_siid := nextval('clinlims.sample_item_seq'); "
                            f"INSERT INTO clinlims.sample_item (id, fhir_uuid, sort_order, samp_id, typeosamp_id, quantity, lastupdated, collection_date, received_date, status_id, collector) "
                            f"VALUES (v_siid, {pg_str(spec_uuid)}::uuid, 1, v_sid, v_tos, 1, {pg_str(released_ts)}::timestamp, {pg_str(draw_ts)}::timestamp, {pg_str(draw_ts)}::timestamp, 20, 'Sandbox Projector'); "
                            f"v_aid := nextval('clinlims.analysis_seq'); "
                            f"INSERT INTO clinlims.analysis (id, fhir_uuid, sampitem_id, test_sect_id, test_id, revision, status, started_date, completed_date, released_date, is_reportable, analysis_type, lastupdated, status_id, entry_date, referred_out, type_of_sample_name, corrected) "
                            f"VALUES (v_aid, {pg_str(anal_uuid)}::uuid, v_siid, v_sec, v_tid, 0, '6', {pg_str(draw_ts)}::timestamp, {pg_str(released_ts)}::timestamp, {pg_str(released_ts)}::timestamp, 'Y', 'NORMAL', {pg_str(released_ts)}::timestamp, 6, {pg_str(draw_ts)}::timestamp, false, 'Whole Blood', false); "
                            f"v_rid := nextval('clinlims.result_seq'); "
                            f"INSERT INTO clinlims.result (id, fhir_uuid, analysis_id, sort_order, is_reportable, result_type, value, lastupdated, significant_digits, \"grouping\") "
                            f"VALUES (v_rid, {pg_str(new_uuid)}::uuid, v_aid, 1, 'Y', {pg_str(res_type)}, {pg_str(res_val, max_len=200)}, {pg_str(released_ts)}::timestamp, 0, 0); "
                            f"END IF; END $lab_{omrs_pid}_{oe_sample_seq}$;\n"
                        )
                        totals["openelis_samples"] += 1

                        if is_unreturned:
                            # Hold result out of OpenMRS; emit an open test_order instead.
                            ord_id = next_order_id
                            next_order_id += 1
                            rc, _ = resolver.resolve(res.get("code"))
                            cid = rc.concept_id if rc else resolver.other_concept_id
                            ord_uuid = deterministic_uuid("UnreturnedOrder", new_uuid)
                            omrs_fh.write(
                                f"INSERT INTO orders (order_id, order_type_id, concept_id, orderer, encounter_id, date_activated, creator, date_created, voided, patient_id, accession_number, uuid, urgency, order_number, order_action, care_setting, fulfiller_status) "
                                f"VALUES ({ord_id}, 3, {cid}, 1, {eid}, {sql_str(obs_dt)}, 1, {sql_str(safe_audit_dt(obs_dt))}, 0, {omrs_pid}, {sql_str(acc_no)}, {sql_str(ord_uuid)}, 'ROUTINE', {sql_str(f'SBX-ORD-{ord_id}')}, 'NEW', 1, 'IN_PROGRESS');\n"
                            )
                            omrs_fh.write(
                                f"INSERT INTO test_order (order_id, clinical_history) VALUES ({ord_id}, {sql_str('Delayed lab result pending release in OpenELIS')});\n"
                            )
                            unreturned_lab_uuids.append(new_uuid)
                            totals["unreturned_labs"] += 1
                        else:
                            # Returned lab -> insert into OpenMRS obs
                            rc, _ = resolver.resolve(res.get("code"))
                            cid = rc.concept_id if rc else resolver.other_concept_id
                            obs_id = next_obs_id
                            next_obs_id += 1
                            val_num = "NULL"
                            val_coded = "NULL"
                            val_text = "NULL"
                            if vq.get("value") is not None and rc and rc.datatype_id == 1:
                                val_num = sql_num(vq["value"])
                            elif vcc and rc and rc.datatype_id == 2:
                                vrc, _ = resolver.resolve(vcc)
                                if vrc:
                                    val_coded = str(vrc.concept_id)
                                else:
                                    val_text = sql_str(res_val)
                            else:
                                if vq.get("value") is not None and (rc is None or rc.datatype_id in (1, 0)):
                                    val_num = sql_num(vq["value"])
                                else:
                                    val_text = sql_str(res_val)
                            omrs_fh.write(
                                f"INSERT INTO obs (obs_id, person_id, concept_id, encounter_id, obs_datetime, location_id, accession_number, value_coded, value_numeric, value_text, creator, date_created, voided, uuid, status) "
                                f"VALUES ({obs_id}, {omrs_pid}, {cid}, {eid}, {sql_str(obs_dt)}, 5, {sql_str(acc_no)}, {val_coded}, {val_num}, {val_text}, 1, {sql_str(safe_audit_dt(obs_dt))}, 0, {sql_str(new_uuid)}, 'FINAL');\n"
                            )
                            returned_lab_uuids.append(new_uuid)
                            totals["returned_labs"] += 1
                    elif res.get("component"):
                        # Split Blood Pressure components into systolic (5085) and diastolic (5086) obs rows
                        for idx, comp in enumerate(res.get("component") or []):
                            rc, _ = resolver.resolve(comp.get("code"))
                            vq = comp.get("valueQuantity") or {}
                            if rc and vq.get("value") is not None:
                                obs_id = next_obs_id
                                next_obs_id += 1
                                cuuid = deterministic_uuid("BPComponent", f"{new_uuid}:{idx}")
                                omrs_fh.write(
                                    f"INSERT INTO obs (obs_id, person_id, concept_id, encounter_id, obs_datetime, location_id, value_numeric, creator, date_created, voided, uuid, status) "
                                    f"VALUES ({obs_id}, {omrs_pid}, {rc.concept_id}, {eid}, {sql_str(obs_dt)}, 5, {sql_num(vq['value'])}, 1, {sql_str(safe_audit_dt(obs_dt))}, 0, {sql_str(cuuid)}, 'FINAL');\n"
                                )
                    else:
                        rc, _ = resolver.resolve(res.get("code"))
                        cid = rc.concept_id if rc else resolver.other_concept_id
                        obs_id = next_obs_id
                        next_obs_id += 1
                        vq = res.get("valueQuantity") or {}
                        vcc = res.get("valueCodeableConcept") or {}
                        val_num = "NULL"
                        val_coded = "NULL"
                        val_text = "NULL"
                        val_dt = "NULL"
                        if vq.get("value") is not None:
                            val_num = sql_num(vq["value"])
                        elif vcc:
                            vrc, _ = resolver.resolve(vcc)
                            if not rc:
                                label = (res.get("code") or {}).get("text") or "Other"
                                val_text = sql_str(f"{label} – {vcc.get('text') or ''}")
                            elif vrc:
                                val_coded = str(vrc.concept_id)
                            else:
                                val_text = sql_str(vcc.get("text") or "")
                        elif isinstance(res.get("valueBoolean"), bool):
                            bval = res["valueBoolean"]
                            bcid = resolver.yes_concept_id if bval else resolver.no_concept_id
                            if bcid is not None:
                                val_coded = str(bcid)
                            else:
                                val_text = sql_str("Yes" if bval else "No")
                        elif res.get("valueDateTime"):
                            val_dt = sql_str(to_mysql_dt(res.get("valueDateTime")))
                        elif res.get("valueString") is not None:
                            val_text = sql_str(res.get("valueString"))
                            if cid == resolver.visit_note_concept_id:
                                note_obs_uuids.append(new_uuid)
                                totals["notes"] += 1
                        omrs_fh.write(
                            f"INSERT INTO obs (obs_id, person_id, concept_id, encounter_id, obs_datetime, location_id, value_coded, value_numeric, value_datetime, value_text, creator, date_created, voided, uuid, status) "
                            f"VALUES ({obs_id}, {omrs_pid}, {cid}, {eid}, {sql_str(obs_dt)}, 5, {val_coded}, {val_num}, {val_dt}, {val_text}, 1, {sql_str(safe_audit_dt(obs_dt))}, 0, {sql_str(new_uuid)}, 'FINAL');\n"
                        )

                elif rt == "Condition":
                    rc, _ = resolver.resolve(res.get("code"))
                    cid_val = str(rc.concept_id) if rc else "NULL"
                    non_coded = "NULL" if rc else sql_str(res.get("code", {}).get("text") or "Condition", max_len=255)
                    clin_codes = (res.get("clinicalStatus") or {}).get("coding") or []
                    status = "INACTIVE" if any(c.get("code") in ("resolved", "inactive", "remission") for c in clin_codes) else "ACTIVE"
                    onset = to_mysql_dt(res.get("onsetDateTime"), fallback=fallback_enc_dt)
                    abatement = to_mysql_dt(res.get("abatementDateTime")) if res.get("abatementDateTime") else None
                    ref = (res.get("encounter") or {}).get("reference")
                    eid = resolve_enc_id(ref) if ref else "NULL"
                    cond_pk = next_cond_id
                    next_cond_id += 1
                    omrs_fh.write(
                        f"INSERT INTO conditions (condition_id, condition_coded, condition_non_coded, clinical_status, onset_date, end_date, date_created, voided, uuid, creator, patient_id, encounter_id) "
                        f"VALUES ({cond_pk}, {cid_val}, {non_coded}, {sql_str(status)}, {sql_str(onset)}, {sql_str(abatement)}, {sql_str(safe_audit_dt(onset))}, 0, {sql_str(new_uuid)}, 1, {omrs_pid}, {eid});\n"
                    )
                    totals["conditions"] += 1

                elif rt == "AllergyIntolerance":
                    rc, _ = resolver.resolve(res.get("code"))
                    coded_allergen = rc.concept_id if rc else resolver.other_concept_id
                    non_coded = sql_str(res.get("code", {}).get("text"), max_len=255) if not rc else "NULL"
                    cats = res.get("category") or []
                    atype = "FOOD" if "food" in cats else ("ENVIRONMENT" if "environment" in cats else "DRUG")
                    recorded = to_mysql_dt(res.get("recordedDate"), fallback=fallback_enc_dt)
                    eid = resolve_enc_id((res.get("encounter") or {}).get("reference"))
                    allergy_pk = next_allergy_id
                    next_allergy_id += 1
                    omrs_fh.write(
                        f"INSERT INTO allergy (allergy_id, patient_id, coded_allergen, non_coded_allergen, allergen_type, creator, date_created, voided, uuid, encounter_id) "
                        f"VALUES ({allergy_pk}, {omrs_pid}, {coded_allergen}, {non_coded}, {sql_str(atype)}, 1, {sql_str(safe_audit_dt(recorded))}, 0, {sql_str(new_uuid)}, {eid});\n"
                    )
                    totals["allergies"] += 1

                elif rt == "MedicationRequest":
                    rc, _ = resolver.resolve(res.get("medicationCodeableConcept"))
                    cid = rc.concept_id if rc else resolver.other_concept_id
                    medication = res.get("medicationCodeableConcept") or {}
                    first_code = (medication.get("coding") or [{}])[0]
                    label = medication.get("text") or first_code.get("display")
                    med_text = str(label or "Medication")
                    drug_inv = resolver.products.get((cid, med_text.strip().lower())) if rc and label else None
                    validity = (res.get("dispenseRequest") or {}).get("validityPeriod") or {}
                    authored = to_mysql_dt(validity.get("start") or res.get("authoredOn"), fallback=fallback_enc_dt)
                    med_status = str(res.get("status") or "").strip().lower()
                    end_raw = validity.get("end")
                    date_stopped_sql = "NULL"
                    auto_expire_sql = "NULL"
                    if med_status in {"stopped", "cancelled", "entered-in-error"}:
                        end_dt = max(authored, to_mysql_dt(end_raw, fallback=authored))
                        date_stopped_sql = sql_str(end_dt)
                    elif end_raw:
                        expiry = to_mysql_dt(end_raw, fallback="")
                        if not expiry or expiry < authored:
                            raise ValueError(f"{dataset_id}: invalid order expiry for {oid}")
                        auto_expire_sql = sql_str(expiry)
                    eid = resolve_enc_id((res.get("encounter") or {}).get("reference"))
                    ord_id = next_order_id
                    next_order_id += 1
                    dosing = ""
                    dosage = res.get("dosageInstruction") or []
                    if dosage and dosage[0].get("text"):
                        dosing = str(dosage[0]["text"])
                    omrs_fh.write(
                        f"INSERT INTO orders (order_id, order_type_id, concept_id, orderer, encounter_id, date_activated, auto_expire_date, date_stopped, creator, date_created, voided, patient_id, uuid, urgency, order_number, order_action, care_setting) "
                        f"VALUES ({ord_id}, 2, {cid}, 1, {eid}, {sql_str(authored)}, {auto_expire_sql}, {date_stopped_sql}, 1, {sql_str(safe_audit_dt(authored))}, 0, {omrs_pid}, {sql_str(new_uuid)}, 'ROUTINE', {sql_str(f'SBX-ORD-{ord_id}')}, 'NEW', 1);\n"
                    )
                    fields = _prescription_fields(res, resolver)
                    columns = "".join(f", {key}" for key in fields)
                    values = "".join(f", {sql_str(v)}" for v in fields.values())
                    omrs_fh.write(
                        f"INSERT INTO drug_order (order_id, drug_inventory_id, dosing_instructions, drug_non_coded{columns}) "
                        f"VALUES ({ord_id}, {sql_num(drug_inv)}, {sql_str(dosing or None)}, {sql_str(None if drug_inv else med_text, max_len=255)}{values});\n"
                    )
                    totals["drug_orders"] += 1

                elif rt == "ServiceRequest":
                    srv_by_uuid[new_uuid] = rewritten
                    rc, _ = resolver.resolve(res.get("code"))
                    cid = rc.concept_id if rc else resolver.other_concept_id
                    authored = to_mysql_dt(res.get("authoredOn"), fallback=fallback_enc_dt)
                    eid = resolve_enc_id((res.get("encounter") or {}).get("reference"))
                    ord_id = next_order_id
                    next_order_id += 1
                    omrs_fh.write(
                        f"INSERT INTO orders (order_id, order_type_id, concept_id, orderer, encounter_id, date_activated, creator, date_created, voided, patient_id, uuid, urgency, order_number, order_action, care_setting, fulfiller_status) "
                        f"VALUES ({ord_id}, 3, {cid}, 1, {eid}, {sql_str(authored)}, 1, {sql_str(safe_audit_dt(authored))}, 0, {omrs_pid}, {sql_str(new_uuid)}, 'ROUTINE', {sql_str(f'SBX-ORD-{ord_id}')}, 'NEW', 1, 'IN_PROGRESS');\n"
                    )
                    omrs_fh.write(
                        f"INSERT INTO test_order (order_id, clinical_history) VALUES ({ord_id}, {sql_str(res.get('code', {}).get('text') or 'Ordered lab')});\n"
                    )

                elif rt == "Task":
                    if str(res.get("status") or "") in ("in-progress", "requested", "ready"):
                        authored_pg = to_pg_ts(res.get("authoredOn"), fallback=fallback_enc_dt)
                        task_json = json.dumps(rewritten, separators=(",", ":"))
                        oe_fh.write(
                            f"DO $eo_{omrs_pid}_{len(pending_task_uuids)}$ DECLARE v_pid numeric(10,0); v_eoid numeric(10,0); BEGIN "
                            f"SELECT id INTO STRICT v_pid FROM clinlims.patient WHERE fhir_uuid = {pg_str(pat_uuid)}::uuid; "
                            f"SELECT id INTO v_eoid FROM clinlims.electronic_order WHERE external_id = {pg_str(new_uuid)}; "
                            f"IF v_eoid IS NULL THEN "
                            f"INSERT INTO clinlims.electronic_order (id, external_id, patient_id, status_id, order_timestamp, data, lastupdated, type, order_priority) "
                            f"VALUES (nextval('clinlims.electronic_order_seq'), {pg_str(new_uuid)}, v_pid, 21, {pg_str(authored_pg)}::timestamp, {pg_str(task_json)}, {pg_str(authored_pg)}::timestamp, 'FHIR', 'ROUTINE'); "
                            f"END IF; END $eo_{omrs_pid}_{len(pending_task_uuids)}$;\n"
                        )
                        pending_task_uuids.append(new_uuid)
                        totals["pending_tasks"] += 1
                        totals["openelis_electronic_orders"] += 1

            # Pass 3: Recovered outside transfer-in baseline labs -> SHR ONLY!
            for t_obs in transfer_obs_raw:
                oid = str(t_obs["id"])
                new_uuid = res_uuid_map[("Observation", oid)]
                rewritten = _rewrite_references(copy.deepcopy(t_obs), ref_map)
                rewritten["id"] = new_uuid
                rewritten["performer"] = [{"reference": f"Organization/{OUTSIDE_CCC_ORG_ID}"}]
                shr_entries.append(
                    {
                        "fullUrl": f"{shr_base_url.rstrip('/')}/Observation/{new_uuid}",
                        "resource": rewritten,
                        "request": {"method": "PUT", "url": f"Observation/{new_uuid}"},
                    }
                )
                transfer_outside_uuids.append(new_uuid)
                totals["transfer_outside_labs"] += 1
                totals["shr_resources"] += 1

            patient_tx_bundle = {
                "resourceType": "Bundle",
                "type": "transaction",
                "entry": shr_entries,
            }
            patient_shr_lines.append(json.dumps(patient_tx_bundle, separators=(",", ":")))

            missing_bl = [
                wf
                for wf in (manifest.get("withheld_facts") or [])
                if wf.get("kind") == "missing_baseline"
            ]
            totals["missing_baseline_facts"] += len(missing_bl)

            tags = _derive_pathway_tags(manifest, bundle, len(unreturned_lab_uuids))
            patient_records_meta.append(
                {
                    "dataset_id": dataset_id,
                    "cohort": p.cohort,
                    "patient_uuid": pat_uuid,
                    "openmrs_patient_id": omrs_pid,
                    "chart_number": chart_number,
                    "display_name": display_name,
                    "gender": gender,
                    "birth_date": birth_date,
                    "pathway_tags": tags,
                    "returned_lab_uuids": returned_lab_uuids,
                    "unreturned_lab_uuids": unreturned_lab_uuids,
                    "pending_task_uuids": pending_task_uuids,
                    "transfer_outside_obs_uuids": transfer_outside_uuids,
                    "note_obs_uuids": note_obs_uuids,
                    "applied_recipes": [
                        {"name": r.get("name"), "mode": r.get("mode"), "summary": r.get("summary")}
                        for r in (manifest.get("applied_recipes") or [])
                    ],
                    "withheld_facts": list(manifest.get("withheld_facts") or []),
                }
            )
            totals["patients"] += 1
            if p.cohort == "openmrs":
                totals["openmrs_patients"] += 1
            else:
                totals["synthea_patients"] += 1

        # Write shared practitioners & organizations bundle as line 1 of shr-transactions.ndjson
        shared_bundle = {
            "resourceType": "Bundle",
            "type": "transaction",
            "entry": [
                {
                    "fullUrl": f"{shr_base_url.rstrip('/')}/{key}",
                    "resource": res,
                    "request": {"method": "PUT", "url": key},
                }
                for key, res in sorted(shared_resources.items())
            ],
        }
        shr_fh.write(json.dumps(shared_bundle, separators=(",", ":")) + "\n")
        for line in patient_shr_lines:
            shr_fh.write(line + "\n")

        if not overlay:
            omrs_fh.write("\nDELETE FROM querystore_bootstrap_progress;\n")
        omrs_fh.write(
            "\nCOMMIT;\nSET autocommit=1;\nSET UNIQUE_CHECKS=1;\nSET FOREIGN_KEY_CHECKS=1;\n"
        )
        oe_fh.write("\nCOMMIT;\n")

    corpus_manifest = {
        "schema_version": CORPUS_SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_release": source_release,
        "uuid_namespace": str(SANDBOX_UUID_NAMESPACE),
        "outside_ccc_organization_id": OUTSIDE_CCC_ORG_ID,
        "visit_note_concept_id": resolver.visit_note_concept_id,
        "totals": totals,
        "artifacts": {
            name: {"sha256": sha256_file(output_dir / name), "bytes": (output_dir / name).stat().st_size}
            for name in ("openmrs-sandbox.sql", "openelis-sandbox.sql", "shr-transactions.ndjson")
        },
        "patients": patient_records_meta,
    }
    manifest_path.write_text(json.dumps(corpus_manifest, indent=2) + "\n", encoding="utf-8")
    html_path.write_text(render_sandbox_html(corpus_manifest), encoding="utf-8")
    return corpus_manifest


def render_sandbox_html(corpus_manifest: dict[str, Any]) -> str:
    """Render self-contained static `sandbox.html` launchpad with pathway filters and deep links."""
    totals = corpus_manifest["totals"]
    embedded = json.dumps(
        {
            "source_release": corpus_manifest["source_release"],
            "generated_at_utc": corpus_manifest["generated_at_utc"],
            "totals": totals,
            "patients": corpus_manifest["patients"],
        },
        separators=(",", ":"),
    ).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>OpenClinAI Clinical Sandbox Launchpad</title>
  <style>
    :root {{
      --bg: #f6f8fb; --card: #ffffff; --ink: #17212f; --muted: #5b6b82;
      --line: #dbe2ec; --accent: #0f62fe; --accent-soft: #e8f0ff;
      --warn: #b45309; --warn-soft: #fef3c7; --ok: #047857; --ok-soft: #d1fae5;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: var(--bg); color: var(--ink); }}
    header {{ background: var(--card); border-bottom: 1px solid var(--line); padding: 16px 24px; }}
    header h1 {{ margin: 0 0 6px; font-size: 20px; }}
    .sub {{ color: var(--muted); font-size: 13px; }}
    main {{ max-width: 1280px; margin: 0 auto; padding: 18px 24px 40px; }}
    .stats {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; }}
    .stat {{ background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; font-size: 13px; }}
    .stat strong {{ display: block; font-size: 18px; }}
    .controls {{ background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px; margin-bottom: 16px; display: flex; flex-direction: column; gap: 12px; }}
    .port-row {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; font-size: 12px; color: var(--muted); }}
    .port-row label {{ display: flex; gap: 6px; align-items: center; }}
    .port-row input {{ width: 72px; padding: 4px 6px; border: 1px solid var(--line); border-radius: 6px; }}
    .search-row {{ display: flex; gap: 10px; align-items: center; }}
    #search {{ flex: 1; padding: 8px 12px; border: 1px solid var(--line); border-radius: 8px; font-size: 14px; }}
    .pills {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .pill {{ border: 1px solid var(--line); background: #fff; color: var(--ink); border-radius: 999px; padding: 5px 11px; font-size: 12px; cursor: pointer; }}
    .pill.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
    .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; margin-bottom: 10px; }}
    .card-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 10px; align-items: center; }}
    .title {{ font-weight: 600; font-size: 15px; }}
    .meta {{ color: var(--muted); font-size: 12px; margin-top: 2px; }}
    .links {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }}
    .btn {{ text-decoration: none; font-size: 12px; padding: 6px 10px; border-radius: 6px; border: 1px solid var(--line); background: #f8fafc; color: var(--ink); cursor: pointer; }}
    .btn.primary {{ background: var(--accent-soft); border-color: #b7cffd; color: #0a47c2; }}
    .tags {{ display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }}
    .tag {{ font-size: 11px; padding: 2px 7px; border-radius: 5px; background: #eef2f7; color: #334155; }}
    .tag.pending_lab, .tag.lab_lag_21d, .tag.transfer_in {{ background: var(--warn-soft); color: var(--warn); }}
    .tag.synthea {{ background: var(--ok-soft); color: var(--ok); }}
    details {{ margin-top: 10px; border-top: 1px dashed var(--line); padding-top: 8px; font-size: 12px; }}
    summary {{ cursor: pointer; color: var(--muted); font-weight: 600; }}
    pre {{ background: #f8fafc; border: 1px solid var(--line); border-radius: 6px; padding: 8px; overflow-x: auto; font-size: 11px; }}
    .pager {{ display: flex; justify-content: space-between; align-items: center; margin-top: 14px; font-size: 13px; color: var(--muted); }}
  </style>
</head>
<body>
  <header>
    <h1>OpenClinAI Clinical Sandbox Launchpad</h1>
    <div class="sub">Release: {corpus_manifest["source_release"]} · Generated: {corpus_manifest["generated_at_utc"]} · Shared UUIDv5 across OpenMRS 3, Central HAPI v8 SHR, and OpenELIS 2</div>
  </header>
  <main>
    <section class="stats">
      <div class="stat"><strong>{totals["patients"]}</strong>Total Patients</div>
      <div class="stat"><strong>{totals["openmrs_patients"]}</strong>OpenMRS Upgraded</div>
      <div class="stat"><strong>{totals["synthea_patients"]}</strong>Kenyan Synthea</div>
      <div class="stat"><strong>{totals["notes"]}</strong>Clinic Notes (CIEL:162169)</div>
      <div class="stat"><strong>{totals["pending_tasks"]}</strong>Pending Lab Tasks</div>
      <div class="stat"><strong>{totals["unreturned_labs"]}</strong>21d Lag Labs (OE Only)</div>
      <div class="stat"><strong>{totals["transfer_outside_labs"]}</strong>Transfer-In (SHR Only)</div>
    </section>

    <section class="controls">
      <div class="port-row">
        <span>Host loopback ports:</span>
        <label>OpenMRS <input id="port-omrs" value="8088"></label>
        <label>Central SHR <input id="port-shr" value="8090"></label>
        <label>OpenELIS <input id="port-oe" value="28443"></label>
      </div>
      <div class="search-row">
        <input id="search" type="search" placeholder="Search by patient name, UUID, dataset ID, chart number, or pathway...">
        <span id="match-count" class="sub"></span>
      </div>
      <div class="pills" id="pills"></div>
    </section>

    <div id="list"></div>
    <div class="pager">
      <button class="btn" id="prev-btn">Previous</button>
      <span id="page-info"></span>
      <button class="btn" id="next-btn">Next</button>
    </div>
  </main>

  <script>
    const DATA = {embedded};
    const FILTER_DEFS = [
      ["all", "All"],
      ["openmrs", "OpenMRS"],
      ["synthea", "Kenyan Synthea"],
      ["pending_lab", "Pending Lab"],
      ["lab_lag_21d", "21d Lab Lag"],
      ["transfer_in", "Transfer-In"],
      ["missing_baseline", "Missing Baseline"],
      ["tb_rifampicin_tail", "TB Rifampicin Tail"],
      ["low_level_viremia", "Low-Level Viremia"],
      ["virologic_failure", "Virologic Failure"],
      ["toxicity_switch", "Toxicity / DTG Switch"],
      ["note_only", "Note-Only Clue"],
      ["pediatric", "Pediatric"]
    ];
    let activeTag = "all";
    let page = 0;
    const PAGE_SIZE = 25;

    const pillsEl = document.getElementById("pills");
    FILTER_DEFS.forEach(([key, label]) => {{
      const b = document.createElement("button");
      b.className = "pill" + (key === activeTag ? " active" : "");
      b.textContent = label;
      b.onclick = () => {{
        activeTag = key;
        page = 0;
        document.querySelectorAll(".pill").forEach(el => el.classList.remove("active"));
        b.classList.add("active");
        render();
      }};
      pillsEl.appendChild(b);
    }});

    ["search", "port-omrs", "port-shr", "port-oe"].forEach(id => {{
      document.getElementById(id).addEventListener("input", () => {{ page = 0; render(); }});
    }});
    document.getElementById("prev-btn").onclick = () => {{ if (page > 0) {{ page--; render(); }} }};
    document.getElementById("next-btn").onclick = () => {{ page++; render(); }};

    function filteredPatients() {{
      const q = document.getElementById("search").value.trim().toLowerCase();
      return DATA.patients.filter(p => {{
        if (activeTag !== "all" && !p.pathway_tags.includes(activeTag)) return false;
        if (!q) return true;
        return [p.display_name, p.patient_uuid, p.dataset_id, p.chart_number, p.pathway_tags.join(" ")]
          .join(" ").toLowerCase().includes(q);
      }});
    }}

    function copyText(txt, btn) {{
      navigator.clipboard.writeText(txt).then(() => {{
        const orig = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => {{ btn.textContent = orig; }}, 1200);
      }});
    }}

    function escapeHtml(s) {{
      return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }}

    function render() {{
      const omrsPort = document.getElementById("port-omrs").value.trim() || "8088";
      const shrPort = document.getElementById("port-shr").value.trim() || "8090";
      const oePort = document.getElementById("port-oe").value.trim() || "28443";
      const matches = filteredPatients();
      const totalPages = Math.max(1, Math.ceil(matches.length / PAGE_SIZE));
      if (page >= totalPages) page = totalPages - 1;
      const slice = matches.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

      document.getElementById("match-count").textContent = `${{matches.length}} match(es)`;
      document.getElementById("page-info").textContent = `Page ${{page + 1}} of ${{totalPages}}`;
      document.getElementById("prev-btn").disabled = page === 0;
      document.getElementById("next-btn").disabled = page >= totalPages - 1;

      const listEl = document.getElementById("list");
      listEl.innerHTML = slice.map(p => {{
        const omrsUrl = `http://127.0.0.1:${{omrsPort}}/openmrs/spa/patient/${{encodeURIComponent(p.patient_uuid)}}/chart`;
        const shrPatUrl = `http://127.0.0.1:${{shrPort}}/fhir/Patient/${{encodeURIComponent(p.patient_uuid)}}`;
        const shrIpsUrl = `${{shrPatUrl}}/$summary`;
        const oeUrl = `https://127.0.0.1:${{oePort}}/`;
        const taskLink = p.pending_task_uuids.length
          ? `<a class="btn" href="http://127.0.0.1:${{shrPort}}/fhir/Task/${{encodeURIComponent(p.pending_task_uuids[0])}}" target="_blank" rel="noopener">SHR Pending Task</a>`
          : "";
        const peekJson = escapeHtml(JSON.stringify({{
          applied_recipes: p.applied_recipes,
          withheld_facts: p.withheld_facts,
          returned_labs: p.returned_lab_uuids.length,
          unreturned_21d_labs: p.unreturned_lab_uuids.length,
          pending_tasks: p.pending_task_uuids,
          transfer_outside_obs: p.transfer_outside_obs_uuids
        }}, null, 2));
        return `
          <article class="card">
            <div class="card-head">
              <div>
                <div class="title">${{escapeHtml(p.display_name)}} <span class="meta">(${{escapeHtml(p.chart_number)}} · ${{escapeHtml(p.dataset_id)}})</span></div>
                <div class="meta">UUID: <code>${{escapeHtml(p.patient_uuid)}}</code> · ${{escapeHtml(p.gender)}} · DOB ${{escapeHtml(p.birth_date || "unknown")}} · ${{p.note_obs_uuids.length}} note(s)</div>
              </div>
            </div>
            <div class="tags">${{p.pathway_tags.map(t => `<span class="tag ${{escapeHtml(t)}}">${{escapeHtml(t)}}</span>`).join("")}}</div>
            <div class="links">
              <a class="btn primary" href="${{omrsUrl}}" target="_blank" rel="noopener">OpenMRS Chart</a>
              <a class="btn" href="${{shrPatUrl}}" target="_blank" rel="noopener">SHR Patient</a>
              <a class="btn" href="${{shrIpsUrl}}" target="_blank" rel="noopener">SHR IPS $summary</a>
              ${{taskLink}}
              <a class="btn" href="${{oeUrl}}" target="_blank" rel="noopener">OpenELIS LIS</a>
              <button class="btn" onclick='copyText(${{JSON.stringify(p.chart_number)}}, this)'>Copy Chart #</button>
              <button class="btn" onclick='copyText(${{JSON.stringify(p.patient_uuid)}}, this)'>Copy UUID</button>
            </div>
            <details>
              <summary>Peek Ground-Truth Manifest (${{p.withheld_facts.length}} withheld fact(s), ${{p.unreturned_lab_uuids.length}} unreturned 21d lab(s))</summary>
              <pre>${{peekJson}}</pre>
            </details>
          </article>
        `;
      }}).join("");
    }}
    render();
  </script>
</body>
</html>
"""


def _http_json(url: str, method: str = "GET", payload: Any = None, timeout: int = 120) -> tuple[int, Any]:
    import urllib.request

    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/fhir+json, application/json"}
    if data is not None:
        headers["Content-Type"] = "application/fhir+json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return resp.status, (json.loads(raw) if raw.strip() else {})


def verify_live_projection(
    corpus_dir: Path,
    *,
    openmrs_db_container: str,
    openmrs_db_name: str,
    openelis_db_container: str,
    openmrs_base_url: str,
    shr_base_url: str,
    openmrs_user: str = "admin",
    openmrs_auth_pwd: str = "Admin123",
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    """Verify cross-store UUID parity, zero leaked unreturned/withheld labs, and pending Tasks live."""
    import subprocess
    import urllib.request

    manifest = json.loads((corpus_dir / "corpus-manifest.json").read_text(encoding="utf-8"))
    patients = manifest["patients"]
    pat_uuids = [p["patient_uuid"] for p in patients]
    pat_ids = [int(p["openmrs_patient_id"]) for p in patients]
    expected_pending_tasks = sorted(
        tid for p in patients for tid in p["pending_task_uuids"]
    )
    expected_unreturned = sorted(
        uid for p in patients for uid in p["unreturned_lab_uuids"]
    )
    expected_transfer_outside = sorted(
        uid for p in patients for uid in p["transfer_outside_obs_uuids"]
    )
    expected_notes = sorted(
        uid for p in patients for uid in p["note_obs_uuids"]
    )

    def omrs_query(sql: str) -> list[str]:
        out = subprocess.check_output(
            [
                "docker",
                "exec",
                "-i",
                openmrs_db_container,
                "sh",
                "-c",
                f'mariadb --user=root --password="$MYSQL_ROOT_PASSWORD" -N -B "{openmrs_db_name}"',
            ],
            input=sql,
            text=True,
        )
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def oe_query(sql: str) -> list[str]:
        out = subprocess.check_output(
            [
                "docker",
                "exec",
                "-i",
                openelis_db_container,
                "psql",
                "-U",
                "clinlims",
                "-d",
                "clinlims",
                "-t",
                "-A",
            ],
            input=sql,
            text=True,
        )
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    uuid_csv = ",".join(f"'{u}'" for u in pat_uuids)
    pid_csv = ",".join(str(x) for x in pat_ids)

    # 1. Patient UUID parity across MariaDB, OpenMRS FHIR2, OpenELIS, and Central SHR
    omrs_db_uuids = set(omrs_query(f"SELECT uuid FROM person WHERE uuid IN ({uuid_csv});"))
    assert omrs_db_uuids == set(pat_uuids), f"OpenMRS DB UUID mismatch: missing {set(pat_uuids) - omrs_db_uuids}"

    oe_db_uuids = set(oe_query(f"SELECT fhir_uuid::text FROM clinlims.patient WHERE fhir_uuid::text IN ({uuid_csv});"))
    assert oe_db_uuids == set(pat_uuids), f"OpenELIS DB UUID mismatch: missing {set(pat_uuids) - oe_db_uuids}"

    auth_hdr = "Basic " + base64.b64encode(f"{openmrs_user}:{openmrs_auth_pwd}".encode()).decode()
    for u in pat_uuids:
        req = urllib.request.Request(
            f"{openmrs_base_url.rstrip('/')}/ws/fhir2/R4/Patient/{u}",
            headers={"Authorization": auth_hdr, "Accept": "application/fhir+json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            assert resp.status == 200, f"OpenMRS FHIR2 Patient/{u} -> {resp.status}"
        shr_status, shr_pat = _http_json(f"{shr_base_url.rstrip('/')}/Patient/{u}")
        assert shr_status == 200 and shr_pat.get("id") == u, f"SHR Patient/{u} failed"

    # 2. Zero leaked unreturned / transfer-outside labs in OpenMRS obs
    forbidden_obs = expected_unreturned + expected_transfer_outside
    leaked_obs: list[str] = []
    if forbidden_obs:
        fcsv = ",".join(f"'{u}'" for u in forbidden_obs)
        leaked_obs = omrs_query(f"SELECT uuid FROM obs WHERE uuid IN ({fcsv});")
    assert not leaked_obs, f"Leaked unreturned/outside labs into OpenMRS obs: {leaked_obs}"

    # 3. CIEL:162169 visit-note obs match DocumentReference counts 1:1
    note_count_rows = omrs_query(
        f"SELECT COUNT(*) FROM obs WHERE person_id IN ({pid_csv}) AND concept_id = {int(manifest['visit_note_concept_id'])};"
    )
    omrs_note_count = int(note_count_rows[0]) if note_count_rows else 0
    assert omrs_note_count == len(expected_notes), f"Note count mismatch: DB={omrs_note_count} vs manifest={len(expected_notes)}"

    # 4. OpenMRS zero orphan FKs on projected patients
    orphan_obs = int(
        omrs_query(
            f"SELECT COUNT(*) FROM obs o LEFT JOIN encounter e ON e.encounter_id = o.encounter_id "
            f"WHERE o.person_id IN ({pid_csv}) AND o.encounter_id IS NOT NULL AND e.encounter_id IS NULL;"
        )[0]
    )
    orphan_orders = int(
        omrs_query(
            f"SELECT COUNT(*) FROM orders o LEFT JOIN encounter e ON e.encounter_id = o.encounter_id "
            f"WHERE o.patient_id IN ({pid_csv}) AND e.encounter_id IS NULL;"
        )[0]
    )
    assert orphan_obs == 0 and orphan_orders == 0, f"Orphan FKs: obs={orphan_obs}, orders={orphan_orders}"

    # 5. OpenELIS delayed-release labs exist in clinlims.result with released_date >= collection_date
    oe_unret_found = 0
    if expected_unreturned:
        ucsv = ",".join(f"'{u}'" for u in expected_unreturned)
        oe_unret_found = int(oe_query(f"SELECT COUNT(*) FROM clinlims.result WHERE fhir_uuid::text IN ({ucsv});")[0])
        assert oe_unret_found == len(expected_unreturned), (
            f"Expected {len(expected_unreturned)} unreturned labs in OpenELIS, found {oe_unret_found}"
        )
    oe_neg_lags = int(
        oe_query("SELECT COUNT(*) FROM clinlims.sample WHERE accession_number LIKE 'SBX%' AND released_date < collection_date;")[0]
    )
    assert oe_neg_lags == 0, f"Found {oe_neg_lags} negative turnaround lags in OpenELIS"

    # 6. Pending Task parity between Central SHR and OpenELIS electronic_order (scoped to projected patients)
    oe_tasks = set(
        oe_query(
            f"SELECT eo.external_id FROM clinlims.electronic_order eo "
            f"JOIN clinlims.patient p ON p.id = eo.patient_id "
            f"WHERE eo.status_id = 21 AND eo.type = 'FHIR' AND p.fhir_uuid::text IN ({uuid_csv});"
        )
    )
    assert oe_tasks == set(expected_pending_tasks), (
        f"OpenELIS pending eOrders mismatch: only_oe={oe_tasks - set(expected_pending_tasks)}, only_manifest={set(expected_pending_tasks) - oe_tasks}"
    )
    shr_tasks: set[str] = set()
    for tid in expected_pending_tasks:
        st, t_res = _http_json(f"{shr_base_url.rstrip('/')}/Task/{tid}")
        if st == 200 and t_res.get("status") in ("in-progress", "requested", "ready"):
            shr_tasks.add(tid)
    assert shr_tasks == set(expected_pending_tasks), (
        f"SHR pending Tasks mismatch: missing={set(expected_pending_tasks) - shr_tasks}"
    )

    # 7. Outside transfer-in baseline labs exist in SHR with Outside CCC Organization performer
    outside_org_ref = f"Organization/{manifest['outside_ccc_organization_id']}"
    verified_outside = 0
    for oid in expected_transfer_outside:
        st, obs = _http_json(f"{shr_base_url.rstrip('/')}/Observation/{oid}")
        assert st == 200, f"Missing transfer-in outside Observation/{oid} in SHR"
        perfs = [pr.get("reference") for pr in (obs.get("performer") or [])]
        assert outside_org_ref in perfs, f"Observation/{oid} missing performer {outside_org_ref}: {perfs}"
        verified_outside += 1

    receipt = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "result": "pass",
        "patients_verified": len(pat_uuids),
        "openmrs_notes_verified": omrs_note_count,
        "leaked_openmrs_labs": len(leaked_obs),
        "openmrs_orphan_obs": orphan_obs,
        "openmrs_orphan_orders": orphan_orders,
        "openelis_delayed_labs_verified": oe_unret_found,
        "openelis_negative_turnaround_lags": oe_neg_lags,
        "pending_tasks_matched": len(expected_pending_tasks),
        "transfer_outside_labs_verified": verified_outside,
    }
    if receipt_path is not None:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Project clinical-fhir-datasets into OpenMRS, OpenELIS, and Central SHR.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Generate SQL dumps, SHR NDJSON, corpus manifest, and static sandbox.html.")
    p_build.add_argument("--openmrs-patients-dir", type=Path)
    p_build.add_argument("--cohort-run-dir", type=Path, help="Clean `cfd cohort` run directory (uses --cohort-variant, never altered/private).")
    p_build.add_argument("--cohort-variant", choices=sorted(CLEAN_COHORT_VARIANTS), default="enriched")
    p_build.add_argument("--openmrs-baseline-dir", type=Path)
    p_build.add_argument("--synthea-patients-dir", type=Path)
    p_build.add_argument("--synthea-baseline-dir", type=Path)
    p_build.add_argument("--openmrs-sql-dump", type=Path, required=True)
    p_build.add_argument("--output-dir", type=Path, required=True)
    p_build.add_argument("--cache-dir", type=Path)
    p_build.add_argument("--stratified-smoke-20", action="store_true")
    p_build.add_argument("--limit", type=int)
    p_build.add_argument("--patients", help="Comma-separated dataset patient IDs to include.")
    p_build.add_argument("--overlay", action="store_true", help="Overlay onto an existing sandbox DB (safe PK offsets, preserve QueryStore progress, clean OpenELIS prior patient rows).")
    p_build.add_argument("--overlay-offset", type=int, default=0,
                         help="Reserve a separate key range when loading alongside an existing overlay.")
    p_build.add_argument("--shr-base-url", default="http://shr-hapi:8080/fhir")
    p_build.add_argument("--source-release", default="datasets-v0.2.0")

    p_load_shr = sub.add_parser("load-shr", help="POST all transaction bundles in shr-transactions.ndjson to SHR.")
    p_load_shr.add_argument("--ndjson", type=Path, required=True)
    p_load_shr.add_argument("--shr-url", default="http://127.0.0.1:8090/fhir")
    p_load_shr.add_argument("--workers", type=int, default=1, help="Parallel worker threads for patient bundles (line 1 runs first synchronously).")
    p_load_shr.add_argument("--replace-patients", action="store_true", help="Delete existing SHR resources for patients listed in --corpus-manifest before loading.")
    p_load_shr.add_argument("--corpus-manifest", type=Path, help="Path to corpus-manifest.json (required with --replace-patients).")

    p_verify = sub.add_parser("verify-live", help="Verify cross-store projection invariants against running sandbox.")
    p_verify.add_argument("--corpus-dir", type=Path, required=True)
    p_verify.add_argument("--openmrs-db-container", default="clinical-sandbox-openmrs-db")
    p_verify.add_argument("--openmrs-db-name", default="openmrs")
    p_verify.add_argument("--openelis-db-container", default="clinical-sandbox-openelis-db")
    p_verify.add_argument("--openmrs-base-url", default="http://127.0.0.1:8088/openmrs")
    p_verify.add_argument("--shr-base-url", default="http://127.0.0.1:8090/fhir")
    p_verify.add_argument("--openmrs-user", default="admin")
    p_verify.add_argument("--openmrs-password", default="Admin123")
    p_verify.add_argument("--receipt", type=Path)

    args = parser.parse_args(argv)

    if args.command == "build":
        if not args.openmrs_patients_dir and not args.cohort_run_dir:
            parser.error("Provide at least one of --openmrs-patients-dir or --cohort-run-dir")
        if args.cohort_run_dir:
            inputs = load_cfd_cohort_run_inputs(
                args.cohort_run_dir,
                variant=args.cohort_variant,
                openmrs_baseline_dir=args.openmrs_baseline_dir,
                synthea_baseline_dir=args.synthea_baseline_dir,
            )
        else:
            inputs = load_cohort_inputs(args.openmrs_patients_dir, "openmrs", args.openmrs_baseline_dir)
            if args.synthea_patients_dir:
                inputs.extend(load_cohort_inputs(args.synthea_patients_dir, "synthea", args.synthea_baseline_dir))
        if args.patients:
            wanted = {s.strip() for s in args.patients.split(",") if s.strip()}
            inputs = [p for p in inputs if str(p.manifest["patient_id"]) in wanted]
        elif args.stratified_smoke_20:
            inputs = select_stratified_smoke_patients(inputs, count=20)
        elif args.limit is not None:
            inputs = inputs[: args.limit]
        sqlite_path = ensure_concept_sqlite(args.openmrs_sql_dump, cache_dir=args.cache_dir)
        resolver = OpenMRSConceptResolver(sqlite_path)
        manifest = project_corpus(
            inputs,
            resolver,
            args.output_dir,
            shr_base_url=args.shr_base_url,
            source_release=args.source_release,
            overlay=args.overlay,
            overlay_offset=args.overlay_offset,
        )
        print(json.dumps(manifest["totals"], indent=2))
        return 0

    if args.command == "load-shr":
        import concurrent.futures
        import time
        import urllib.error

        shr_url = args.shr_url.rstrip("/")
        if args.replace_patients:
            if not args.corpus_manifest or not args.corpus_manifest.is_file():
                parser.error("--replace-patients requires an existing --corpus-manifest")
            manifest = json.loads(args.corpus_manifest.read_text(encoding="utf-8"))
            deleted_total = 0
            for pat in manifest.get("patients") or []:
                puuid = pat["patient_uuid"]
                for rtype in SHR_PATIENT_RESOURCE_TYPES:
                    while True:
                        search_url = f"{shr_url}/{rtype}?patient={puuid}&_count=500"
                        _, bundle = _http_json(search_url, method="GET", timeout=60)
                        entries = bundle.get("entry") or []
                        if not entries:
                            break
                        for entry in entries:
                            rid = (entry.get("resource") or {}).get("id")
                            if not rid:
                                continue
                            try:
                                _http_json(f"{shr_url}/{rtype}/{rid}", method="DELETE", timeout=60)
                                deleted_total += 1
                            except urllib.error.HTTPError as exc:
                                if exc.code not in (404, 410):
                                    raise
            print(f"  replaced prior SHR resources: deleted {deleted_total} resource(s)", flush=True)
            if deleted_total > 0:
                expunge_params = {
                    "resourceType": "Parameters",
                    "parameter": [
                        {"name": "expungeDeletedResources", "valueBoolean": True},
                        {"name": "expungePreviousVersions", "valueBoolean": True},
                        {"name": "limit", "valueInteger": max(10000, deleted_total * 4)},
                    ],
                }
                _http_json(f"{shr_url}/$expunge", method="POST", payload=expunge_params, timeout=180)
                print("  expunged deleted SHR resources before transaction reload", flush=True)
        workers = max(1, int(args.workers))

        def post_bundle(item: tuple[int, str]) -> int:
            idx, raw_line = item
            bundle = json.loads(raw_line)
            last_err: Exception | None = None
            for attempt in range(1, 4):
                try:
                    status, _ = _http_json(shr_url, method="POST", payload=bundle, timeout=180)
                    if status not in (200, 201):
                        raise RuntimeError(f"SHR transaction line {idx} failed with HTTP {status}")
                    return idx
                except Exception as exc:  # retry transient HTTP 5xx or connection resets
                    last_err = exc
                    if attempt == 3:
                        break
                    time.sleep(0.5 * (2 ** (attempt - 1)))
            raise RuntimeError(f"SHR transaction line {idx} failed after 3 attempts: {last_err}") from last_err

        lines: list[tuple[int, str]] = []
        with args.ndjson.open("r", encoding="utf-8") as fh:
            for idx, line in enumerate(fh, 1):
                stripped = line.strip()
                if stripped:
                    lines.append((idx, stripped))
        if not lines:
            print(f"OK: loaded 0 transaction bundle(s) into {args.shr_url}")
            return 0

        # Line 1 holds shared Organization/Practitioner resources; commit it first.
        post_bundle(lines[0])
        loaded = 1
        total = len(lines)
        remaining = lines[1:]
        if workers == 1 or len(remaining) <= 1:
            for item in remaining:
                post_bundle(item)
                loaded += 1
                if loaded % 500 == 0 or loaded == total:
                    print(f"  loaded {loaded}/{total} SHR transaction bundles", flush=True)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                for _ in pool.map(post_bundle, remaining):
                    loaded += 1
                    if loaded % 500 == 0 or loaded == total:
                        print(f"  loaded {loaded}/{total} SHR transaction bundles", flush=True)
        print(f"OK: loaded {loaded} transaction bundle(s) into {args.shr_url}")
        return 0

    if args.command == "verify-live":
        receipt = verify_live_projection(
            args.corpus_dir,
            openmrs_db_container=args.openmrs_db_container,
            openmrs_db_name=args.openmrs_db_name,
            openelis_db_container=args.openelis_db_container,
            openmrs_base_url=args.openmrs_base_url,
            shr_base_url=args.shr_base_url,
            openmrs_user=args.openmrs_user,
            openmrs_auth_pwd=args.openmrs_password,
            receipt_path=args.receipt,
        )
        print(json.dumps(receipt, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
