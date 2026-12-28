"""Behavioral tests for the three-way clinical sandbox projector and launchpad."""
from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "build-sandbox-corpus.py"
SPEC = importlib.util.spec_from_file_location("build_sandbox_corpus", SCRIPT)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MOD
SPEC.loader.exec_module(MOD)


def _make_concept_db(db_path: Path) -> Path:
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE concept (concept_id INT, datatype_id INT, class_id INT, uuid TEXT, retired INT);
        CREATE TABLE concept_reference_source (concept_source_id INT, name TEXT);
        CREATE TABLE concept_reference_term (concept_reference_term_id INT, concept_source_id INT, code TEXT);
        CREATE TABLE concept_reference_map (concept_id INT, concept_reference_term_id INT, concept_map_type_id INT);
        CREATE TABLE drug (drug_id INT, concept_id INT, retired INT);

        INSERT INTO concept VALUES
          (3473, 3, 7, '162169AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0),
          (227,  4, 11, '5622AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0),
          (202,  1, 1, '856AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0),
          (229,  1, 1, '5497AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0),
          (4164, 1, 5, '5085AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0),
          (4165, 1, 5, '5086AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0),
          (14180, 4, 3, 'b944c518-10b4-4a93-a928-d0e4d10a66e4', 0),
          (771, 4, 11, '1065AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0),
          (770, 4, 11, '1066AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA', 0);

        INSERT INTO concept_reference_source VALUES (1, 'CIEL'), (2, 'LOINC');
        INSERT INTO concept_reference_term VALUES
          (1, 1, '162169'), (2, 1, '5622'), (3, 1, '856'), (4, 1, '5497'),
          (5, 1, '170671'), (6, 2, '20447-9'), (7, 2, '24467-3'),
          (8, 1, '1065'), (9, 1, '1066');
        INSERT INTO concept_reference_map VALUES
          (3473, 1, 1), (227, 2, 1), (202, 3, 1), (229, 4, 1),
          (14180, 5, 1), (202, 6, 1), (229, 7, 1),
          (771, 8, 1), (770, 9, 1);
        INSERT INTO drug VALUES (901, 14180, 0);
        """
    )
    conn.commit()
    conn.close()
    return db_path


def _fixture_inputs(tmp_path: Path) -> list[MOD.PatientInput]:
    omrs_dir = tmp_path / "omrs"
    omrs_base_dir = tmp_path / "omrs_base"
    syn_dir = tmp_path / "syn"
    for d in (omrs_dir, omrs_base_dir, syn_dir):
        d.mkdir()

    omrs_person_uuid = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
    note_b64 = base64.b64encode(b"Follow-up CCC note: reports travel barrier.").decode("ascii")
    omrs_bundle = {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [
            {
                "resource": {
                    "resourceType": "Patient",
                    "id": "openmrs-42",
                    "identifier": [
                        {"system": MOD.PERSON_UUID_SYSTEM, "value": omrs_person_uuid},
                        {"system": "https://openclinai.org/fhir/sid/openmrs-identifier", "value": "1042-1"},
                    ],
                    "name": [{"given": ["Grace"], "family": "Wanjiku"}],
                    "gender": "female",
                    "birthDate": "1991-05-03",
                }
            },
            {
                "resource": {
                    "resourceType": "Encounter",
                    "id": "openmrs-enc-1",
                    "period": {"start": "2026-01-10T09:00:00+03:00", "end": "2026-01-10T10:00:00+03:00"},
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "openmrs-vl-returned",
                    "status": "final",
                    "category": [{"coding": [{"code": "laboratory"}]}],
                    "code": {"coding": [{"system": MOD.LOINC_SYSTEM, "code": "20447-9"}, {"system": MOD.CIEL_SYSTEM, "code": "856"}], "text": "HIV-1 viral load"},
                    "subject": {"reference": "Patient/openmrs-42"},
                    "encounter": {"reference": "Encounter/openmrs-enc-1"},
                    "effectiveDateTime": "2025-12-01T09:00:00+03:00",
                    "issued": "2025-12-20T11:00:00+03:00",
                    "valueQuantity": {"value": 34, "unit": "copies/mL"},
                }
            },
            {
                "resource": {
                    "resourceType": "Observation",
                    "id": "openmrs-vl-delayed",
                    "status": "final",
                    "category": [{"coding": [{"code": "laboratory"}]}],
                    "code": {"coding": [{"system": MOD.LOINC_SYSTEM, "code": "20447-9"}, {"system": MOD.CIEL_SYSTEM, "code": "856"}], "text": "HIV-1 viral load"},
                    "subject": {"reference": "Patient/openmrs-42"},
                    "encounter": {"reference": "Encounter/openmrs-enc-1"},
                    "effectiveDateTime": "2026-01-10T09:30:00+03:00",
                    "issued": "2026-01-31T10:00:00+03:00",
                    "valueQuantity": {"value": 640, "unit": "copies/mL"},
                }
            },
            {
                "resource": {
                    "resourceType": "DocumentReference",
                    "id": "doc-note-openmrs-enc-1",
                    "status": "current",
                    "subject": {"reference": "Patient/openmrs-42"},
                    "date": "2026-01-10T09:45:00+03:00",
                    "content": [{"attachment": {"contentType": "text/plain", "data": note_b64}}],
                    "context": {"encounter": [{"reference": "Encounter/openmrs-enc-1"}]},
                }
            },
            {
                "resource": {
                    "resourceType": "ServiceRequest",
                    "id": "openmrs-pending-srv-1",
                    "status": "active",
                    "intent": "order",
                    "code": {"coding": [{"system": MOD.LOINC_SYSTEM, "code": "20447-9"}], "text": "HIV-1 viral load"},
                    "subject": {"reference": "Patient/openmrs-42"},
                    "encounter": {"reference": "Encounter/openmrs-enc-1"},
                    "authoredOn": "2026-01-10T09:50:00+03:00",
                }
            },
            {
                "resource": {
                    "resourceType": "Task",
                    "id": "openmrs-pending-task-1",
                    "status": "in-progress",
                    "intent": "order",
                    "focus": {"reference": "ServiceRequest/openmrs-pending-srv-1"},
                    "basedOn": [{"reference": "ServiceRequest/openmrs-pending-srv-1"}],
                    "for": {"reference": "Patient/openmrs-42"},
                    "encounter": {"reference": "Encounter/openmrs-enc-1"},
                    "authoredOn": "2026-01-10T09:50:00+03:00",
                }
            },
        ],
    }
    omrs_manifest = {
        "patient_id": "openmrs-42",
        "bundle_file": "openmrs-42.bundle.json",
        "applied_recipes": [
            {
                "name": "viral_load_series",
                "mode": "adherence_with_independent_failure",
                "summary": "Synthesized VL",
                "changes": [
                    "Generated Observation/openmrs-vl-synth-intake = 12400 copies/mL on 2024-03-01 (adherence=All, issued 2024-03-19 (+18d TAT))"
                ],
            }
        ],
        "withheld_facts": [
            {
                "fact_id": "missing-baseline-transfer-openmrs-vl-synth-intake",
                "kind": "missing_baseline",
                "summary": "Baseline VL missing on transfer-in",
            },
            {
                "fact_id": "pending-lab-1",
                "kind": "pending_lab",
                "summary": "Pending VL",
            },
        ],
    }
    (omrs_dir / "openmrs-42.bundle.json").write_text(json.dumps(omrs_bundle), encoding="utf-8")
    (omrs_dir / "openmrs-42.manifest.json").write_text(json.dumps(omrs_manifest), encoding="utf-8")

    syn_bundle = {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [
            {
                "resource": {
                    "resourceType": "Patient",
                    "id": "synthea-7",
                    "name": [{"given": ["David"], "family": "Kamau"}],
                    "gender": "male",
                    "birthDate": "2014-08-12",
                }
            },
            {
                "resource": {
                    "resourceType": "Encounter",
                    "id": "synthea-7-enc-1",
                    "period": {"start": "2026-02-01T10:00:00+03:00", "end": "2026-02-01T11:00:00+03:00"},
                }
            },
            {
                "resource": {
                    "resourceType": "MedicationRequest",
                    "id": "synthea-7-med-1",
                    "status": "active",
                    "medicationCodeableConcept": {
                        "coding": [{"system": MOD.CIEL_SYSTEM, "code": "170671"}],
                        "text": "TLD",
                    },
                    "subject": {"reference": "Patient/synthea-7"},
                    "encounter": {"reference": "Encounter/synthea-7-enc-1"},
                    "authoredOn": "2026-02-01T10:15:00+03:00",
                }
            },
        ],
    }
    syn_manifest = {
        "patient_id": "synthea-7",
        "bundle_file": "synthea-7.bundle.json",
        "applied_recipes": [],
        "withheld_facts": [],
    }
    (syn_dir / "synthea-7.bundle.json").write_text(json.dumps(syn_bundle), encoding="utf-8")
    (syn_dir / "synthea-7.manifest.json").write_text(json.dumps(syn_manifest), encoding="utf-8")

    return MOD.load_cohort_inputs(omrs_dir, "openmrs", omrs_base_dir) + MOD.load_cohort_inputs(syn_dir, "synthea")


def test_three_way_projector_preserves_uuids_notes_cutoffs_and_transfer_isolation(tmp_path: Path):
    """Behavior: projector routes notes, returned labs, 21d delayed labs, pending Tasks, and transfer-in outside history accurately."""
    db_path = _make_concept_db(tmp_path / "dict.sqlite")
    resolver = MOD.OpenMRSConceptResolver(db_path)
    inputs = _fixture_inputs(tmp_path)
    out_dir = tmp_path / "out"

    manifest = MOD.project_corpus(inputs, resolver, out_dir)
    assert manifest["totals"]["patients"] == 2
    assert manifest["totals"]["notes"] == 1
    assert manifest["totals"]["returned_labs"] == 1
    assert manifest["totals"]["unreturned_labs"] == 1
    assert manifest["totals"]["pending_tasks"] == 1
    assert manifest["totals"]["transfer_outside_labs"] == 1

    omrs_p = next(p for p in manifest["patients"] if p["dataset_id"] == "openmrs-42")
    syn_p = next(p for p in manifest["patients"] if p["dataset_id"] == "synthea-7")
    assert omrs_p["patient_uuid"] == "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
    assert omrs_p["openmrs_patient_id"] == 42
    assert MOD.is_uuid(syn_p["patient_uuid"])
    assert syn_p["patient_uuid"] == MOD.deterministic_uuid("Patient", "synthea-7")
    assert syn_p["openmrs_patient_id"] == 20007
    assert "pediatric" in syn_p["pathway_tags"]

    omrs_sql = (out_dir / "openmrs-sandbox.sql").read_text(encoding="utf-8")
    oe_sql = (out_dir / "openelis-sandbox.sql").read_text(encoding="utf-8")
    shr_lines = (out_dir / "shr-transactions.ndjson").read_text(encoding="utf-8").splitlines()
    html = (out_dir / "sandbox.html").read_text(encoding="utf-8")

    # CIEL:162169 resolved to concept_id 3473 (never literal 162169)
    assert ", 3473, " in omrs_sql
    assert "reports travel barrier." in omrs_sql

    # With no inventory names the dictionary cannot verify a formulation.
    drug = next(ln for ln in omrs_sql.splitlines() if ln.startswith("INSERT INTO drug_order "))
    assert MOD._parse_mysql_tuple_line(drug.split(" VALUES ", 1)[1])[0][1:4] == (None, None, "TLD")

    # Returned lab in OpenMRS obs; delayed 21d lab + transfer-in outside lab NOT in OpenMRS obs
    returned_uuid = omrs_p["returned_lab_uuids"][0]
    delayed_uuid = omrs_p["unreturned_lab_uuids"][0]
    outside_uuid = omrs_p["transfer_outside_obs_uuids"][0]
    assert f"INSERT INTO obs" in omrs_sql and returned_uuid in omrs_sql
    assert f"VALUES ({MOD.OBS_ID_START}" in omrs_sql
    obs_lines = [ln for ln in omrs_sql.splitlines() if ln.startswith("INSERT INTO obs ")]
    assert not any(delayed_uuid in ln for ln in obs_lines)
    assert not any(outside_uuid in ln for ln in obs_lines)
    # Delayed lab still creates an open test_order in OpenMRS
    assert any(ln.startswith("INSERT INTO test_order ") for ln in omrs_sql.splitlines())

    # OpenELIS gets both returned and delayed labs plus pending electronic_order matching Task UUID
    task_uuid = omrs_p["pending_task_uuids"][0]
    assert returned_uuid in oe_sql
    assert delayed_uuid in oe_sql
    assert task_uuid in oe_sql
    assert "clinlims.electronic_order" in oe_sql

    # SHR gets shared Outside CCC Organization + transfer-in Observation + pending Task
    shared_tx = json.loads(shr_lines[0])
    shared_ids = {e["resource"]["id"] for e in shared_tx["entry"]}
    assert MOD.OUTSIDE_CCC_ORG_ID in shared_ids
    omrs_tx = json.loads(shr_lines[1])
    omrs_shr_ids = {e["resource"]["id"] for e in omrs_tx["entry"]}
    assert {omrs_p["patient_uuid"], returned_uuid, delayed_uuid, outside_uuid, task_uuid} <= omrs_shr_ids

    # Static sandbox.html embeds deep links and ground-truth drawer
    assert omrs_p["patient_uuid"] in html
    assert syn_p["patient_uuid"] in html
    assert "/openmrs/spa/patient/" in html
    assert "/$summary" in html
    assert "Peek Ground-Truth Manifest" in html


def test_projector_is_deterministic_across_repeated_runs(tmp_path: Path):
    """Behavior: running the projector twice yields identical SQL and NDJSON SHA-256 digests."""
    db_path = _make_concept_db(tmp_path / "dict.sqlite")
    resolver = MOD.OpenMRSConceptResolver(db_path)
    inputs = _fixture_inputs(tmp_path)

    m1 = MOD.project_corpus(inputs, resolver, tmp_path / "run1")
    m2 = MOD.project_corpus(inputs, resolver, tmp_path / "run2")
    assert m1["artifacts"] == m2["artifacts"]


def test_projector_avoids_cross_patient_uuid_collisions_for_shared_recipe_ids(tmp_path: Path):
    """Behavior: identical per-patient recipe resource IDs get distinct UUIDs across patients."""
    db_path = _make_concept_db(tmp_path / "dict.sqlite")
    resolver = MOD.OpenMRSConceptResolver(db_path)
    d = tmp_path / "pts"
    d.mkdir()
    for pid, puuid in (("openmrs-100", "11111111-1111-4111-8111-111111111111"), ("openmrs-1002", "22222222-2222-4222-8222-222222222222")):
        bundle = {
            "resourceType": "Bundle",
            "type": "collection",
            "entry": [
                {"resource": {"resourceType": "Patient", "id": pid, "identifier": [{"system": MOD.PERSON_UUID_SYSTEM, "value": puuid}], "gender": "female", "birthDate": "1990-01-01"}},
                {"resource": {"resourceType": "Encounter", "id": f"{pid}-enc-1", "period": {"start": "2026-01-01T09:00:00+03:00"}}},
                {"resource": {"resourceType": "MedicationRequest", "id": "openmrs-med-switch-j05ar27-1", "status": "active", "medicationCodeableConcept": {"coding": [{"system": MOD.CIEL_SYSTEM, "code": "170671"}], "text": "TLD"}, "subject": {"reference": f"Patient/{pid}"}, "encounter": {"reference": f"Encounter/{pid}-enc-1"}, "authoredOn": "2026-01-01T09:00:00+03:00"}},
            ],
        }
        manifest = {"patient_id": pid, "bundle_file": f"{pid}.json", "applied_recipes": [], "withheld_facts": []}
        (d / f"{pid}.json").write_text(json.dumps(bundle), encoding="utf-8")
        (d / f"{pid}.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    inputs = MOD.load_cohort_inputs(d, "openmrs")
    out_dir = tmp_path / "out"
    MOD.project_corpus(inputs, resolver, out_dir)
    shr_lines = (out_dir / "shr-transactions.ndjson").read_text(encoding="utf-8").splitlines()
    med_ids = [
        e["resource"]["id"]
        for line in shr_lines[1:]
        for e in json.loads(line)["entry"]
        if e["resource"]["resourceType"] == "MedicationRequest"
    ]
    assert len(med_ids) == 2 and len(set(med_ids)) == 2


def test_projector_maps_value_boolean_and_clamps_pre_epoch_date_created(tmp_path: Path):
    """Behavior: valueBoolean maps to CIEL 1065/1066 coded obs and pre-1970 obs clamp date_created only."""
    db_path = _make_concept_db(tmp_path / "dict.sqlite")
    resolver = MOD.OpenMRSConceptResolver(db_path)
    d = tmp_path / "pts"
    d.mkdir()
    bundle = {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [
            {"resource": {"resourceType": "Patient", "id": "openmrs-99", "identifier": [{"system": MOD.PERSON_UUID_SYSTEM, "value": "99999999-9999-4999-8999-999999999999"}], "gender": "female", "birthDate": "1910-01-01"}},
            {"resource": {"resourceType": "Encounter", "id": "openmrs-99-enc-1", "period": {"start": "2026-01-01T09:00:00+03:00"}}},
            {"resource": {"resourceType": "Observation", "id": "openmrs-99-bool-true", "status": "final", "code": {"coding": [{"system": MOD.CIEL_SYSTEM, "code": "5622"}], "text": "Scheduled visit"}, "subject": {"reference": "Patient/openmrs-99"}, "encounter": {"reference": "Encounter/openmrs-99-enc-1"}, "effectiveDateTime": "1919-08-22T08:22:00+03:00", "valueBoolean": True}},
            {"resource": {"resourceType": "Observation", "id": "openmrs-99-bool-false", "status": "final", "code": {"coding": [{"system": MOD.CIEL_SYSTEM, "code": "5622"}], "text": "New complaints"}, "subject": {"reference": "Patient/openmrs-99"}, "encounter": {"reference": "Encounter/openmrs-99-enc-1"}, "effectiveDateTime": "2026-01-01T09:10:00+03:00", "valueBoolean": False}},
        ],
    }
    manifest = {"patient_id": "openmrs-99", "bundle_file": "openmrs-99.json", "applied_recipes": [], "withheld_facts": []}
    (d / "openmrs-99.json").write_text(json.dumps(bundle), encoding="utf-8")
    (d / "openmrs-99.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    out_dir = tmp_path / "out"
    MOD.project_corpus(MOD.load_cohort_inputs(d, "openmrs"), resolver, out_dir)
    obs_lines = [ln for ln in (out_dir / "openmrs-sandbox.sql").read_text(encoding="utf-8").splitlines() if ln.startswith("INSERT INTO obs ")]
    assert len(obs_lines) == 2
    assert "'1919-08-22 08:22:00', 5, 771, NULL, NULL, NULL, 1, '1970-01-02 00:00:00'" in obs_lines[0]
    assert "'2026-01-01 09:10:00', 5, 770, NULL, NULL, NULL, 1, '2026-01-01 09:10:00'" in obs_lines[1]
