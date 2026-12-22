"""Behavioral tests for multi-store clinical sandbox baseline export, restore, verify, and publish."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "scripts" / "sandbox-baseline.py"
SCRIPT = ROOT / "scripts" / "clinical-sandbox.sh"

INDICES = {"querystore_obs": 10, "querystore_patient": 2}
OPENMRS_COUNTS = {"patients": 2, "encounters": 3, "obs": 10, "orders": 2}
OPENELIS_COUNTS = {"patients": 2, "samples": 4, "results": 4, "electronic_orders": 1}
SHR_COUNTS = {"patients": 2, "observations": 5, "pending_tasks": 1}


def _sha256_bytes(data: bytes) -> dict[str, object]:
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _sandbox_manifest(html_bytes: bytes = b"<html>sandbox</html>", **overrides: object) -> dict:
    manifest: dict[str, object] = {
        "schema_version": "openclinai_sandbox_baseline.v1",
        "created_at": "2026-12-20T22:00:00+00:00",
        "source_release": "datasets-v0.2.0",
        "dataset": {"sha256": "d" * 64},
        "embedding": {"model_sha256": "m", "vocab_sha256": "v"},
        "indices": INDICES,
        "openmrs": OPENMRS_COUNTS,
        "openelis": OPENELIS_COUNTS,
        "shr": SHR_COUNTS,
        "artifacts": {"sandbox.html": _sha256_bytes(html_bytes)},
    }
    manifest.update(overrides)
    return manifest


def _tar_single_file(tmp_path: Path, name: str, body: bytes) -> Path:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        info = tarfile.TarInfo(name)
        info.size = len(body)
        archive.addfile(info, io.BytesIO(body))
    out = tmp_path / f"{name}.tar"
    out.write_bytes(buf.getvalue())
    return out


def _stub_bin(
    tmp_path: Path,
    log: Path,
    manifest_tar: Path | None,
    html_tar: Path | None = None,
    *,
    image_present: bool = True,
) -> Path:
    binaries = tmp_path / "bin"
    binaries.mkdir(parents=True)
    html_tar_str = str(html_tar) if html_tar else ""
    manifest_tar_str = str(manifest_tar) if manifest_tar else ""
    docker = binaries / "docker"
    docker.write_text(f"""#!/bin/bash
echo "docker $*" >> "{log}"
case "$1 $2" in
  "image inspect") exit {0 if image_present else 1} ;;
  "buildx build")
    while [[ $# -gt 0 ]]; do
      [[ "$1" == --metadata-file ]] && echo '{{"containerimage.digest": "sha256:cafe"}}' > "$2"
      shift
    done
    exit 0 ;;
esac
case "$1" in
  pull) exit 1 ;;
  create) echo baseline-container ;;
  cp)
    if [[ "$2" == baseline-container:/baseline/manifest.json && -n "{manifest_tar_str}" ]]; then
      cat "{manifest_tar_str}"
    elif [[ "$2" == baseline-container:/baseline/sandbox.html && -n "{html_tar_str}" ]]; then
      cat "{html_tar_str}"
    fi ;;
  inspect)
    if [[ "$*" == *Health.Status* ]]; then echo healthy
    elif [[ "$*" == *Config.Image* ]]; then echo clinical-sandbox-openmrs-backend:test
    else echo true
    fi ;;
  exec)
    if [[ "$*" == *"sha256sum"* ]]; then
      echo "m  /openmrs/data/chartsearchai/model.onnx"
      echo "v  /openmrs/data/chartsearchai/vocab.txt"
    elif [[ "$*" == *"clinlims.patient"* ]]; then echo "{OPENELIS_COUNTS['patients']}"
    elif [[ "$*" == *"clinlims.sample"* ]]; then echo "{OPENELIS_COUNTS['samples']}"
    elif [[ "$*" == *"clinlims.result"* ]]; then echo "{OPENELIS_COUNTS['results']}"
    elif [[ "$*" == *"clinlims.electronic_order"* ]]; then echo "{OPENELIS_COUNTS['electronic_orders']}"
    elif [[ "$*" == *"psql"* ]]; then
      in_sql="$(cat)"
      case "$in_sql" in
        *"clinlims.patient"*) echo "{OPENELIS_COUNTS['patients']}" ;;
        *"clinlims.sample"*) echo "{OPENELIS_COUNTS['samples']}" ;;
        *"clinlims.result"*) echo "{OPENELIS_COUNTS['results']}" ;;
        *"clinlims.electronic_order"*) echo "{OPENELIS_COUNTS['electronic_orders']}" ;;
      esac
    fi ;;
esac
exit 0
""", encoding="utf-8")
    docker.chmod(0o755)
    return binaries


class _SandboxServices(BaseHTTPRequestHandler):
    log: Path
    docs_written = 0
    shr_patients = SHR_COUNTS["patients"]
    shr_observations = SHR_COUNTS["observations"]
    shr_pending_tasks = SHR_COUNTS["pending_tasks"]

    def _answer(self) -> None:
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(f"http {self.command} {self.path}\n")
        path = self.path.split("?")[0]
        if path == "/openmrs/ws/rest/v1/module":
            body: object = {"results": [{"name": "querystore", "started": True}]}
        elif path == "/openmrs/ws/rest/v1/querystore/indexingstatus":
            body = {"complete": True}
        elif path == "/openmrs/ws/rest/v1/concept":
            body = {"results": [{"uuid": "c1", "display": "HIV"}]}
        elif path == "/":
            body = {"version": {"number": "8.13.4"}}
        elif path.startswith("/_cat/indices"):
            body = [{"index": name} for name in INDICES]
        elif path.endswith("/_stats/indexing"):
            body = {
                "indices": {
                    k: {"primaries": {"indexing": {"index_total": self.docs_written}}}
                    for k in INDICES
                }
            }
        elif path.endswith("/_restore"):
            body = {"snapshot": {"shards": {"failed": 0}}}
        elif path.endswith("/_count"):
            body = {"count": INDICES[path.split("/")[1]]}
        elif path == "/fhir/Patient":
            body = {"resourceType": "Bundle", "total": self.shr_patients}
        elif path == "/fhir/Observation":
            body = {"resourceType": "Bundle", "total": self.shr_observations}
        elif path == "/fhir/Task":
            body = {"resourceType": "Bundle", "total": self.shr_pending_tasks}
        else:
            body = {"acknowledged": True}
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_PUT = do_POST = do_DELETE = _answer

    def log_message(self, *_args: object) -> None:
        pass


@pytest.fixture
def sandbox_services(tmp_path: Path):
    log = tmp_path / "calls.log"
    handler = type("SandboxHandler", (_SandboxServices,), {"log": log})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield handler, server.server_address[1], log
    server.shutdown()


def _calls(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _run_tool(tmp_path: Path, binaries: Path, *args: str, port: int = 9, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable, str(TOOL), *args,
            "--mode", "sandbox",
            "--pin", str(tmp_path / "sandbox-baseline.json"),
            "--local-state", str(tmp_path / "state"),
            "--output", str(tmp_path / "export"),
        ],
        env={
            **os.environ,
            "PATH": f"{binaries}:{os.environ['PATH']}",
            "BASELINE": "",
            "SANDBOX_BASELINE": "",
            "QUERYSTORE_ES_URL": f"http://127.0.0.1:{port}",
            "SANDBOX_OPENMRS_PORT": str(port),
            "SHR_FHIR_URL": f"http://127.0.0.1:{port}/fhir",
            "OMRS_DB_PASSWORD": "test-db-value",
            "CHARTSEARCH_ADMIN_USER": "admin",
            "CHARTSEARCH_ADMIN_PASSWORD": "test-admin-value",
            **env,
        },
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_sandbox_restore_refuses_wrong_schema_and_missing_image_without_side_effects(tmp_path: Path, sandbox_services):
    _handler, port, log = sandbox_services
    bad_manifest = _tar_single_file(tmp_path, "manifest.json", json.dumps(_sandbox_manifest(schema_version="other")).encode())
    binaries = _stub_bin(tmp_path, log, bad_manifest)
    res_bad = _run_tool(tmp_path, binaries, "restore", port=port, BASELINE="example/sandbox:wrong")
    assert res_bad.returncode == 3
    assert not [c for c in _calls(log) if c.startswith(("docker stop", "docker exec", "http DELETE"))]

    log2 = tmp_path / "calls2.log"
    bins_missing = _stub_bin(tmp_path / "m", log2, None, image_present=False)
    res_missing = _run_tool(tmp_path, bins_missing, "restore", port=port, BASELINE="example/sandbox:missing")
    assert res_missing.returncode == 3
    assert [c.split()[1] for c in _calls(log2)] == ["image", "pull"]


def test_sandbox_restore_stops_all_writers_and_restores_all_three_stores(tmp_path: Path, sandbox_services):
    _handler, port, log = sandbox_services
    html_bytes = b"<html><body>sandbox launchpad</body></html>"
    manifest_tar = _tar_single_file(tmp_path, "manifest.json", json.dumps(_sandbox_manifest(html_bytes)).encode())
    html_tar = _tar_single_file(tmp_path, "sandbox.html", html_bytes)
    binaries = _stub_bin(tmp_path, log, manifest_tar, html_tar)

    res = _run_tool(tmp_path, binaries, "restore", port=port, BASELINE="example/sandbox:v0.2.0")
    assert res.returncode == 0, res.stderr
    calls = _calls(log)

    for writer in (
        "docker stop clinical-sandbox-openmrs-proxy",
        "docker stop clinical-sandbox-openmrs-gateway",
        "docker stop clinical-sandbox-openmrs-backend",
        "docker stop clinical-sandbox-shr-hapi",
        "docker stop clinical-sandbox-openelis-private-fhir",
        "docker stop clinical-sandbox-openelis-app",
    ):
        assert writer in calls

    assert any("openmrs.sql.gz" in c for c in calls)
    assert any("lucene-indexes.tar.gz" in c for c in calls)
    assert any("clinical-sandbox-openmrs-backend:/openmrs/data" in c for c in calls)
    assert any("openelis.sql.gz" in c for c in calls)
    assert any("shr-hapi.sql.gz" in c for c in calls)
    assert any("openmrs-runtime.properties" in c for c in calls)
    assert (tmp_path / "state" / "sandbox.html").read_bytes() == html_bytes

    receipt = json.loads((tmp_path / "state" / "corpus-provenance.json").read_text(encoding="utf-8"))
    assert receipt["mode"] == "sandbox"
    assert receipt["source_release"] == "datasets-v0.2.0"
    assert receipt["baseline_image"] == "example/sandbox:v0.2.0"


def test_sandbox_verify_enforces_zero_reembedding_and_store_counts(tmp_path: Path, sandbox_services):
    handler, port, log = sandbox_services
    html_bytes = b"<html>ok</html>"
    (tmp_path / "state").mkdir(parents=True)
    (tmp_path / "state" / "sandbox.html").write_bytes(html_bytes)
    manifest_tar = _tar_single_file(tmp_path, "manifest.json", json.dumps(_sandbox_manifest(html_bytes)).encode())
    binaries = _stub_bin(tmp_path, log, manifest_tar)

    res_ok = _run_tool(tmp_path, binaries, "verify", port=port, BASELINE="example/sandbox:v0.2.0")
    assert res_ok.returncode == 0, res_ok.stderr
    assert "0 documents re-embedded" in res_ok.stdout

    handler.docs_written = 5
    res_reembed = _run_tool(tmp_path, binaries, "verify", port=port, BASELINE="example/sandbox:v0.2.0")
    assert res_reembed.returncode == 1
    assert "re-indexed 10" in res_reembed.stderr

    handler.docs_written = 0
    handler.shr_patients = 999
    res_shr_mismatch = _run_tool(tmp_path, binaries, "verify", port=port, BASELINE="example/sandbox:v0.2.0")
    assert res_shr_mismatch.returncode == 1
    assert "SHR counts" in res_shr_mismatch.stderr


@pytest.mark.parametrize("name", [None, "candidate-2"])
def test_sandbox_publish_defaults_to_v020_and_pins_only_default(tmp_path: Path, name: str | None):
    log = tmp_path / "calls.log"
    binaries = _stub_bin(tmp_path, log, None)
    (tmp_path / "export").mkdir()
    (tmp_path / "export" / "manifest.json").write_text(json.dumps(_sandbox_manifest()), encoding="utf-8")

    res = _run_tool(tmp_path, binaries, "publish", *(["--name", name] if name else []))
    assert res.returncode == 0, res.stderr
    pushed = next(c for c in _calls(log) if c.startswith("docker buildx build"))
    pin = tmp_path / "sandbox-baseline.json"
    if name:
        assert f"ghcr.io/pmanko/sandbox-baseline:{name}" in pushed
        assert not pin.exists()
    else:
        assert "ghcr.io/pmanko/sandbox-baseline:v0.2.0" in pushed
        assert json.loads(pin.read_text(encoding="utf-8")) == {
            "image": "ghcr.io/pmanko/sandbox-baseline@sha256:cafe",
            "tag": "v0.2.0",
        }


def test_clinical_sandbox_up_starts_llama_and_medlog_by_default_and_honors_options(tmp_path: Path):
    """Behavior: up starts llama-router + MedLog by default, honors --no-llama/--no-medlog/--all, and reset runs check -> restore -> verify."""
    log = tmp_path / "calls.log"
    bins = tmp_path / "bin"
    bins.mkdir()
    for tool_name in ("docker", "python3", "git", "curl", "launchctl", "llama-server", "uname"):
        stub = bins / tool_name
        body = f'#!/bin/bash\necho "{tool_name} $*" >> "{log}"\n'
        if tool_name == "git":
            body += 'if [[ "$*" == *"rev-parse HEAD"* ]]; then echo "$STUB_GIT_SHA"; fi\n'
        elif tool_name == "uname":
            body += 'echo "Darwin"\n'
        elif tool_name == "curl":
            body += 'if [[ "${STUB_ROUTER_DOWN:-0}" == "1" && "$*" == *":8077/v1/models"* ]]; then STUB_ROUTER_DOWN=0; exit 1; fi\n'
        elif tool_name == "docker":
            body += (
                'if [[ "$*" == *"SELECT count() FROM system.tables"* ]]; then echo "1"; fi\n'
                'if [[ "$*" == *"http://127.0.0.1:5000/docs"* ]]; then echo "200"; fi\n'
            )
        body += "exit 0\n"
        stub.write_text(body, encoding="utf-8")
        stub.chmod(0o755)

    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)
    prov_path = state_dir / "corpus-provenance.json"
    prov_path.write_text('{"mode":"sandbox"}\n', encoding="utf-8")
    env_path = state_dir / "sandbox.env"
    env_path.write_text(
        "OMRS_DB_PASSWORD=x\nMYSQL_ROOT_PASSWORD=x\nSHR_DB_PASSWORD=x\n"
        "OE_DB_PASSWORD=x\nOPENELIS_DB_INIT_PASSWORD=x\nOPENELIS_DB_SUPERUSER_PASSWORD=x\n"
        "OPENELIS_DEFAULT_PW=x\nSSL_KEYSTORE_PASSWORD=x\nSSL_TRUSTSTORE_PASSWORD=x\n"
        "OE_ENCRYPTION_PASSWORD=x\nSUPERSET_METADATA_PASSWORD=x\nSUPERSET_SECRET_KEY=x\n"
        "SUPERSET_ADMIN_PASSWORD=x\nMEDLOG_API_KEY=x\n",
        encoding="utf-8",
    )
    medlog_dir = tmp_path / "medlog-system"
    for sub in (medlog_dir, medlog_dir / "spec", medlog_dir / "ClickStack"):
        (sub / ".git").mkdir(parents=True)
    (medlog_dir / "ClickStack" / ".env").write_text("", encoding="utf-8")
    (medlog_dir / "ClickStack" / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    (medlog_dir / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    model_dir = tmp_path / "models"
    model_dir.mkdir()

    base_env = {
        **os.environ,
        "PATH": f"{bins}:{os.environ['PATH']}",
        "SANDBOX_STATE_DIR": str(state_dir),
        "SANDBOX_ENV_FILE": str(env_path),
        "OPENELIS_DOCKER_DIR": str(tmp_path / "openelis-docker"),
        "OPENELIS_DOCKER_REF": "cf6017cf41866941e5889b5f1c7090a98442b406",
        "STUB_GIT_SHA": "cf6017cf41866941e5889b5f1c7090a98442b406",
        "MEDLOG_DIR": str(medlog_dir),
        "MEDLOG_SYSTEM_SHA": "cf6017cf41866941e5889b5f1c7090a98442b406",
        "MEDLOG_SPEC_SHA": "cf6017cf41866941e5889b5f1c7090a98442b406",
        "CLICKSTACK_SHA": "cf6017cf41866941e5889b5f1c7090a98442b406",
        "LLAMA_MODEL_DIR": str(model_dir),
        "LLAMA_ROUTER_RUNTIME_DIR": str(tmp_path / "router-runtime"),
        "LLAMA_SKIP_MODEL_VERIFY": "1",
        "SANDBOX_SKIP_MODULE_BUILD": "1",
    }

    # 1. Default `up` starts llama-router, MedLog, and core sandbox without wiping state
    up_res = subprocess.run(["/bin/bash", str(SCRIPT), "up"], env=base_env, capture_output=True, text=True, timeout=30)
    assert up_res.returncode == 0, up_res.stderr
    up_calls = _calls(log)
    assert not any("sandbox-baseline.py" in c and "restore" in c for c in up_calls)
    assert any("openclinai-medlog" in c and "up -d --build" in c for c in up_calls)
    assert any(":8077/v1/models" in c for c in up_calls)

    # 2. `up --no-llama --no-medlog --all` skips llama-router & MedLog and enables both opt-in profiles
    log.write_text("", encoding="utf-8")
    opt_res = subprocess.run(
        ["/bin/bash", str(SCRIPT), "up", "--no-llama", "--no-medlog", "--all"],
        env=base_env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert opt_res.returncode == 0, opt_res.stderr
    opt_calls = _calls(log)
    assert not any("openclinai-medlog" in c for c in opt_calls)
    assert any("--profile ips --profile analytics up -d" in c for c in opt_calls)

    # 3. `reset --no-llama --no-medlog` runs check -> restore -> verify
    log.write_text("", encoding="utf-8")
    reset_res = subprocess.run(
        ["/bin/bash", str(SCRIPT), "reset", "--no-llama", "--no-medlog"],
        env=base_env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert reset_res.returncode == 0, reset_res.stderr
    reset_calls = _calls(log)
    idx_check = next(i for i, c in enumerate(reset_calls) if "sandbox-baseline.py check" in c)
    idx_restore = next(i for i, c in enumerate(reset_calls) if "sandbox-baseline.py restore" in c)
    idx_verify = next(i for i, c in enumerate(reset_calls) if "sandbox-baseline.py verify" in c)
    assert idx_check < idx_restore < idx_verify

    # 4. `down` stops sandbox, MedLog, and llama-router; `--volumes` purges provenance
    down_res = subprocess.run(["/bin/bash", str(SCRIPT), "down"], env=base_env, capture_output=True, text=True, timeout=30)
    assert down_res.returncode == 0, down_res.stderr
    assert prov_path.exists()

    purge_res = subprocess.run(["/bin/bash", str(SCRIPT), "down", "--volumes"], env=base_env, capture_output=True, text=True, timeout=30)
    assert purge_res.returncode == 0, purge_res.stderr
    assert not prov_path.exists()
