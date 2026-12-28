"""Unit tests for `cfd cohort` run-directory overlays in scripts/build-sandbox-corpus.py."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "build-sandbox-corpus.py"
SPEC = importlib.util.spec_from_file_location("build_sandbox_corpus", SCRIPT_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
import sys

sys.modules["build_sandbox_corpus"] = MOD
SPEC.loader.exec_module(MOD)


def _make_concept_sqlite(path: Path) -> Path:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE concept (concept_id INT, datatype_id INT, class_id INT, retired INT, uuid TEXT);
            CREATE TABLE concept_reference_source (concept_source_id INT, name TEXT);
            CREATE TABLE concept_reference_term (concept_reference_term_id INT, concept_source_id INT, code TEXT);
            CREATE TABLE concept_reference_map (concept_id INT, concept_reference_term_id INT, concept_map_type_id INT);
            CREATE TABLE drug (drug_id INT, concept_id INT, retired INT, name TEXT);
            CREATE TABLE order_frequency (concept_id INT, order_frequency_id INT, retired INT);
            INSERT INTO order_frequency VALUES (70, 93, 0);
            INSERT INTO concept VALUES (70, 4, 11, 0, 'frequency-uuid'), (71, 4, 11, 0, 'unit-uuid');
            INSERT INTO concept_reference_term VALUES (6, 1, '160862'), (7, 1, '1513');
            INSERT INTO concept_reference_map VALUES (70, 6, 1), (71, 7, 1);
            CREATE TABLE encounter_type (encounter_type_id INT, name TEXT, retired INT);
            CREATE TABLE concept_name (concept_id INT, name TEXT, voided INT, locale TEXT);
            INSERT INTO concept_name VALUES (1000, 'Drug', 0, 'en');
            INSERT INTO encounter_type VALUES (8, 'Visit Note', 0);
            INSERT INTO concept VALUES (1000, 4, 11, 0, 'drug-uuid');
            INSERT INTO concept_reference_term VALUES (5, 1, '1000');
            INSERT INTO concept_reference_map VALUES (1000, 5, 1);
            INSERT INTO drug VALUES (10, 1000, 0, 'Drug 100 mg tablet'),
                                    (15, 1000, 1, 'Drug 25 mg tablet'),
                                    (20, 1000, 0, 'Drug 50 mg tablet');
            INSERT INTO concept_reference_source VALUES (1, 'CIEL');
            INSERT INTO concept VALUES (162169, 3, 11, 0, 'note-uuid');
            INSERT INTO concept VALUES (5622, 4, 11, 0, 'other-uuid');
            INSERT INTO concept VALUES (1065, 4, 11, 0, 'yes-uuid');
            INSERT INTO concept VALUES (1066, 4, 11, 0, 'no-uuid');
            INSERT INTO concept_reference_term VALUES (1, 1, '162169');
            INSERT INTO concept_reference_term VALUES (2, 1, '5622');
            INSERT INTO concept_reference_term VALUES (3, 1, '1065');
            INSERT INTO concept_reference_term VALUES (4, 1, '1066');
            INSERT INTO concept_reference_map VALUES (162169, 1, 1);
            INSERT INTO concept_reference_map VALUES (5622, 2, 1);
            INSERT INTO concept_reference_map VALUES (1065, 3, 1);
            INSERT INTO concept_reference_map VALUES (1066, 4, 1);
            """
        )
        conn.commit()
    finally:
        conn.close()
    return path


class CohortOverlayProjectionTests(unittest.TestCase):
    def test_openmrs_visit_groups_expiry_and_exact_products(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resolver = MOD.OpenMRSConceptResolver(_make_concept_sqlite(root / "dict.db"))
            patient = {"resourceType": "Patient", "id": "test", "gender": "female"}
            entries = [patient]
            for key, hour, visit in [("a", 11, "7"), ("b", 9, "7"), ("c", 10, "8"), ("d", 8, None)]:
                enc = {
                    "resourceType": "Encounter", "id": key, "type": [{"text": "Visit Note"}],
                    "period": {"start": f"2025-10-01T{hour:02}:00:00+03:00"},
                }
                if visit:
                    enc["partOf"] = {"identifier": {
                        "system": "https://openclinai.org/fhir/sid/openmrs-visit", "value": visit,
                    }}
                entries.append(enc)
            for idx, label in enumerate(("Drug 25 mg tablet", "Drug 50 mg tablet", "Drug")):
                entries.append({
                    "resourceType": "MedicationRequest", "id": f"rx-{idx}",
                    "encounter": {"reference": "Encounter/a"}, "status": "unknown",
                    "authoredOn": "2025-10-01",
                    "dispenseRequest": {"validityPeriod": {
                        "start": "2025-10-01T00:00:00+03:00", "end": "2025-10-30T23:59:59+03:00",
                    }},
                    "medicationCodeableConcept": {"text": label, "coding": [
                        {"system": MOD.CIEL_SYSTEM, "code": "1000"},
                    ]},
                })
            entries[-1]["dosageInstruction"] = [{
                "doseAndRate": [{"doseQuantity": {"system": MOD.CIEL_SYSTEM, "code": "1513", "value": 2}}],
                "timing": {"code": {"coding": [{"system": MOD.CIEL_SYSTEM, "code": "160862"}]}},
            }]
            entries.append({
                "resourceType": "Observation", "id": "note",
                "encounter": {"reference": "Encounter/a"}, "valueString": "Review.",
                "code": {"coding": [{"system": MOD.CIEL_SYSTEM, "code": "162169"}]},
            })
            entries.append({"resourceType": "Condition", "id": "c1",
                            "clinicalStatus": {"coding": [{"code": "inactive"}]},
                            "onsetDateTime": "2025-09-01", "abatementDateTime": "2025-10-01"})
            bundle = {"entry": [{"resource": r} for r in entries]}
            item = MOD.PatientInput("openmrs", root, root, None, {"patient_id": "openmrs-8"}, bundle)
            report = MOD.project_corpus([item], resolver, root, overlay=True, overlay_offset=1000)
            self.assertEqual(report["totals"]["notes"], 1)
            sql = (root / "openmrs-sandbox.sql").read_text()

            def rows(table):
                return [MOD._parse_mysql_tuple_line(line.split(" VALUES ", 1)[1])[0]
                        for line in sql.splitlines() if line.startswith(f"INSERT INTO {table} (")]

            visits = rows("visit")
            self.assertEqual(len(visits), 3)
            self.assertIn((501000, 8, 1, "2025-10-01 09:00:00", "2025-10-01 11:00:00"),
                          [v[:5] for v in visits])
            self.assertEqual({e[1] for e in rows("encounter")}, {8})
            self.assertEqual(sorted(e[8] for e in rows("encounter")), [501000, 501000, 501001, 501002])
            self.assertEqual(rows("orders")[0][5:8], ("2025-10-01 00:00:00", "2025-10-30 23:59:59", None))
            self.assertEqual(rows("drug_order")[-1][4:], ("2", "71", "93"))
            self.assertEqual([d[1:4] for d in rows("drug_order")], [
                (None, None, "Drug 25 mg tablet"), (20, None, None), (None, None, "Drug"),
            ])
            self.assertEqual(rows("conditions")[0][5], "2025-10-01 09:00:00")

    def test_legacy_code_needs_an_agreeing_label(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            resolver = MOD.OpenMRSConceptResolver(_make_concept_sqlite(Path(temp) / "dict.db"))
            coding = {"system": MOD.OPENMRS_BASE_URI + "/CodeSystem/openmrs-concept", "code": "1000"}
            self.assertIsNone(resolver.resolve({"coding": [coding], "text": "Different"})[0])
            self.assertEqual(resolver.resolve({"coding": [coding], "text": "DRUG"})[0].concept_id, 1000)

    def test_clean_plain_note_text_strips_bold_and_headings(self) -> None:
        raw = "## **Progress Note**\n\n**Subjective:** Taking all doses.\n### Plan\n- **Continue:** TLD."
        cleaned = MOD._clean_plain_note_text(raw)
        self.assertNotIn("**", cleaned)
        self.assertNotIn("#", cleaned)
        self.assertIn("Progress Note", cleaned)
        self.assertIn("Subjective: Taking all doses.", cleaned)

    def test_rejects_altered_variant(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError, "never 'altered'"):
                MOD.load_cfd_cohort_run_inputs(Path(td), variant="altered")

    def test_identity_fallback_restores_baseline_openmrs_uuid_and_identifier(self) -> None:
        overlay_pat = {
            "resourceType": "Patient",
            "id": "preview-openmrs-100",
            "identifier": [{"system": "https://openclinai.org/fhir/sid/synthetic", "value": "preview-openmrs-100"}],
            "name": [{"text": "Timon Sania Kirgiren", "given": ["Timon", "Sania"], "family": "Kirgiren"}],
        }
        baseline_pat = {
            "resourceType": "Patient",
            "id": "openmrs-100",
            "identifier": [
                {"system": MOD.OPENMRS_IDENTIFIER_SYSTEM, "value": "99AM-2"},
                {"system": MOD.PERSON_UUID_SYSTEM, "value": "dd5579f9-1691-11df-97a5-7038c432aabf"},
            ],
        }
        uuid_val, pid, chart, name = MOD._extract_patient_identity("openmrs-100", overlay_pat, baseline_pat)
        self.assertEqual(uuid_val, "dd5579f9-1691-11df-97a5-7038c432aabf")
        self.assertEqual(pid, 100)
        self.assertEqual(chart, "99AM-2")
        self.assertEqual(name, "Timon Sania Kirgiren")

    def test_load_and_project_overlay_emits_stopped_orders_clean_notes_and_safe_pks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            run_dir = root / "cohort-run"
            enr_dir = run_dir / "enriched"
            base_dir = root / "baseline"
            out_dir = root / "out"
            enr_dir.mkdir(parents=True)
            base_dir.mkdir(parents=True)

            note_b64 = base64.b64encode(b"**Progress Note**\n**Plan:** Stop RHZE.").decode("ascii")
            bundle = {
                "resourceType": "Bundle",
                "type": "collection",
                "entry": [
                    {
                        "resource": {
                            "resourceType": "Patient",
                            "id": "preview-openmrs-2222",
                            "gender": "female",
                            "birthDate": "1976-06-01",
                            "name": [{"text": "Elkana Jepnyango Kirior", "given": ["Elkana", "Jepnyango"], "family": "Kirior"}],
                            "identifier": [{"system": "https://openclinai.org/fhir/sid/synthetic", "value": "preview-openmrs-2222"}],
                        }
                    },
                    {
                        "resource": {
                            "resourceType": "Encounter",
                            "id": "enc-1",
                            "status": "finished",
                            "subject": {"reference": "Patient/preview-openmrs-2222"},
                            "period": {"start": "2025-10-19T09:00:00+03:00", "end": "2025-10-19T09:30:00+03:00"},
                        }
                    },
                    {
                        "resource": {
                            "resourceType": "MedicationRequest",
                            "id": "med-tb-stopped",
                            "status": "stopped",
                            "intent": "order",
                            "subject": {"reference": "Patient/preview-openmrs-2222"},
                            "encounter": {"reference": "Encounter/enc-1"},
                            "authoredOn": "2025-10-19",
                            "dispenseRequest": {"validityPeriod": {"start": "2025-10-19", "end": "2025-11-16"}},
                            "medicationCodeableConcept": {"text": "Rifampicin, isoniazid, pyrazinamide and ethambutol"},
                        }
                    },
                    {
                        "resource": {
                            "resourceType": "DocumentReference",
                            "id": "doc-1",
                            "status": "current",
                            "subject": {"reference": "Patient/preview-openmrs-2222"},
                            "date": "2025-10-19T17:00:00+03:00",
                            "context": {"encounter": [{"reference": "Encounter/enc-1"}]},
                            "content": [{"attachment": {"contentType": "text/plain", "data": note_b64}}],
                        }
                    },
                ],
            }
            baseline_bundle = {
                "resourceType": "Bundle",
                "type": "collection",
                "entry": [
                    {
                        "resource": {
                            "resourceType": "Patient",
                            "id": "openmrs-2222",
                            "identifier": [
                                {"system": MOD.OPENMRS_IDENTIFIER_SYSTEM, "value": "2221KT-4"},
                                {"system": MOD.PERSON_UUID_SYSTEM, "value": "dd74ffaa-1691-11df-97a5-7038c432aabf"},
                            ],
                        }
                    }
                ],
            }
            bp = enr_dir / "openmrs-2222.fhir.json"
            bp.write_text(json.dumps(bundle), encoding="utf-8")
            (base_dir / "openmrs-2222.fhir.json").write_text(json.dumps(baseline_bundle), encoding="utf-8")
            sha = hashlib.sha256(bp.read_bytes()).hexdigest()
            (run_dir / "manifest.json").write_text(
                json.dumps({"enriched/openmrs-2222.fhir.json": sha}), encoding="utf-8"
            )

            inputs = MOD.load_cfd_cohort_run_inputs(run_dir, variant="enriched", openmrs_baseline_dir=base_dir)
            self.assertEqual(len(inputs), 1)

            resolver = MOD.OpenMRSConceptResolver(_make_concept_sqlite(root / "dict.sqlite"))
            manifest = MOD.project_corpus(inputs, resolver, out_dir, overlay=True, source_release="test-overlay")
            self.assertEqual(manifest["patients"][0]["patient_uuid"], "dd74ffaa-1691-11df-97a5-7038c432aabf")
            self.assertEqual(manifest["patients"][0]["chart_number"], "2221KT-4")

            omrs_sql = (out_dir / "openmrs-sandbox.sql").read_text(encoding="utf-8")
            self.assertNotIn("DELETE FROM querystore_bootstrap_progress", omrs_sql)
            self.assertIn("VALUES (500000, 2222,", omrs_sql)
            self.assertIn("UPDATE person_name SET given_name='Elkana', middle_name='Jepnyango', family_name='Kirior', preferred=1", omrs_sql)
            self.assertIn("UPDATE patient_identifier SET preferred=1", omrs_sql)
            self.assertIn("'2025-11-16 09:00:00'", omrs_sql)
            self.assertIn("Progress Note\\nPlan: Stop RHZE.", omrs_sql)
            self.assertNotIn("**", omrs_sql)

            oe_sql = (out_dir / "openelis-sandbox.sql").read_text(encoding="utf-8")
            self.assertIn("DELETE FROM clinlims.electronic_order WHERE patient_id = v_pid;", oe_sql)
            self.assertIn("UPDATE clinlims.patient SET gender = 'F'", oe_sql)


if __name__ == "__main__":
    unittest.main()
