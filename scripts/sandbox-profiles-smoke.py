#!/usr/bin/env python3
"""Verify opt-in --profile ips and --profile analytics overlays on the clinical sandbox."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from typing import Any
import urllib.error
import urllib.request

DEFAULT_TRANSFER_PATIENT_ID = "dd66e09a-1691-11df-97a5-7038c432aabf"


def _http_get(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
) -> tuple[int, dict[str, str], str]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp_headers = {k.lower(): v for k, v in resp.headers.items()}
        return resp.status, resp_headers, resp.read().decode("utf-8", errors="replace")


def _http_post_empty(url: str, *, timeout: int = 60) -> tuple[int, str]:
    req = urllib.request.Request(url, data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def _compose_base(env_file: Path, compose_file: Path, profiles: list[str]) -> list[str]:
    cmd = ["docker", "compose", "--env-file", str(env_file), "-f", str(compose_file)]
    for profile in profiles:
        cmd.extend(["--profile", profile])
    return cmd


def check_common(compose: list[str]) -> dict[str, Any]:
    ps_raw = subprocess.check_output([*compose, "ps", "--format", "json"], text=True)
    rows = [json.loads(line) for line in ps_raw.splitlines() if line.strip()]
    services = sorted({row.get("Service", "") for row in rows})
    non_loopback = []
    for row in rows:
        for pub in row.get("Publishers") or []:
            url = pub.get("URL") or ""
            published = pub.get("PublishedPort") or 0
            if published and url != "127.0.0.1":
                non_loopback.append((row.get("Service"), url, published))
    assert not non_loopback, f"Non-loopback published ports detected: {non_loopback}"

    hub_probe_raw = subprocess.check_output(
        [
            *compose,
            "exec",
            "-T",
            "med-agent-hub",
            "python",
            "-c",
            (
                "import json, socket, urllib.request\n"
                "res = {}\n"
                "with urllib.request.urlopen('http://shr-hapi:8080/fhir/metadata', timeout=10) as r:\n"
                "    res['shr_status'] = r.status\n"
                "try:\n"
                "    socket.getaddrinfo('fhir.openelis.org', 8443)\n"
                "    res['sidecar_dns_blocked'] = False\n"
                "except socket.gaierror:\n"
                "    res['sidecar_dns_blocked'] = True\n"
                "print(json.dumps(res))\n"
            ),
        ],
        text=True,
    ).strip()
    hub_probe = json.loads(hub_probe_raw)
    assert hub_probe["shr_status"] == 200, hub_probe
    assert hub_probe["sidecar_dns_blocked"] is True, hub_probe
    return {
        "running_services": services,
        "non_loopback_ports": non_loopback,
        "med_agent_hub": hub_probe,
    }


def check_ips_profile(
    compose: list[str],
    *,
    ips_port: int,
    shr_port: int,
    patient_id: str,
) -> dict[str, Any]:
    ips_base = f"http://127.0.0.1:{ips_port}"
    shr_base = f"http://127.0.0.1:{shr_port}/fhir"

    root_status, _, _ = _http_get(f"{ips_base}/")
    assert root_status == 200, f"WAHS IPS / returned {root_status}"

    env_source = ""
    try:
        env_status, _, env_js = _http_get(f"{ips_base}/window.env.js")
        expected_fhir = f'VITE_INTERMEDIATE_FHIR_SERVER_BASE: "{shr_base}"'
        if env_status == 200 and expected_fhir in env_js:
            env_source = "window.env.js"
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    if not env_source:
        grep_res = subprocess.run(
            [*compose, "exec", "-T", "wahs-ips", "grep", "-r", "-l", shr_base, "/opt/app/build/client"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert grep_res.returncode == 0 and grep_res.stdout.strip(), (
            f"Expected {shr_base!r} baked into /opt/app/build/client (prod-dynamic build); got rc={grep_res.returncode}"
        )
        env_source = "vite_build_inline"

    viewer_status, _, _ = _http_get(f"{ips_base}/ips")
    assert viewer_status == 200, f"WAHS IPS /ips returned {viewer_status}"

    summary_status, summary_headers, summary_body = _http_get(
        f"{shr_base}/Patient/{patient_id}/$summary",
        headers={
            "Accept": "application/fhir+json",
            "Origin": ips_base,
        },
        timeout=60,
    )
    assert summary_status == 200, f"SHR $summary returned {summary_status}"
    acao = summary_headers.get("access-control-allow-origin", "")
    assert acao in ("*", ips_base), f"Unexpected CORS ACAO header on SHR $summary: {acao!r}"
    bundle = json.loads(summary_body)
    assert bundle.get("resourceType") == "Bundle" and bundle.get("type") == "document", bundle.get("type")
    entries = bundle.get("entry") or []
    assert entries and entries[0].get("resource", {}).get("resourceType") == "Composition"

    in_container_raw = subprocess.check_output(
        [
            *compose,
            "exec",
            "-T",
            "wahs-ips",
            "node",
            "-e",
            (
                "const dns = require('node:dns').promises;"
                "(async () => {"
                "  const res = await fetch('http://shr-hapi:8080/fhir/metadata');"
                "  let blocked = false;"
                "  try { await dns.lookup('fhir.openelis.org'); } catch { blocked = true; }"
                "  console.log(JSON.stringify({shr_status: res.status, sidecar_dns_blocked: blocked}));"
                "})();"
            ),
        ],
        text=True,
    ).strip()
    in_container = json.loads(in_container_raw)
    assert in_container["shr_status"] == 200, in_container
    assert in_container["sidecar_dns_blocked"] is True, in_container

    return {
        "root_status": root_status,
        "fhir_base_source": env_source,
        "fhir_base": shr_base,
        "ips_route_status": viewer_status,
        "summary_status": summary_status,
        "summary_entry_count": len(entries),
        "summary_cors_allow_origin": acao,
        "in_container_probe": in_container,
    }


def _beeline_query(compose: list[str], sql: str) -> list[str]:
    out = subprocess.check_output(
        [
            *compose,
            "exec",
            "-T",
            "spark-thriftserver",
            "beeline",
            "-u",
            "jdbc:hive2://localhost:10000/openelis",
            "--silent=true",
            "--outputformat=tsv2",
            "-e",
            sql,
        ],
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def check_analytics_profile(
    compose: list[str],
    *,
    data_pipes_port: int,
    superset_port: int,
    gateway_port: int,
    ui_port: int,
    expected_patient_count: int,
    skip_data_pipes_run: bool,
    run_timeout_seconds: int,
) -> dict[str, Any]:
    dp_base = f"http://127.0.0.1:{data_pipes_port}"
    superset_base = f"http://127.0.0.1:{superset_port}"
    gw_base = f"http://127.0.0.1:{gateway_port}"
    ui_base = f"http://127.0.0.1:{ui_port}"

    # 1. FHIR Data Pipes health + internal boundary check
    dp_health_status, _, dp_health_raw = _http_get(f"{dp_base}/actuator/health")
    assert dp_health_status == 200, f"Data Pipes health returned {dp_health_status}"
    dp_health = json.loads(dp_health_raw)
    assert dp_health.get("status") == "UP", dp_health

    dp_status_code, _, dp_status_raw = _http_get(f"{dp_base}/status")
    assert dp_status_code == 200, f"Data Pipes /status returned {dp_status_code}"

    dp_probe_raw = subprocess.check_output(
        [
            *compose,
            "exec",
            "-T",
            "fhir-data-pipes",
            "python3",
            "-c",
            (
                "import json, os, socket, urllib.request\n"
                "res = {'fhir_server_url': os.environ.get('FHIRDATA_FHIRSERVERURL'),"
                " 'resource_list': os.environ.get('FHIRDATA_RESOURCELIST')}\n"
                "with urllib.request.urlopen('http://shr-hapi:8080/fhir/metadata', timeout=10) as r:\n"
                "    res['shr_status'] = r.status\n"
                "try:\n"
                "    socket.getaddrinfo('fhir.openelis.org', 8443)\n"
                "    res['sidecar_dns_blocked'] = False\n"
                "except socket.gaierror:\n"
                "    res['sidecar_dns_blocked'] = True\n"
                "print(json.dumps(res))\n"
            ),
        ],
        text=True,
    ).strip()
    dp_probe = json.loads(dp_probe_raw)
    assert dp_probe["fhir_server_url"] == "http://shr-hapi:8080/fhir", dp_probe
    assert dp_probe["shr_status"] == 200, dp_probe
    assert dp_probe["sidecar_dns_blocked"] is True, dp_probe

    # 2. Materialize Parquet + Spark ThriftServer views from shr-hapi
    dp_run_elapsed_s = 0.0
    if not skip_data_pipes_run:
        started = time.monotonic()
        run_status, run_body = _http_post_empty(f"{dp_base}/run?runMode=FULL", timeout=60)
        assert run_status == 200 and "SUCCESS" in run_body, f"Data Pipes FULL run rejected: {run_status} {run_body!r}"
        deadline = started + run_timeout_seconds
        last_state = ""
        while time.monotonic() < deadline:
            _, _, st_raw = _http_get(f"{dp_base}/status")
            st = json.loads(st_raw)
            last_state = str(st.get("pipelineStatus") or "")
            if last_state == "IDLE":
                break
            time.sleep(5)
        else:
            raise TimeoutError(f"Data Pipes run did not return to IDLE within {run_timeout_seconds}s (last={last_state!r})")
        dp_run_elapsed_s = round(time.monotonic() - started, 2)

    views_lines = _beeline_query(compose, "SHOW VIEWS;")
    views = []
    for line in views_lines[1:]:
        parts = line.split("\t")
        views.append(parts[1] if len(parts) > 1 else parts[0])
    assert "patient_flat" in views, f"Expected patient_flat in Spark views: {views}"

    count_lines = _beeline_query(
        compose,
        "SELECT count(*), count(DISTINCT id) FROM openelis.patient_flat;",
    )
    assert len(count_lines) >= 2, f"Unexpected Spark count output: {count_lines}"
    row_parts = count_lines[1].split("\t")
    patient_flat_rows = int(row_parts[0].strip())
    patient_count = int(row_parts[1].strip())
    assert patient_count == expected_patient_count, (
        f"Expected {expected_patient_count} distinct patient IDs in openelis.patient_flat, got {patient_count}"
    )

    # 3. Superset + Catalyst Gateway + Catalyst UI
    superset_status, _, _ = _http_get(f"{superset_base}/health")
    assert superset_status == 200, f"Superset /health returned {superset_status}"

    superset_init_raw = subprocess.check_output(
        [*compose, "ps", "-a", "--format", "json", "superset-init"],
        text=True,
    ).strip()
    superset_init_row = json.loads(superset_init_raw.splitlines()[0])
    assert superset_init_row.get("ExitCode", -1) == 0, superset_init_row

    gw_health_status, _, gw_health_raw = _http_get(f"{gw_base}/health")
    assert gw_health_status == 200, f"Catalyst Gateway /health returned {gw_health_status}"
    gw_health = json.loads(gw_health_raw)
    gw_checks = gw_health.get("checks") or {}
    for required_check in ("catalyst", "hub", "analytics", "execution"):
        assert (gw_checks.get(required_check) or {}).get("ready") is True, (
            f"Catalyst Gateway check {required_check!r} not ready: {gw_checks}"
        )

    gw_opts_status, _, gw_opts_raw = _http_get(f"{gw_base}/v1/catalyst/query-options")
    assert gw_opts_status == 200, f"Catalyst Gateway /v1/catalyst/query-options returned {gw_opts_status}"
    gw_opts = json.loads(gw_opts_raw)
    profiles = [p.get("id") for p in (gw_opts.get("profiles") or []) if isinstance(p, dict)]

    ui_root_status, _, _ = _http_get(f"{ui_base}/")
    assert ui_root_status == 200, f"Catalyst UI / returned {ui_root_status}"
    ui_health_status, _, _ = _http_get(f"{ui_base}/health")
    assert ui_health_status == 200, f"Catalyst UI /health returned {ui_health_status}"
    ui_proxy_status, _, _ = _http_get(f"{ui_base}/v1/catalyst/query-options")
    assert ui_proxy_status == 200, f"Catalyst UI proxied query-options returned {ui_proxy_status}"

    return {
        "data_pipes": {
            "health_status": dp_health.get("status"),
            "run_elapsed_seconds": dp_run_elapsed_s,
            "skipped_run": skip_data_pipes_run,
            "in_container_probe": dp_probe,
        },
        "spark": {
            "views": sorted(views),
            "patient_flat_rows": patient_flat_rows,
            "distinct_patient_count": patient_count,
        },
        "superset": {
            "health_status": superset_status,
            "init_exit_code": superset_init_row.get("ExitCode"),
        },
        "catalyst_gateway": {
            "health_status": gw_health_status,
            "health": gw_health,
            "query_options_status": gw_opts_status,
            "offered_profiles": profiles,
        },
        "catalyst_ui": {
            "root_status": ui_root_status,
            "health_status": ui_health_status,
            "proxied_query_options_status": ui_proxy_status,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--compose-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profiles", default="ips,analytics")
    parser.add_argument("--ips-port", type=int, default=14000)
    parser.add_argument("--shr-port", type=int, default=8090)
    parser.add_argument("--data-pipes-port", type=int, default=18090)
    parser.add_argument("--superset-port", type=int, default=18088)
    parser.add_argument("--gateway-port", type=int, default=18000)
    parser.add_argument("--ui-port", type=int, default=13000)
    parser.add_argument("--patient-id", default=DEFAULT_TRANSFER_PATIENT_ID)
    parser.add_argument("--expected-patient-count", type=int, default=5404)
    parser.add_argument("--skip-data-pipes-run", action="store_true")
    parser.add_argument("--run-timeout-seconds", type=int, default=900)
    args = parser.parse_args()

    profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]
    compose = _compose_base(args.env_file, args.compose_file, profiles)

    receipt: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "result": "pass",
        "profiles_tested": profiles,
        "common": check_common(compose),
    }

    if "ips" in profiles:
        receipt["ips"] = check_ips_profile(
            compose,
            ips_port=args.ips_port,
            shr_port=args.shr_port,
            patient_id=args.patient_id,
        )

    if "analytics" in profiles:
        receipt["analytics"] = check_analytics_profile(
            compose,
            data_pipes_port=args.data_pipes_port,
            superset_port=args.superset_port,
            gateway_port=args.gateway_port,
            ui_port=args.ui_port,
            expected_patient_count=args.expected_patient_count,
            skip_data_pipes_run=args.skip_data_pipes_run,
            run_timeout_seconds=args.run_timeout_seconds,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))
    print(f"OK: clinical sandbox profiles smoke passed (receipt: {args.output})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
