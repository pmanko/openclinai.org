"""Security, boundary, and property-render tests for the clinical sandbox."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_PATH = ROOT / "compose" / "clinical-sandbox.yml"
COMPOSE = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]

PROPS_SPEC = importlib.util.spec_from_file_location(
    "sandbox_openelis_properties", ROOT / "scripts" / "sandbox_openelis_properties.py"
)
assert PROPS_SPEC and PROPS_SPEC.loader
PROPS = importlib.util.module_from_spec(PROPS_SPEC)
PROPS_SPEC.loader.exec_module(PROPS)

SAMPLE_COMMON_PROPERTIES = """\
# Co-Resident FHIR Server
org.openelisglobal.fhirstore.uri=https://fhir.openelis.org:8443/fhir/
org.openelisglobal.fhirstore.username=admin
org.openelisglobal.fhirstore.password=adminADMIN!
org.openelisglobal.fhir.subscriber.allowHTTP=false

# Remote FHIR server/Consolidated Server
org.openelisglobal.remote.source.uri=
org.openelisglobal.remote.source.updateStatus=false
org.openelisglobal.fhir.subscriber=
"""


def _moving(reference: str) -> bool:
    if "${" in reference:
        return True
    name = reference.split("@", 1)[0].rsplit("/", 1)[-1]
    tag = name.split(":", 1)[1] if ":" in name else "latest"
    return tag == "latest" or tag.startswith("nightly")


def test_sandbox_ports_are_published_on_loopback_only():
    """Invariant: no clinical sandbox service exposes a port beyond 127.0.0.1."""
    for name, service in SERVICES.items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), (name, port)


def test_sandbox_images_on_moving_tags_are_pinned_by_digest():
    """Invariant: pulled images and build-arg base images carry immutable @sha256 digests."""
    for name, service in SERVICES.items():
        if "build" in service:
            for arg_value in (service["build"].get("args") or {}).values():
                if "/" in str(arg_value):
                    assert "@sha256:" in str(arg_value), (name, arg_value)
        elif "image" in service:
            ref = str(service["image"])
            if _moving(ref) or name in {
                "shr-hapi",
                "shr-db",
                "certs",
                "db.openelis.org",
                "oe.openelis.org",
                "fhir.openelis.org",
                "frontend.openelis.org",
                "openelis-proxy",
                "spark-thriftserver",
                "superset-metadata-db",
                "wahs-ips",
            }:
                assert "@sha256:" in ref, (name, ref)


def test_sandbox_has_no_default_credentials():
    """Invariant: compose never embeds default passwords, API keys, or secret keys."""
    sensitive_tokens = ("PASSWORD", "SECRET", "API_KEY", "DEFAULT_PW")
    for name, service in SERVICES.items():
        for key, raw_value in (service.get("environment") or {}).items():
            key_upper = key.upper()
            if not any(token in key_upper for token in sensitive_tokens):
                continue
            value = str(raw_value)
            if ":?" in value:
                continue
            if ":-" in value:
                default = value.split(":-", 1)[1].rstrip("}")
                assert default == "", (name, key, value)
            else:
                assert value == "", (name, key, value)


def test_sandbox_mounts_no_publication_paths_or_docker_socket_and_keeps_repo_mounts_readonly():
    """Invariant: repository mounts are read-only; no publication paths or Docker socket are mounted."""
    for name, service in SERVICES.items():
        for volume in service.get("volumes", []):
            spec = volume if isinstance(volume, str) else f"{volume.get('source', '')}:{volume.get('target', '')}"
            assert "/var/run/docker.sock" not in spec, (name, spec)
            assert ":/srv/landing" not in spec and ":/srv/reports" not in spec, (name, spec)
            if isinstance(volume, str):
                parts = volume.split(":")
                source = parts[0]
                mode = parts[2] if len(parts) > 2 else ""
                if source.startswith(("./", "../targets/", "../scripts/", "../landing/")):
                    assert mode == "ro", (name, volume)


def test_openelis_private_fhir_sidecar_is_network_isolated_and_unexposed():
    """Invariant: OpenELIS's co-resident FHIR sidecar stays private on openelis-internal."""
    sidecar = SERVICES["fhir.openelis.org"]
    assert sidecar.get("ports", []) == []
    networks = sidecar["networks"]
    net_names = set(networks) if isinstance(networks, list) else set(networks.keys())
    assert net_names == {"openelis-internal"}

    oe_db = SERVICES["db.openelis.org"]
    assert oe_db.get("ports", []) == []
    db_networks = oe_db["networks"]
    db_net_names = set(db_networks) if isinstance(db_networks, list) else set(db_networks.keys())
    assert db_net_names == {"openelis-internal"}

    shr = SERVICES["shr-hapi"]
    shr_networks = shr["networks"]
    shr_net_names = set(shr_networks) if isinstance(shr_networks, list) else set(shr_networks.keys())
    assert shr_net_names == {"sandbox-net"}


def test_heavy_analytics_and_ips_viewer_are_profile_gated():
    """Invariant: heavy analytics and WAHS IPS viewer stay opt-in behind compose profiles."""
    for name in (
        "spark-thriftserver",
        "fhir-data-pipes",
        "superset-metadata-db",
        "superset-init",
        "superset",
        "catalyst-gateway",
        "catalyst-ui",
    ):
        assert "analytics" in SERVICES[name].get("profiles", []), name

    assert "ips" in SERVICES["wahs-ips"].get("profiles", [])


def test_render_openelis_properties_wires_shr_without_altering_coresident_fhirstore():
    """Behavior: renderer preserves private fhirstore.uri and routes exchange to shr-hapi."""
    rendered = PROPS.render_properties(SAMPLE_COMMON_PROPERTIES, shr_fhir_url="http://shr-hapi:8080/fhir")
    parsed = PROPS.parse_properties(rendered)
    assert parsed["org.openelisglobal.fhirstore.uri"] == "https://fhir.openelis.org:8443/fhir/"
    assert parsed["org.openelisglobal.remote.source.uri"] == "http://shr-hapi:8080/fhir/"
    assert parsed["org.openelisglobal.remote.source.updateStatus"] == "true"
    assert parsed["org.openelisglobal.fhir.subscriber"] == "http://shr-hapi:8080/fhir/"
    assert parsed["org.openelisglobal.fhir.subscriber.allowHTTP"] == "true"
    assert parsed["org.openelisglobal.fhir.subscriber.backup.interval"] == "1"
    PROPS.verify_properties(rendered)


def test_render_and_verify_reject_altered_fhirstore_uri():
    """Behavior: renderer and verifier fail loudly if fhirstore.uri stops pointing at the private sidecar."""
    altered = SAMPLE_COMMON_PROPERTIES.replace(
        "https://fhir.openelis.org:8443/fhir/", "http://shr-hapi:8080/fhir/"
    )
    with pytest.raises(ValueError, match="fhirstore.uri"):
        PROPS.render_properties(altered)

    with pytest.raises(ValueError, match="fhirstore.uri"):
        PROPS.verify_properties(altered)


def test_hub_service_wires_querystore_shr_and_medlog_endpoints_without_default_secrets():
    """Invariant: med-agent-hub receives non-secret internal URLs with empty secret fallbacks."""
    env = SERVICES["med-agent-hub"]["environment"]
    assert env["QUERYSTORE_BASE_URL"] == "${QUERYSTORE_BASE_URL:-http://backend:8080/openmrs}"
    assert env["SHR_FHIR_BASE_URL"] == "${SHR_FHIR_BASE_URL:-http://shr-hapi:8080/fhir}"
    assert env["TEAM_TRACE_DIR"] == "/app/trace"
    assert env["MEDLOG_ENDPOINT"] == "${MEDLOG_ENDPOINT:-http://host.docker.internal:15000}"
    assert env["QUERYSTORE_PASSWORD"] == "${QUERYSTORE_PASSWORD:-}"
    assert env["MEDLOG_API_KEY"] == "${MEDLOG_API_KEY:-}"
    shr_env = SERVICES["shr-hapi"]["environment"]
    assert shr_env["hapi.fhir.cr.enabled"] == "true"
    assert shr_env["hapi.fhir.cr.cql.data.search_parameter_mode"] == "AUTO"
    assert shr_env["hapi.fhir.cr.cql.data.profile_mode"] == "OFF"


def test_who_smart_hiv_cql_bundle_contains_library_and_plan_definition():
    """Behavior: CQL transaction bundle carries valid Library (text/cql) and PlanDefinition."""
    import base64
    import json

    bundle_path = ROOT / "environments/clinical-sandbox/fhir/who-smart-hiv-viral-load-l3.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "transaction"
    by_type = {e["resource"]["resourceType"]: e["resource"] for e in bundle["entry"]}
    assert "Library" in by_type and "PlanDefinition" in by_type
    cql_b64 = by_type["Library"]["content"][0]["data"]
    cql_text = base64.b64decode(cql_b64).decode("utf-8")
    assert "HasUnsuppressedViralLoad" in cql_text
    assert "HasLowLevelViremia" in cql_text
    assert "HasPendingLabTask" in cql_text
    expected_canonical = f"{by_type['Library']['url']}|{by_type['Library']['version']}"
    assert by_type["PlanDefinition"]["library"] == [expected_canonical]


def test_opt_in_profiles_wire_shr_cors_and_smoke_compiles():
    """Invariant: analytics points at shr-hapi, wahs-ips carries healthcheck, and profiles smoke parses."""
    import ast

    dp_env = SERVICES["fhir-data-pipes"]["environment"]
    assert dp_env["FHIRDATA_FHIRSERVERURL"] == "http://shr-hapi:8080/fhir"
    assert "../targets/catalyst/analytics/config:/app/config:ro" in SERVICES["fhir-data-pipes"]["volumes"]

    ips = SERVICES["wahs-ips"]
    assert "healthcheck" in ips
    assert ips["environment"]["VITE_INSTANCE_ID"] == "WAHealthSummary"
    assert ips["environment"]["VITE_INTERMEDIATE_FHIR_SERVER_BASE"] == "http://127.0.0.1:${SHR_FHIR_PORT:-8090}/fhir"
    assert ips["environment"]["VITE_VIEWER_BASE"] == "http://127.0.0.1:${SANDBOX_IPS_PORT:-14000}/ips#"

    shr_env = SERVICES["shr-hapi"]["environment"]
    assert shr_env["hapi.fhir.cors.allow_credentials"] == "false"
    assert shr_env["hapi.fhir.cors.allowed_origin"] == "*"

    smoke_path = ROOT / "scripts" / "sandbox-profiles-smoke.py"
    ast.parse(smoke_path.read_text(encoding="utf-8"), filename=str(smoke_path))
