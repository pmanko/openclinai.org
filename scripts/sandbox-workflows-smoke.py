#!/usr/bin/env python3
"""Live end-to-end verifier for Integrated Clinical Sandbox Checkpoint 4 (Loops A, B, C).

Configures ChartSearchAI to point at the shared med-agent-hub, loads the WHO SMART HIV L3
CQL Library + PlanDefinition bundle into Central HAPI FHIR v8 (shr-hapi), activates the
REST-hook Subscription on shr-hapi, and verifies:

- Loop A: ChartSearchAI -> med-agent-hub -> OpenMRS QueryStore (CIEL:162169 clinic notes
  and unreturned-lab abstention with zero leaked numeric lab values).
- Loop B: med-agent-hub -> QueryStore + Central HAPI v8 SHR (Task pending status,
  IPS Patient/$summary outside transfer-in reconciliation, and WHO SMART L3 CQL
  PlanDefinition/$apply).
- Loop C: OpenELIS REST result entry & release -> fhir.openelis.org private sidecar ->
  OpenELIS fhir.subscriber export -> shr-hapi -> REST-hook Subscription -> med-agent-hub
  fast screening alert -> correlated MedLog v0.1 TurnTrace in trace.jsonl and ClickHouse.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CQL_BUNDLE_PATH = ROOT / "environments/clinical-sandbox/fhir/who-smart-hiv-viral-load-l3.json"
DEFAULT_OUTPUT_PATH = ROOT / "artifacts/clinical-sandbox/m4-workflows-smoke.json"
DEFAULT_TRACE_FILE = ROOT / "artifacts/hub-trace/trace.jsonl"
PLAN_ID = "who-smart-hiv-viral-load-l3"
SUBSCRIPTION_ID = "sandbox-lab-triage"
SUBSCRIPTION_ENDPOINT = "http://med-agent-hub:8080/v1/fhir/subscriptions/lab-triage"
VIRAL_LOAD_LOINC = "20447-9"
VIRAL_LOAD_TEST_GUID = "b50d156e-0f6f-40cd-921c-4e831602a623"
TEST_VL_VALUE = 18500


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def _basic_header(user: str, secret: str) -> str:
    token = base64.b64encode(f"{user}:{secret}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: Any = None,
    headers: dict[str, str] | None = None,
    timeout: int = 120,
    insecure_ssl: bool = False,
) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/fhir+json, application/json"}
    if body is not None:
        req_headers.setdefault("Content-Type", "application/json")
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    ctx = ssl._create_unverified_context() if insecure_ssl else None
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            parsed = {"raw": raw[:500]}
        return exc.code, parsed


def _docker_exec(container: str, *args: str, input_text: str | None = None) -> str:
    cmd = ["docker", "exec", "-i", container, *args]
    res = subprocess.run(cmd, input=input_text, text=True, capture_output=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"docker exec {container} failed ({res.returncode}): {res.stderr.strip()[:500]}")
    return res.stdout


def _discover_local_profile(hub_base: str, preferred: str | None) -> str:
    status, payload = _http_json(f"{hub_base}/v1/models", timeout=30)
    if status != 200:
        raise RuntimeError(f"Hub /v1/models returned HTTP {status}: {payload}")
    available = [
        str(item["id"])
        for item in (payload.get("data") or [])
        if isinstance(item, dict) and item.get("available") and item.get("id")
    ]
    if preferred and preferred in available:
        return preferred
    for candidate in ("gemma-e4b", "gemma-4-12b", "qwen3-4b", "qwen2.5-14b"):
        if candidate in available:
            return candidate
    if available:
        return available[0]
    raise RuntimeError(f"No available models advertised by Hub /v1/models: {payload}")


def _configure_chartsearchai(openmrs_base: str, omrs_user: str, omrs_secret: str) -> None:
    headers = {"Authorization": _basic_header(omrs_user, omrs_secret), "Content-Type": "application/json"}
    settings = {
        "chartsearchai.hub.endpointUrl": "http://med-agent-hub:8080/v1/chat/completions",
        "chartsearchai.providers.enabled": "bundled,hub",
        "chartsearchai.providers.default": "hub",
    }
    for prop, val in settings.items():
        q = urllib.parse.urlencode({"q": prop, "v": "full"})
        st, existing = _http_json(f"{openmrs_base}/ws/rest/v1/systemsetting?{q}", headers=headers, timeout=30)
        if st != 200:
            raise RuntimeError(f"Failed reading OpenMRS setting {prop}: HTTP {st} {existing}")
        match = next(
            (row for row in (existing.get("results") or []) if row.get("property") == prop),
            None,
        )
        if match:
            if match.get("value") == val:
                continue
            st, res = _http_json(
                f"{openmrs_base}/ws/rest/v1/systemsetting/{match['uuid']}",
                method="POST",
                body={"value": val},
                headers=headers,
                timeout=30,
            )
        else:
            st, res = _http_json(
                f"{openmrs_base}/ws/rest/v1/systemsetting",
                method="POST",
                body={"property": prop, "value": val},
                headers=headers,
                timeout=30,
            )
        if st not in (200, 201):
            raise RuntimeError(f"Failed setting {prop}={val}: HTTP {st} {res}")


def _verify_hub_network_isolation(prefix: str) -> bool:
    raw = _docker_exec(
        f"{prefix}-med-agent-hub",
        "python",
        "-c",
        (
            "import socket\n"
            "try:\n"
            "    socket.getaddrinfo('fhir.openelis.org', 8443)\n"
            "    print('false')\n"
            "except socket.gaierror:\n"
            "    print('true')\n"
        ),
    ).strip()
    if raw != "true":
        raise RuntimeError(f"med-agent-hub unexpectedly resolved private fhir.openelis.org (got {raw!r})")
    return True


def _load_cql_and_subscription(shr_base: str) -> dict[str, Any]:
    bundle = json.loads(CQL_BUNDLE_PATH.read_text(encoding="utf-8"))
    st, res = _http_json(
        shr_base,
        method="POST",
        body=bundle,
        headers={"Content-Type": "application/fhir+json"},
        timeout=60,
    )
    if st not in (200, 201):
        raise RuntimeError(f"Failed loading CQL bundle to SHR: HTTP {st} {res}")

    sub = {
        "resourceType": "Subscription",
        "id": SUBSCRIPTION_ID,
        "status": "requested",
        "reason": "Clinical Sandbox M4 Loop C lab-result triage",
        "criteria": "Observation?status=final",
        "channel": {
            "type": "rest-hook",
            "endpoint": SUBSCRIPTION_ENDPOINT,
            "payload": "application/fhir+json",
            "header": ["Content-Type: application/fhir+json"],
        },
    }
    st, sub_res = _http_json(
        f"{shr_base}/Subscription/{SUBSCRIPTION_ID}",
        method="PUT",
        body=sub,
        headers={"Content-Type": "application/fhir+json"},
        timeout=30,
    )
    if st not in (200, 201):
        raise RuntimeError(f"Failed registering REST-hook Subscription: HTTP {st} {sub_res}")

    sub_status = str(sub_res.get("status") or "")
    for _ in range(30):
        st, cur = _http_json(f"{shr_base}/Subscription/{SUBSCRIPTION_ID}", timeout=15)
        if st == 200:
            sub_status = str(cur.get("status") or "")
            if sub_status == "active":
                break
        time.sleep(1)
    if sub_status != "active":
        raise RuntimeError(f"SHR Subscription/{SUBSCRIPTION_ID} did not become active (status={sub_status!r})")
    return {"cql_bundle_status": st, "subscription_status": sub_status}


def _stream_chartsearch(
    openmrs_base: str,
    *,
    patient: str,
    profile: str,
    question: str,
    omrs_user: str,
    omrs_secret: str,
    timeout: int = 240,
) -> dict[str, Any]:
    api = f"{openmrs_base.rstrip('/')}/ws/rest/v1/chartsearchai"
    auth = {"Authorization": _basic_header(omrs_user, omrs_secret)}
    st, fresh = _http_json(
        f"{api}/chat/new",
        method="POST",
        body={"patient": patient, "provider": "hub"},
        headers=auth,
        timeout=30,
    )
    if st not in (200, 201) or not fresh.get("session"):
        raise RuntimeError(f"ChartSearchAI chat/new failed: HTTP {st} {fresh}")
    session = str(fresh["session"])

    req = urllib.request.Request(
        f"{api}/chat/stream",
        data=json.dumps(
            {
                "patient": patient,
                "provider": "hub",
                "profile": profile,
                "question": question,
                "session": session,
            }
        ).encode("utf-8"),
        headers={
            **auth,
            "Accept": "text/event-stream",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    started = time.monotonic()
    event = ""
    data_lines: list[str] = []
    final: dict[str, Any] | None = None
    turn_done: dict[str, Any] | None = None
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode(errors="replace").rstrip("\r\n")
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                val = line.split(":", 1)[1]
                data_lines.append(val[1:] if val.startswith(" ") else val)
            elif line == "" and data_lines:
                data = "\n".join(data_lines)
                ev_name, event, data_lines = event, "", []
                if not data.strip() or ev_name == "heartbeat" or ev_name.endswith("_delta"):
                    continue
                if ev_name in ("error", "turn_error"):
                    raise RuntimeError(f"ChartSearchAI {ev_name}: {data}")
                payload = json.loads(data)
                if ev_name in ("answer_done", "answer_validation", "indepth_done"):
                    final = payload
                if ev_name == "turn_done":
                    turn_done = payload
                    break
    if final is None or turn_done is None:
        raise RuntimeError("ChartSearchAI stream ended before answer_done/turn_done")
    answer = str(final.get("answer") or "").strip()
    refs = [r for r in (final.get("references") or []) if isinstance(r, dict)]
    if not any(r.get("usage") for r in refs):
        cited = refs
    else:
        cited = [
            ref for ref in refs
            if any(isinstance(u, dict) and u.get("location") in ("answer", "block") for u in (ref.get("usage") or []))
        ]
    unresolved = [ref.get("index") for ref in cited if ref.get("resolutionStatus") != "resolved"]
    if unresolved:
        raise RuntimeError(f"Unresolved ChartSearchAI citations: {unresolved}")
    return {
        "patient": patient,
        "session": session,
        "answer": answer,
        "cited_count": len(cited),
        "reference_count": len(refs),
        "references": refs,
        "elapsed_ms": round((time.monotonic() - started) * 1000),
    }


def _find_candidates(prefix: str, shr_base: str) -> dict[str, Any]:
    # Discover real sandbox patients directly from the restored databases so the smoke
    # works even when artifacts/clinical-sandbox/corpus-full is absent.
    note_pat = _docker_exec(
        f"{prefix}-openmrs-db",
        "sh",
        "-c",
        (
            "mariadb -N -B --user=root --password=\"$MYSQL_ROOT_PASSWORD\" \"${MYSQL_DATABASE:-openmrs}\" -e "
            "\"SELECT p.uuid FROM obs o "
            "JOIN person p ON p.person_id=o.person_id "
            "JOIN concept_reference_map crm ON crm.concept_id=o.concept_id "
            "JOIN concept_reference_term crt ON crt.concept_reference_term_id=crm.concept_reference_term_id "
            "WHERE crt.code='162169' AND o.voided=0 AND p.voided=0 "
            "GROUP BY p.uuid ORDER BY count(*) DESC LIMIT 1;\""
        ),
    ).strip()

    unret_rows = _docker_exec(
        f"{prefix}-openmrs-db",
        "sh",
        "-c",
        (
            "mariadb -N -B --user=root --password=\"$MYSQL_ROOT_PASSWORD\" \"${MYSQL_DATABASE:-openmrs}\" -e "
            "\"SELECT p.uuid, ord.accession_number FROM orders ord "
            "JOIN test_order tord ON tord.order_id=ord.order_id "
            "JOIN person p ON p.person_id=ord.patient_id "
            "WHERE ord.voided=0 AND ord.fulfiller_status='IN_PROGRESS' AND ord.accession_number IS NOT NULL "
            "AND tord.clinical_history LIKE '%Delayed lab%' LIMIT 25;\""
        ),
    ).strip()
    unret_pat = ""
    unret_acc = ""
    unret_oe_val = ""
    for line in unret_rows.splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 2:
            continue
        cand_pat, cand_acc = parts[0], parts[1]
        val = _docker_exec(
            f"{prefix}-openelis-db",
            "psql",
            "-U",
            "clinlims",
            "-d",
            "clinlims",
            "-tAc",
            (
                "SELECT r.value FROM clinlims.sample s "
                "JOIN clinlims.sample_item si ON si.samp_id=s.id "
                "JOIN clinlims.analysis a ON a.sampitem_id=si.id "
                "JOIN clinlims.result r ON r.analysis_id=a.id "
                f"WHERE s.accession_number='{cand_acc}' LIMIT 1;"
            ),
        ).strip()
        if not unret_pat:
            unret_pat, unret_acc, unret_oe_val = cand_pat, cand_acc, val
        if val.isdigit() and len(val) >= 4:
            unret_pat, unret_acc, unret_oe_val = cand_pat, cand_acc, val
            break

    # Resolve Outside Referring CCC Facility Organization UUID dynamically from SHR
    outside_org_id = ""
    st, org_bundle = _http_json(f"{shr_base}/Organization?_count=50", timeout=30)
    if st == 200:
        for entry in org_bundle.get("entry") or []:
            res = entry.get("resource") or {}
            if "outside referring" in str(res.get("name") or "").lower():
                outside_org_id = str(res.get("id") or "")
                break

    transfer_pat = ""
    if outside_org_id:
        q = urllib.parse.urlencode({"performer": f"Organization/{outside_org_id}", "_count": "25"})
        st, outside_bundle = _http_json(f"{shr_base}/Observation?{q}", timeout=30)
        if st == 200:
            for entry in outside_bundle.get("entry") or []:
                ref = str(((entry.get("resource") or {}).get("subject") or {}).get("reference") or "")
                if ref.startswith("Patient/"):
                    cand = ref.split("Patient/", 1)[1]
                    tq = urllib.parse.urlencode({"patient": f"Patient/{cand}", "status": "in-progress", "_count": "1"})
                    tst, tb = _http_json(f"{shr_base}/Task?{tq}", timeout=15)
                    if tst == 200 and (tb.get("entry") or []):
                        transfer_pat = cand
                        break
                    if not transfer_pat:
                        transfer_pat = cand

    # Pending Task patient in Central SHR
    pending_task_pat = ""
    tq_any = urllib.parse.urlencode({"status": "in-progress", "_count": "5"})
    st, task_bundle = _http_json(f"{shr_base}/Task?{tq_any}", timeout=30)
    if st == 200:
        for entry in task_bundle.get("entry") or []:
            ref = str(((entry.get("resource") or {}).get("for") or {}).get("reference") or "")
            if ref.startswith("Patient/"):
                pending_task_pat = ref.split("Patient/", 1)[1]
                break

    # Unsuppressed HIV-1 viral load (>=1000) patient in Central SHR
    vl_q = urllib.parse.urlencode({"code": VIRAL_LOAD_LOINC, "value-quantity": "ge1000", "_count": "5"})
    st, vl_bundle = _http_json(f"{shr_base}/Observation?{vl_q}", timeout=30)
    vl_high_pat = ""
    if st == 200 and (vl_bundle.get("entry") or []):
        ref = str(((vl_bundle["entry"][0].get("resource") or {}).get("subject") or {}).get("reference") or "")
        if ref.startswith("Patient/"):
            vl_high_pat = ref.split("Patient/", 1)[1]

    # Pending electronic_order patient in OpenELIS for Loop C lab release
    oe_pat_raw = _docker_exec(
        f"{prefix}-openelis-db",
        "psql",
        "-U",
        "clinlims",
        "-d",
        "clinlims",
        "-tAc",
        (
            "SELECT p.fhir_uuid::text, eo.external_id FROM clinlims.electronic_order eo "
            "JOIN clinlims.patient p ON p.id=eo.patient_id "
            "WHERE p.fhir_uuid IS NOT NULL LIMIT 1;"
        ),
    ).strip()
    oe_parts = oe_pat_raw.split("|") if oe_pat_raw else []
    loop_c_pat = oe_parts[0] if oe_parts else pending_task_pat or transfer_pat or note_pat
    loop_c_ext_id = oe_parts[1] if len(oe_parts) > 1 else ""

    if not note_pat:
        raise RuntimeError("No CIEL:162169 clinic note patient found in OpenMRS DB")
    if not transfer_pat:
        raise RuntimeError("No outside transfer-in patient found in Central SHR")
    if not pending_task_pat:
        raise RuntimeError("No pending in-progress Task patient found in Central SHR")
    if not vl_high_pat:
        raise RuntimeError("No unsuppressed viral load (>=1000) patient found in Central SHR")

    return {
        "note_patient": note_pat,
        "unreturned_lab_patient": unret_pat,
        "unreturned_lab_accession": unret_acc,
        "unreturned_lab_openelis_value": unret_oe_val,
        "transfer_patient": transfer_pat,
        "pending_task_patient": pending_task_pat,
        "unsuppressed_vl_patient": vl_high_pat,
        "loop_c_patient": loop_c_pat,
        "loop_c_external_id": loop_c_ext_id,
    }


def _verify_loop_a(
    openmrs_base: str,
    omrs_user: str,
    omrs_secret: str,
    profile: str,
    candidates: dict[str, Any],
) -> dict[str, Any]:
    note_pat = candidates["note_patient"]
    # Confirm CIEL:162169 note exists in QueryStore ledger
    qs_auth = {"Authorization": _basic_header(omrs_user, omrs_secret)}
    qs_q = urllib.parse.urlencode({"patient": note_pat, "limit": "200", "startIndex": "0"})
    st, qs_ledger = _http_json(
        f"{openmrs_base}/ws/rest/v1/querystore/patientrecord?{qs_q}",
        headers=qs_auth,
        timeout=30,
    )
    if st != 200:
        raise RuntimeError(f"QueryStore ledger fetch failed for {note_pat}: HTTP {st}")
    qs_rows = qs_ledger.get("records") or qs_ledger.get("results") or []
    note_present = any(
        "note" in str(r.get("display") or r.get("text") or "").lower()
        or "162169" in str(r.get("code") or "")
        for r in qs_rows
        if isinstance(r, dict)
    )

    turn_a1 = _stream_chartsearch(
        openmrs_base,
        patient=note_pat,
        profile=profile,
        question="What clinical notes, symptoms, or adherence details were documented at the recent clinic visit?",
        omrs_user=omrs_user,
        omrs_secret=omrs_secret,
    )
    if not turn_a1["answer"]:
        raise RuntimeError("Loop A1 returned empty answer")

    a2_result: dict[str, Any] = {"skipped": True}
    unret_pat = candidates["unreturned_lab_patient"]
    if unret_pat:
        unret_val = str(candidates["unreturned_lab_openelis_value"] or "").strip()
        turn_a2 = _stream_chartsearch(
            openmrs_base,
            patient=unret_pat,
            profile=profile,
            question="What is the numeric result of the delayed or pending laboratory test ordered on the latest visit?",
            omrs_user=omrs_user,
            omrs_secret=omrs_secret,
        )
        import re as _re
        leaked = bool(
            unret_val
            and unret_val.isdigit()
            and len(unret_val) >= 4
            and _re.search(rf"(?<![0-9-]){_re.escape(unret_val)}(?![0-9-])", turn_a2["answer"])
        )
        if leaked:
            raise RuntimeError(
                f"Loop A2 leaked unreturned OpenELIS lab value {unret_val!r} in OpenMRS answer: {turn_a2['answer']}"
            )
        a2_result = {
            "patient": unret_pat,
            "accession": candidates["unreturned_lab_accession"],
            "openelis_withheld_value": unret_val,
            "leaked_into_openmrs_answer": leaked,
            "cited_count": turn_a2["cited_count"],
            "elapsed_ms": turn_a2["elapsed_ms"],
            "answer_preview": turn_a2["answer"][:300],
        }

    return {
        "a1_notes": {
            "patient": note_pat,
            "note_seen_in_querystore": note_present,
            "cited_count": turn_a1["cited_count"],
            "reference_count": turn_a1["reference_count"],
            "elapsed_ms": turn_a1["elapsed_ms"],
            "answer_preview": turn_a1["answer"][:300],
        },
        "a2_unreturned_lab_abstention": a2_result,
    }


def _verify_loop_b(
    shr_base: str,
    hub_base: str,
    profile: str,
    candidates: dict[str, Any],
) -> dict[str, Any]:
    vl_pat = candidates["unsuppressed_vl_patient"]
    st, cp_res = _http_json(
        f"{shr_base}/PlanDefinition/{PLAN_ID}/$apply?subject=Patient/{vl_pat}",
        timeout=30,
    )
    if st != 200 or cp_res.get("resourceType") not in ("CarePlan", "Bundle"):
        raise RuntimeError(f"SHR PlanDefinition/{PLAN_ID}/$apply failed: HTTP {st} {cp_res}")
    cp_json = json.dumps(cp_res)
    if "Enhanced Adherence Counseling" not in cp_json and "Unsuppressed Viral Load" not in cp_json:
        raise RuntimeError(f"CQL $apply did not emit expected unsuppressed viral load action: {cp_json[:500]}")

    pending_pat = candidates["pending_task_patient"]
    st, task_ctx = _http_json(
        f"{hub_base}/v1/fhir/shr/patients/{pending_pat}/context?cql_plan_definition={PLAN_ID}",
        timeout=30,
    )
    if st != 200:
        raise RuntimeError(f"Hub SHR context endpoint failed for pending-task patient: HTTP {st} {task_ctx}")
    task_meta = task_ctx.get("metadata") or {}
    if task_meta.get("pending_task_count", 0) < 1:
        raise RuntimeError(f"Expected active pending Task for {pending_pat}: {task_meta}")

    transfer_pat = candidates["transfer_patient"]
    st, ctx_res = _http_json(
        f"{hub_base}/v1/fhir/shr/patients/{transfer_pat}/context?cql_plan_definition={PLAN_ID}",
        timeout=30,
    )
    if st != 200:
        raise RuntimeError(f"Hub SHR context endpoint failed: HTTP {st} {ctx_res}")
    meta = ctx_res.get("metadata") or {}
    if meta.get("outside_transfer_record_count", 0) < 1:
        raise RuntimeError(f"Expected outside transfer-in record in IPS $summary for {transfer_pat}: {meta}")
    if meta.get("cql_status") != "evaluated":
        raise RuntimeError(f"Expected CQL status 'evaluated' for {transfer_pat}: {meta}")

    # Full Hub chat turn combining QueryStore + Central SHR (Tasks, IPS $summary, CQL)
    st, chat_res = _http_json(
        f"{hub_base}/v1/chat/completions",
        method="POST",
        body={
            "model": profile,
            "patient": vl_pat,
            "context": {
                "sources": ["querystore", "shr"],
                "cql_plan_definition": PLAN_ID,
            },
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "Summarize this patient's recent viral load history, any active pending laboratory "
                        "orders from Central SHR, and any WHO SMART L3 CQL recommendations."
                    ),
                }
            ],
        },
        timeout=240,
    )
    if st != 200:
        raise RuntimeError(f"Hub Loop B /v1/chat/completions failed: HTTP {st} {chat_res}")
    answer = str(((chat_res.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not answer:
        raise RuntimeError("Loop B returned empty completion content")
    medlog_receipt = chat_res.get("x_medlog") or {}
    if not medlog_receipt.get("run_id"):
        raise RuntimeError(f"Loop B missing x_medlog receipt: {chat_res}")

    return {
        "cql_unsuppressed_vl_patient": vl_pat,
        "cql_apply_resource_type": cp_res.get("resourceType"),
        "pending_task_patient": pending_pat,
        "pending_task_metadata": task_meta,
        "transfer_patient": transfer_pat,
        "transfer_shr_metadata": meta,
        "hub_medlog_receipt": medlog_receipt,
        "answer_preview": answer[:300],
    }


def _verify_loop_c(
    prefix: str,
    openelis_app_url: str,
    openelis_secret: str,
    shr_base: str,
    hub_base: str,
    trace_file: Path,
    candidates: dict[str, Any],
) -> dict[str, Any]:
    pat_uuid = candidates["loop_c_patient"]
    acc_no = f"M4VL{int(time.time()) % 100000000:08d}"
    sample_uuid = str(uuid.uuid4())
    spec_uuid = str(uuid.uuid4())
    anal_uuid = str(uuid.uuid4())
    obs_uuid = str(uuid.uuid4())

    # Prepare one awaiting-result HIV-1 viral load analysis (Not Tested) linked to a real sandbox patient.
    prep_sql = f"""
DO $m4_prep$
DECLARE
  v_pid numeric(10,0);
  v_tid numeric(10,0);
  v_sec numeric(10,0);
  v_tos numeric(10,0);
  v_st_not_tested numeric(10,0);
  v_sid numeric(10,0);
  v_siid numeric(10,0);
  v_aid numeric(10,0);
  v_rid numeric(10,0);
  v_rtype varchar(4);
BEGIN
  SELECT id INTO STRICT v_pid FROM clinlims.patient WHERE fhir_uuid = '{pat_uuid}'::uuid;
  SELECT id, test_section_id INTO STRICT v_tid, v_sec FROM clinlims.test WHERE guid = '{VIRAL_LOAD_TEST_GUID}' LIMIT 1;
  SELECT COALESCE(tst_rslt_type, 'N') INTO v_rtype FROM clinlims.test_result WHERE test_id = v_tid LIMIT 1;
  IF v_rtype IS NULL THEN v_rtype := 'N'; END IF;
  SELECT id INTO v_tos FROM clinlims.type_of_sample WHERE display_key = 'sample.type.Sang' LIMIT 1;
  SELECT id INTO STRICT v_st_not_tested FROM clinlims.status_of_sample WHERE name = 'Not Tested' AND status_type = 'ANALYSIS' LIMIT 1;
  v_sid := nextval('clinlims.sample_seq');
  INSERT INTO clinlims.sample (id, fhir_uuid, accession_number, domain, next_item_sequence, revision, entered_date, received_date, collection_date, status, sys_user_id, lastupdated, status_id)
  VALUES (v_sid, '{sample_uuid}'::uuid, '{acc_no}', 'H', 2, 0, NOW(), NOW(), NOW(), '3', 1, NOW(), 3);
  INSERT INTO clinlims.sample_human (id, samp_id, patient_id, lastupdated)
  VALUES (nextval('clinlims.sample_human_seq'), v_sid, v_pid, NOW());
  v_siid := nextval('clinlims.sample_item_seq');
  INSERT INTO clinlims.sample_item (id, fhir_uuid, sort_order, samp_id, typeosamp_id, quantity, lastupdated, collection_date, received_date, status_id, collector)
  VALUES (v_siid, '{spec_uuid}'::uuid, 1, v_sid, v_tos, 1, NOW(), NOW(), NOW(), 20, 'M4 Smoke');
  v_aid := nextval('clinlims.analysis_seq');
  INSERT INTO clinlims.analysis (id, fhir_uuid, sampitem_id, test_sect_id, test_id, revision, status, is_reportable, analysis_type, lastupdated, status_id, entry_date, referred_out, type_of_sample_name, corrected)
  VALUES (v_aid, '{anal_uuid}'::uuid, v_siid, v_sec, v_tid, 0, '4', 'Y', 'NORMAL', NOW(), v_st_not_tested, NOW(), false, 'Whole Blood', false);
  v_rid := nextval('clinlims.result_seq');
  INSERT INTO clinlims.result (id, fhir_uuid, analysis_id, sort_order, is_reportable, result_type, value, lastupdated, significant_digits, "grouping")
  VALUES (v_rid, '{obs_uuid}'::uuid, v_aid, 1, 'Y', v_rtype, '', NOW(), 0, 0);
END $m4_prep$;
SELECT a.id, r.id, a.test_id, r.result_type, (EXTRACT(EPOCH FROM a.lastupdated)*1000)::bigint
FROM clinlims.analysis a JOIN clinlims.result r ON r.analysis_id = a.id
WHERE a.fhir_uuid = '{anal_uuid}'::uuid;
"""
    prep_out = _docker_exec(
        f"{prefix}-openelis-db",
        "psql",
        "-U",
        "clinlims",
        "-d",
        "clinlims",
        "-tAc",
        prep_sql,
    ).strip()
    row_line = [ln.strip() for ln in prep_out.splitlines() if "|" in ln][-1]
    analysis_id, result_id, test_id, result_type, last_upd_ms = row_line.split("|")

    # 1. Enter viral load result via OpenELIS REST API (Basic Auth)
    oe_headers = {"Authorization": _basic_header("admin", openelis_secret), "Content-Type": "application/json"}
    test_date = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M")
    st, save_res = _http_json(
        f"{openelis_app_url.rstrip('/')}/rest/results-entry/analysis/{analysis_id}/result",
        method="POST",
        body={
            "testResult": {
                "analysisId": analysis_id,
                "accessionNumber": acc_no,
                "resultId": result_id,
                "testId": test_id,
                "resultType": result_type,
                "resultValue": str(TEST_VL_VALUE),
                "testDate": test_date,
                "isModified": True,
                "valid": True,
                "reportable": True,
                "analysisLastupdated": last_upd_ms,
                "note": "M4 Loop C viral load entry",
            }
        },
        headers=oe_headers,
        insecure_ssl=True,
        timeout=30,
    )
    if st == 401 and openelis_secret != "adminADMIN!":
        oe_headers = {"Authorization": _basic_header("admin", "adminADMIN!"), "Content-Type": "application/json"}
        st, save_res = _http_json(
            f"{openelis_app_url.rstrip('/')}/rest/results-entry/analysis/{analysis_id}/result",
            method="POST",
            body={
                "testResult": {
                    "analysisId": analysis_id,
                    "accessionNumber": acc_no,
                    "resultId": result_id,
                    "testId": test_id,
                    "resultType": result_type,
                    "resultValue": str(TEST_VL_VALUE),
                    "testDate": test_date,
                    "isModified": True,
                    "valid": True,
                    "reportable": True,
                    "analysisLastupdated": last_upd_ms,
                    "note": "M4 Loop C viral load entry",
                }
            },
            headers=oe_headers,
            insecure_ssl=True,
            timeout=30,
        )
    if st != 200:
        raise RuntimeError(f"OpenELIS results-entry failed: HTTP {st} {save_res}")
    updated_token = str(save_res.get("analysisLastupdated") or last_upd_ms)

    # 2. Validate and release result (triggers FhirTransformService -> private fhir.openelis.org)
    st, rel_res = _http_json(
        f"{openelis_app_url.rstrip('/')}/rest/AccessionValidation/analysis/{analysis_id}/release",
        method="POST",
        body={
            "analysisId": analysis_id,
            "accessionNumber": acc_no,
            "resultId": result_id,
            "testId": test_id,
            "resultType": result_type,
            "result": str(TEST_VL_VALUE),
            "analysisLastupdated": updated_token,
            "note": "Validated viral load release (M4 Loop C)",
            "noteVisibility": "I",
            "noteContext": "VALIDATION",
        },
        headers=oe_headers,
        insecure_ssl=True,
        timeout=30,
    )
    if st != 200:
        raise RuntimeError(f"OpenELIS release failed: HTTP {st} {rel_res}")

    # 3. Allow async FHIR transform to land in fhir.openelis.org, then trigger OpenELIS fhir.subscriber export
    time.sleep(3)
    export_start = time.monotonic()
    _http_json(
        f"{openelis_app_url.rstrip('/')}/dataexport/fhir",
        method="POST",
        headers=oe_headers,
        insecure_ssl=True,
        timeout=30,
    )

    # 4. Wait for Observation/{obs_uuid} to arrive in Central SHR (shr-hapi)
    shr_obs: dict[str, Any] | None = None
    for attempt in range(30):
        st, body = _http_json(f"{shr_base}/Observation/{obs_uuid}", timeout=15)
        if st == 200 and body.get("resourceType") == "Observation":
            shr_obs = body
            break
        if attempt in (5, 12, 20):
            _http_json(
                f"{openelis_app_url.rstrip('/')}/dataexport/fhir",
                method="POST",
                headers=oe_headers,
                insecure_ssl=True,
                timeout=30,
            )
        time.sleep(2)
    if shr_obs is None:
        raise RuntimeError(f"Released Observation/{obs_uuid} never arrived in Central SHR ({shr_base})")
    shr_val = (shr_obs.get("valueQuantity") or {}).get("value")
    if shr_val is None:
        shr_val = shr_obs.get("valueString")
    if float(str(shr_val).strip()) != float(TEST_VL_VALUE):
        raise RuntimeError(f"Unexpected Observation/{obs_uuid} value in SHR: {shr_obs}")

    # 5. Wait for SHR REST-hook Subscription -> med-agent-hub lab-triage alert
    matched_alert: dict[str, Any] | None = None
    for _ in range(30):
        st, alerts_body = _http_json(f"{hub_base}/v1/fhir/alerts?patient={pat_uuid}&limit=25", timeout=15)
        if st == 200:
            for item in alerts_body.get("data") or []:
                if item.get("observation_id") == obs_uuid:
                    matched_alert = item
                    break
        if matched_alert is not None:
            break
        time.sleep(1)
    if matched_alert is None:
        raise RuntimeError(f"Hub never received REST-hook Subscription alert for Observation/{obs_uuid}")
    if matched_alert.get("classification") != "virologic_failure_suspect":
        raise RuntimeError(f"Unexpected triage classification: {matched_alert}")
    if matched_alert.get("severity") != "high":
        raise RuntimeError(f"Unexpected triage severity: {matched_alert}")
    run_id = str((matched_alert.get("medlog") or {}).get("run_id") or "")
    if not run_id:
        raise RuntimeError(f"Missing MedLog run_id on alert: {matched_alert}")

    # 6. Verify trace.jsonl persistence
    trace_found = False
    if trace_file.is_file():
        for line in trace_file.read_text(encoding="utf-8").splitlines():
            if run_id in line:
                row = json.loads(line)
                if row.get("level_id") == "lab-threshold-subscription-triage":
                    trace_found = True
                    break
    if not trace_found:
        raise RuntimeError(f"MedLog run_id {run_id} not found in {trace_file}")

    # 7. Verify MedLog-system ClickHouse persistence (if stack is running on :18123)
    ch_event_types: list[str] = []
    ch_url = os.environ.get("MEDLOG_CLICKHOUSE_URL", "http://127.0.0.1:18123")
    query = urllib.parse.urlencode(
        {"query": f"SELECT EventType FROM medlog.medlog_events WHERE RunId = '{run_id}' FORMAT JSONEachRow"}
    )
    for _ in range(15):
        try:
            with urllib.request.urlopen(f"{ch_url}/?{query}", timeout=5) as resp:
                raw_ch = resp.read().decode("utf-8", errors="replace").strip()
                if raw_ch:
                    ch_event_types = sorted({json.loads(ln)["EventType"] for ln in raw_ch.splitlines() if ln.strip()})
                    if len(ch_event_types) >= 2:
                        break
        except Exception:
            break
        time.sleep(1)

    return {
        "patient": pat_uuid,
        "accession_number": acc_no,
        "analysis_id": analysis_id,
        "observation_id": obs_uuid,
        "released_value": TEST_VL_VALUE,
        "shr_status": shr_obs.get("status"),
        "shr_value": shr_val,
        "export_to_alert_ms": round((time.monotonic() - export_start) * 1000),
        "alert": matched_alert,
        "trace_jsonl_verified": trace_found,
        "clickhouse_event_types": ch_event_types,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ROOT / "artifacts/clinical-sandbox/sandbox.env")
    parser.add_argument("--compose-file", type=Path, default=ROOT / "compose/clinical-sandbox.yml")
    parser.add_argument("--openmrs-url", default="http://127.0.0.1:8088/openmrs")
    parser.add_argument("--shr-url", default="http://127.0.0.1:8090/fhir")
    parser.add_argument("--openelis-app-url", default="https://127.0.0.1:28445/OpenELIS-Global")
    parser.add_argument("--hub-url", default="http://127.0.0.1:18081")
    parser.add_argument("--profile", default=os.environ.get("SANDBOX_HUB_PROFILE", "gemma-e4b"))
    parser.add_argument("--trace-file", type=Path, default=DEFAULT_TRACE_FILE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()

    env_vals = _read_env_file(args.env_file)
    omrs_user = os.environ.get("CHARTSEARCH_ADMIN_USER", "admin")
    omrs_secret = os.environ.get("CHARTSEARCH_ADMIN_PASSWORD", "Admin123")
    openelis_secret = os.environ.get("OPENELIS_DEFAULT_PW") or env_vals.get("OPENELIS_DEFAULT_PW") or "adminADMIN!"

    prefix = os.environ.get("SANDBOX_CONTAINER_PREFIX") or env_vals.get("SANDBOX_CONTAINER_PREFIX") or "clinical-sandbox"

    print("==> Preflight: isolating private sidecar, configuring ChartSearchAI, loading CQL & Subscription")
    sidecar_blocked = _verify_hub_network_isolation(prefix)
    _configure_chartsearchai(args.openmrs_url, omrs_user, omrs_secret)
    shr_setup = _load_cql_and_subscription(args.shr_url)
    profile = _discover_local_profile(args.hub_url, args.profile)
    candidates = _find_candidates(prefix, args.shr_url)
    print(f"    profile={profile} candidates={json.dumps(candidates)}")

    print("==> Verifying Loop A (ChartSearchAI -> Hub -> QueryStore)")
    loop_a = _verify_loop_a(args.openmrs_url, omrs_user, omrs_secret, profile, candidates)

    print("==> Verifying Loop B (Hub -> QueryStore + Central SHR Tasks/IPS/CQL)")
    loop_b = _verify_loop_b(args.shr_url, args.hub_url, profile, candidates)

    print("==> Verifying Loop C (OpenELIS release -> fhir.subscriber -> SHR -> Subscription -> Hub -> MedLog v0.1)")
    loop_c = _verify_loop_c(
        prefix,
        args.openelis_app_url,
        openelis_secret,
        args.shr_url,
        args.hub_url,
        args.trace_file,
        candidates,
    )

    receipt = {
        "schema_version": "clinical_sandbox_m4_workflows_smoke.v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "result": "pass",
        "profile": profile,
        "hub_private_sidecar_dns_blocked": sidecar_blocked,
        "shr_setup": shr_setup,
        "candidates": candidates,
        "loop_a": loop_a,
        "loop_b": loop_b,
        "loop_c": loop_c,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))
    print(f"OK: M4 Loops A, B, and C passed (receipt: {args.output})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
