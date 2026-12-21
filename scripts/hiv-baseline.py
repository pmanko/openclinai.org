#!/usr/bin/env python3
"""Reset to, export and publish HIV research baselines.

A baseline is a saved state of the local stack for evaluation and testing: the
OpenMRS database and QueryStore's embedded Elasticsearch index, packaged as a
container image on GitHub Container Registry. The default baseline is pinned by
digest in environments/chartsearch-research/hiv-baseline.json; BASELINE=<image>
selects any other.

  check            is the selected baseline available? (pulls it)
  restore          load the baseline into the stack with OpenMRS stopped
  verify           after startup: modules started and the index matches the baseline
  record-deployed  after restart: record rebuilt module artifacts as deployed
  export           capture the running stack as the local image openclinai-hiv-baseline:local
  publish          push the exported baseline; without --name it becomes the pinned default

Exit status 3 means the baseline is not available; nothing was changed.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from base64 import b64encode
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "openclinai_hiv_baseline.v1"
SANDBOX_SCHEMA = "openclinai_sandbox_baseline.v1"
UNAVAILABLE = 3
REGISTRY = "ghcr.io/pmanko/openclinai-hiv-baseline"
SANDBOX_REGISTRY = "ghcr.io/pmanko/sandbox-baseline"
LOCAL_IMAGE = "openclinai-hiv-baseline:local"
SANDBOX_LOCAL_IMAGE = "sandbox-baseline:local"
PIN_FILE = ROOT / "environments" / "chartsearch-research" / "hiv-baseline.json"
SANDBOX_PIN_FILE = ROOT / "environments" / "clinical-sandbox" / "sandbox-baseline.json"
EXPORT_DIR = ROOT / "artifacts" / "hiv-baseline"
SANDBOX_EXPORT_DIR = ROOT / "artifacts" / "clinical-sandbox" / "baseline-export"
LOCAL_STATE = ROOT / "artifacts" / "chartsearchai-local"
SANDBOX_LOCAL_STATE = ROOT / "artifacts" / "clinical-sandbox"
SOURCE_URL = "https://github.com/pmanko/openclinai.org"
REPOSITORY = "openclinai-baseline"
SNAPSHOT = "querystore"
SNAPSHOT_PARENT = "/usr/share/elasticsearch/snapshots"
SNAPSHOT_DIR = f"{SNAPSHOT_PARENT}/es-snapshot"
DATABASE_FILE = "openmrs.sql.gz"
LUCENE_ARCHIVE_FILE = "lucene-indexes.tar.gz"
OPENELIS_DB_FILE = "openelis.sql.gz"
SHR_DB_FILE = "shr-hapi.sql.gz"
LAUNCHPAD_FILE = "sandbox.html"
OPENMRS_LUCENE_DIR = "/openmrs/data/lucene/indexes"
EMBEDDING_FILES = {
    "model_sha256": "/openmrs/data/chartsearchai/model.onnx",
    "vocab_sha256": "/openmrs/data/chartsearchai/vocab.txt",
}
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Unavailable(Exception):
    """The selected baseline cannot be found or read."""


def say(message: str) -> None:
    print(message, flush=True)


def mode_defaults(mode: str) -> dict[str, object]:
    if mode == "sandbox":
        return {
            "schema": SANDBOX_SCHEMA,
            "registry": SANDBOX_REGISTRY,
            "local_image": SANDBOX_LOCAL_IMAGE,
            "pin": SANDBOX_PIN_FILE,
            "output": SANDBOX_EXPORT_DIR,
            "local_state": SANDBOX_LOCAL_STATE,
            "default_tag": "v0.2.0",
        }
    return {
        "schema": SCHEMA,
        "registry": REGISTRY,
        "local_image": LOCAL_IMAGE,
        "pin": PIN_FILE,
        "output": EXPORT_DIR,
        "local_state": LOCAL_STATE,
        "default_tag": None,
    }


def _file_sha256_and_bytes(path: Path) -> dict[str, object]:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def load_settings(mode: str = "hiv") -> dict[str, str]:
    """Defaults from the env files the setup uses; the process environment wins."""
    values: dict[str, str] = {}
    env_files = [ROOT / ".env.chartsearch.example", ROOT / ".env.chartsearch"]
    if mode == "sandbox":
        sandbox_env = Path(os.environ.get("SANDBOX_ENV_FILE", str(SANDBOX_LOCAL_STATE / "sandbox.env")))
        env_files.append(sandbox_env)
    for path in env_files:
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip()
    values.update(os.environ)
    return values


def docker(*args: str, stdin: str | None = None) -> str:
    result = subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args[:3])} failed: {result.stderr.strip()}")
    return result.stdout


def docker_stream(source: list[str], target: list[str]) -> None:
    """Pipe one docker command's output into another without staging it on the host."""
    producer = subprocess.Popen(["docker", *source], stdout=subprocess.PIPE)
    consumer = subprocess.Popen(["docker", *target], stdin=producer.stdout,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert producer.stdout is not None
    producer.stdout.close()
    _, error = consumer.communicate()
    if producer.wait() != 0 or consumer.returncode != 0:
        raise RuntimeError(f"docker {' '.join(source[:2])} | docker {' '.join(target[:2])} failed: "
                           f"{error.decode(errors='replace').strip()}")


def selected_image(settings: dict[str, str], pin_file: Path, mode: str = "hiv") -> str:
    if mode == "sandbox" and settings.get("SANDBOX_BASELINE"):
        return settings["SANDBOX_BASELINE"]
    if settings.get("BASELINE"):
        return settings["BASELINE"]
    if not pin_file.is_file():
        if mode == "sandbox":
            raise Unavailable("no default sandbox baseline is published; build one with "
                              "make sandbox-baseline-bake or select one with BASELINE=<image>")
        raise Unavailable("no default HIV baseline is published; build one from the HIV dump with "
                          "REBUILD_BASELINE=1 or select one with BASELINE=<image>")
    return json.loads(pin_file.read_text(encoding="utf-8"))["image"]


class Baseline:
    """A baseline image's files, read through a created (never started) container."""

    def __init__(self, image: str, expected_schema: str = SCHEMA):
        self.image = image
        self.expected_schema = expected_schema
        self.container = ""

    def __enter__(self) -> "Baseline":
        # A digest never changes, so a local copy is enough; a tag can be republished, so pull it,
        # falling back to a local-only image such as openclinai-hiv-baseline:local.
        cached = subprocess.run(["docker", "image", "inspect", self.image], capture_output=True).returncode == 0
        if not (cached and "@sha256:" in self.image):
            say(f"==> pulling {self.image}")
            if subprocess.run(["docker", "pull", self.image]).returncode != 0 and not cached:
                raise Unavailable(f"cannot pull {self.image}")
        self.container = docker("create", self.image, "/baseline").strip()
        return self

    def __exit__(self, *_exc: object) -> None:
        if self.container:
            subprocess.run(["docker", "rm", self.container], capture_output=True)

    def manifest(self) -> dict:
        archive = subprocess.run(["docker", "cp", f"{self.container}:/baseline/manifest.json", "-"],
                                 capture_output=True)
        if archive.returncode != 0:
            raise Unavailable(f"{self.image} has no /baseline/manifest.json")
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            member = tar.extractfile("manifest.json")
            manifest = json.load(member) if member else {}
        if manifest.get("schema_version") != self.expected_schema:
            raise Unavailable(f"{self.image} is not a {self.expected_schema} baseline")
        return manifest

    def copy_to(self, path: str, container: str, parent: str) -> None:
        docker_stream(["cp", f"{self.container}:/baseline/{path}", "-"], ["cp", "-", f"{container}:{parent}"])

    def extract_file(self, path: str, destination: Path) -> None:
        archive = subprocess.run(["docker", "cp", f"{self.container}:/baseline/{path}", "-"],
                                 capture_output=True)
        if archive.returncode != 0:
            raise Unavailable(f"{self.image} has no /baseline/{path}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        name = Path(path).name
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            member = tar.extractfile(name)
            if member is None:
                raise Unavailable(f"{self.image} archive missing {name}")
            destination.write_bytes(member.read())


class Stack:
    """The local containers and HTTP endpoints."""

    def __init__(self, settings: dict[str, str], mode: str = "hiv"):
        self.mode = mode
        if mode == "sandbox":
            prefix = settings.get("SANDBOX_CONTAINER_PREFIX", "clinical-sandbox")
            self.backend = settings.get("OPENMRS_BACKEND", f"{prefix}-openmrs-backend")
            self.gateway = settings.get("OPENMRS_GATEWAY", f"{prefix}-openmrs-gateway")
            self.proxy = settings.get("OPENMRS_PROXY", f"{prefix}-openmrs-proxy")
            self.db = settings.get("DB_CONTAINER", f"{prefix}-openmrs-db")
            self.es = settings.get("QUERYSTORE_ES_CONTAINER", f"{prefix}-querystore-es")
            self.shr_hapi = settings.get("SHR_HAPI_CONTAINER", f"{prefix}-shr-hapi")
            self.shr_db = settings.get("SHR_DB_CONTAINER", f"{prefix}-shr-db")
            self.shr_db_name = settings.get("SHR_DB_NAME", "shr")
            self.shr_db_user = settings.get("SHR_DB_USER", "shr")
            self.shr_url = settings.get(
                "SHR_FHIR_URL", f"http://127.0.0.1:{settings.get('SHR_FHIR_PORT', '8090')}/fhir"
            ).rstrip("/")
            self.openelis_app = settings.get("OPENELIS_APP_CONTAINER", f"{prefix}-openelis-app")
            self.openelis_sidecar = settings.get("OPENELIS_SIDECAR_CONTAINER", f"{prefix}-openelis-private-fhir")
            self.openelis_db = settings.get("OPENELIS_DB_CONTAINER", f"{prefix}-openelis-db")
            self.db_name = settings.get("OMRS_DB_NAME", "openmrs")
            self.db_user = settings.get("OMRS_DB_USER", "openmrs")
            self.db_secret = settings.get("OMRS_DB_PASSWORD", "")
            self.es_url = settings.get(
                "QUERYSTORE_ES_URL", f"http://127.0.0.1:{settings.get('SANDBOX_ES_PORT', '19200')}"
            ).rstrip("/")
            self.openmrs = f"http://127.0.0.1:{settings.get('SANDBOX_OPENMRS_PORT', '8088')}/openmrs"
        else:
            self.backend = settings.get("OPENMRS_BACKEND", "harness-openmrs-backend")
            self.gateway = settings.get("OPENMRS_GATEWAY", "harness-openmrs-gateway")
            self.proxy = settings.get("OPENMRS_PROXY", "harness-proxy")
            self.db = settings.get("DB_CONTAINER", "harness-openmrs-db")
            self.es = settings.get("QUERYSTORE_ES_CONTAINER", "harness-querystore-es")
            self.shr_hapi = ""
            self.shr_db = ""
            self.shr_db_name = ""
            self.shr_db_user = ""
            self.shr_url = ""
            self.openelis_app = ""
            self.openelis_sidecar = ""
            self.openelis_db = ""
            self.db_name = settings.get("OMRS_DB_NAME", "openmrs")
            self.db_user = settings.get("OMRS_DB_USER", "openmrs")
            self.db_secret = settings.get("OMRS_DB_PASSWORD", "")
            self.es_url = settings.get(
                "QUERYSTORE_ES_URL", f"http://localhost:{settings.get('QUERYSTORE_ES_PORT', '9200')}"
            ).rstrip("/")
            self.openmrs = f"http://localhost:{settings.get('HARNESS_PROXY_HTTP_PORT', '8088')}/openmrs"
        user = settings.get("CHARTSEARCH_ADMIN_USER")
        password = settings.get("CHARTSEARCH_ADMIN_PASSWORD")
        if not user or not password:
            raise SystemExit("ERROR: CHARTSEARCH_ADMIN_USER and CHARTSEARCH_ADMIN_PASSWORD must be set")
        self.auth = "Basic " + b64encode(f"{user}:{password}".encode()).decode()

    def pg_query(self, container: str, user: str, database: str, sql: str) -> str:
        return docker(
            "exec", "-i", container,
            "psql", "--username", user, "--dbname", database, "-t", "-A", "-v", "ON_ERROR_STOP=1",
            stdin=sql,
        ).strip()

    def openelis_counts(self) -> dict[str, int]:
        queries = {
            "patients": "SELECT COUNT(*) FROM clinlims.patient;",
            "samples": "SELECT COUNT(*) FROM clinlims.sample;",
            "results": "SELECT COUNT(*) FROM clinlims.result;",
            "electronic_orders": "SELECT COUNT(*) FROM clinlims.electronic_order WHERE status_id = 21 AND type = 'FHIR';",
        }
        return {
            key: int((self.pg_query(self.openelis_db, "postgres", "clinlims", sql) or "0").splitlines()[-1])
            for key, sql in queries.items()
        }

    def shr_counts(self) -> dict[str, int]:
        queries = {
            "patients": "Patient?_summary=count",
            "observations": "Observation?_summary=count",
            "pending_tasks": "Task?status=in-progress&_summary=count",
        }
        counts: dict[str, int] = {}
        for key, path in queries.items():
            payload = self.request("GET", f"{self.shr_url}/{path}", timeout=120)
            counts[key] = int(payload.get("total", 0)) if isinstance(payload, dict) else 0
        return counts

    def openmrs_counts(self) -> dict[str, int]:
        rows = self.db_client(
            "mariadb", "-N", "-B", self.db_name,
            stdin=(
                "SELECT 'patients', COUNT(*) FROM patient WHERE voided = 0 "
                "UNION ALL SELECT 'encounters', COUNT(*) FROM encounter WHERE voided = 0 "
                "UNION ALL SELECT 'obs', COUNT(*) FROM obs WHERE voided = 0 "
                "UNION ALL SELECT 'orders', COUNT(*) FROM orders WHERE voided = 0;"
            ),
        )
        out: dict[str, int] = {}
        for line in rows.splitlines():
            parts = line.split()
            if len(parts) == 2:
                out[parts[0]] = int(parts[1])
        return out

    def db_client(self, program: str, *args: str, stdin: str | None = None) -> str:
        """Run a MariaDB client in the database container with that container's own root login."""
        return docker(
            "exec", "-i", self.db, "sh", "-c",
            f'exec {program} --user=root --password="$MYSQL_ROOT_PASSWORD" "$@"', program, *args,
            stdin=stdin,
        )

    def request(self, method: str, url: str, body: object = None, *, auth: bool = False,
                timeout: float = 120) -> dict | list:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"} if data else {}
        if auth:
            headers["Authorization"] = self.auth
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with NO_PROXY.open(req, timeout=timeout) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{method} {url} -> HTTP {error.code}: {error.read().decode()[:500]}") from None
        return json.loads(text) if text.strip() else {}

    def es_call(self, method: str, path: str, body: object = None, timeout: float = 120) -> dict | list:
        return self.request(method, f"{self.es_url}/{path.lstrip('/')}", body, timeout=timeout)

    def rest(self, path: str, method: str = "GET", timeout: float = 120) -> dict:
        return self.request(method, f"{self.openmrs}/ws/rest/v1/{path}", auth=True, timeout=timeout)

    def embedding(self) -> dict[str, str]:
        output = docker("exec", self.backend, "sha256sum", *EMBEDDING_FILES.values())
        sums = {path.strip(): digest for digest, path in (line.split(None, 1) for line in output.splitlines())}
        return {key: sums.get(path, "") for key, path in EMBEDDING_FILES.items()}

    def require_modules_started(self) -> None:
        rows = self.rest("module?v=custom:(name,started,startupErrorMessage)").get("results", [])
        failed = [f"  {row.get('name')}: {row.get('startupErrorMessage') or '(no error message)'}"
                  for row in rows if not row.get("started")]
        if failed:
            raise RuntimeError("these OpenMRS modules did not start:\n" + "\n".join(failed))

    def index_complete(self) -> bool:
        try:
            return self.rest("querystore/indexingstatus", timeout=30).get("complete") is True
        except (OSError, RuntimeError):
            return False

    def counts(self) -> dict[str, int]:
        self.es_call("POST", "querystore_*/_refresh")
        rows = self.es_call("GET", "_cat/indices/querystore_*?format=json&h=index&expand_wildcards=all")
        return {row["index"]: int(self.es_call("GET", f"{row['index']}/_count")["count"])
                for row in sorted(rows, key=lambda row: row["index"])}

    def documents_written(self) -> int:
        """Documents written to QueryStore's indices since their shards opened (restore or ES start)."""
        stats = self.es_call("GET", "querystore_*/_stats/indexing")
        return sum(int(index["primaries"]["indexing"]["index_total"])
                   for index in stats.get("indices", {}).values())

    @staticmethod
    def running(name: str) -> bool:
        result = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", name],
                                capture_output=True, text=True)
        return result.returncode == 0 and result.stdout.strip() == "true"

    def wait_backend_healthy(self, timeout: int = 1800) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", self.backend],
                                    capture_output=True, text=True).stdout.strip()
            if status == "healthy":
                return
            time.sleep(5)
        raise RuntimeError(f"{self.backend} did not become healthy within {timeout}s")

    def reset_snapshot_dir(self) -> None:
        docker("exec", "-u", "0", self.es, "sh", "-c",
               f"rm -rf '{SNAPSHOT_DIR}' && mkdir -p '{SNAPSHOT_PARENT}' && chown 1000:0 '{SNAPSHOT_PARENT}'")

    def remove_snapshot_repository(self) -> None:
        try:
            self.es_call("DELETE", f"_snapshot/{REPOSITORY}")
        except RuntimeError:
            pass
        docker("exec", "-u", "0", self.es, "rm", "-rf", SNAPSHOT_DIR)


def _build_runtime_properties(db_name: str, db_user: str, db_conn_pwd: str) -> str:
    enc_key = b64encode(os.urandom(16)).decode("ascii")
    enc_vec = b64encode(os.urandom(16)).decode("ascii")
    url = (
        f"jdbc:mysql://db:3306/{db_name}"
        "?autoReconnect=true&sessionVariables=default_storage_engine=InnoDB"
        "&useUnicode=true&characterEncoding=UTF-8"
    )
    lines = [
        "auto_update_database=true",
        "connection.driver_class=com.mysql.jdbc.Driver",
        f"connection.username={db_user}",
        f"connection.password={db_conn_pwd}",
        f"connection.url={url}",
        f"encryption.key={enc_key}",
        f"encryption.vector={enc_vec}",
        "module.allow_web_admin=true",
        "hibernate.search.backend.type=lucene",
        "hibernate.search.backend.analysis.configurer=luceneConfig",
        "optimized.startup=false",
        "referencedemodata.createDemoPatients=false",
        "querystore.elasticsearch.uri=http://elasticsearch:9200",
        "admin.password.locked=false",
    ]
    return "\n".join(lines) + "\n"


def _restore_openmrs_unit(baseline: Baseline, stack: Stack) -> None:
    say(f"==> loading the OpenMRS database from {baseline.image}")
    stack.db_client("mariadb", stdin=(
        f"DROP DATABASE IF EXISTS `{stack.db_name}`;\n"
        f"CREATE DATABASE `{stack.db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;\n"
        f"GRANT ALL PRIVILEGES ON `{stack.db_name}`.* TO '{stack.db_user}'@'%';\nFLUSH PRIVILEGES;\n"))
    baseline.copy_to(DATABASE_FILE, stack.db, "/tmp")
    docker("exec", stack.db, "sh", "-c",
           f'gunzip -c /tmp/{DATABASE_FILE} | mariadb --user=root --password="$MYSQL_ROOT_PASSWORD" '
           f'--default-character-set=utf8mb4 "{stack.db_name}"; status=$?; '
           f'rm -f /tmp/{DATABASE_FILE}; exit $status')

    say("==> restoring QueryStore's index with the Elasticsearch snapshot API")
    for index in stack.counts():
        stack.es_call("DELETE", index)
    stack.reset_snapshot_dir()
    baseline.copy_to("es-snapshot", stack.es, SNAPSHOT_PARENT)
    docker("exec", "-u", "0", stack.es, "chown", "-R", "1000:0", SNAPSHOT_DIR)
    stack.es_call("PUT", f"_snapshot/{REPOSITORY}?verify=false",
                  {"type": "fs", "settings": {"location": SNAPSHOT_DIR, "readonly": True}})
    restored = stack.es_call(
        "POST", f"_snapshot/{REPOSITORY}/{SNAPSHOT}/_restore?wait_for_completion=true",
        {"indices": "querystore_*", "include_global_state": False, "include_aliases": True},
        timeout=7200,
    )
    if restored.get("snapshot", {}).get("shards", {}).get("failed", 1) != 0:
        raise RuntimeError(f"snapshot restore reported failed shards: {restored}")
    stack.remove_snapshot_repository()

    if stack.mode == "sandbox":
        say("==> restoring OpenMRS Lucene indexes and runtime properties")
        backend_image = docker("inspect", "-f", "{{.Config.Image}}", stack.backend).strip()
        if not backend_image or backend_image == "true":
            backend_image = "harness-openmrs-backend:92cd19c480b5-temurin"
        with tempfile.TemporaryDirectory(prefix="sandbox-omrs-data-") as scratch:
            runtime_props = Path(scratch) / "openmrs-runtime.properties"
            runtime_props.write_text(
                _build_runtime_properties(stack.db_name, stack.db_user, stack.db_secret),
                encoding="utf-8",
            )
            docker("cp", str(runtime_props), f"{stack.backend}:/openmrs/data/openmrs-runtime.properties")
        baseline.copy_to(LUCENE_ARCHIVE_FILE, stack.backend, "/openmrs/data")
        docker(
            "run", "--rm", "--user", "0", "--volumes-from", stack.backend, "--entrypoint", "sh",
            backend_image, "-c",
            f"set -eu; mkdir -p {OPENMRS_LUCENE_DIR}; rm -rf {OPENMRS_LUCENE_DIR}/*; "
            f"tar -xzf /openmrs/data/{LUCENE_ARCHIVE_FILE} -C {OPENMRS_LUCENE_DIR}; "
            f"rm -f /openmrs/data/{LUCENE_ARCHIVE_FILE}; "
            "rm -rf /openmrs/data/.openmrs-lib-cache/chartsearchai /openmrs/data/.openmrs-lib-cache/querystore; "
            "chown -R 1001:999 /openmrs/data",
        )


def _restore_postgres_dump(
    baseline: Baseline,
    dump_file: str,
    container: str,
    admin_user: str,
    owner_user: str,
    database: str,
) -> None:
    say(f"==> restoring PostgreSQL database {database} into {container}")
    baseline.copy_to(dump_file, container, "/tmp")
    recreate_sql = (
        f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        f"WHERE datname = '{database}' AND pid <> pg_backend_pid();\n"
        f"DROP DATABASE IF EXISTS \"{database}\";\n"
        f"CREATE DATABASE \"{database}\" OWNER \"{owner_user}\" ENCODING 'UTF8';\n"
    )
    docker(
        "exec", "-i", container,
        "psql", "--username", admin_user, "--dbname", "postgres", "-v", "ON_ERROR_STOP=1",
        stdin=recreate_sql,
    )
    docker(
        "exec", container, "bash", "-c",
        f'set -o pipefail; gunzip -c /tmp/{dump_file} | '
        f'psql --username="{admin_user}" --dbname="{database}" --set=ON_ERROR_STOP=1 >/dev/null; '
        f'status=$?; rm -f /tmp/{dump_file}; exit $status',
    )


def cmd_check(args: argparse.Namespace) -> int:
    defaults = mode_defaults(args.mode)
    settings = load_settings(args.mode)
    with Baseline(
        selected_image(settings, args.pin, mode=args.mode),
        expected_schema=str(defaults["schema"]),
    ) as baseline:
        manifest = baseline.manifest()
    if args.mode == "sandbox":
        say(
            f"Sandbox baseline {baseline.image}: "
            f"{manifest.get('openmrs', {}).get('patients', 0)} patients, "
            f"{sum(manifest.get('indices', {}).values())} QueryStore docs, "
            f"{manifest.get('openelis', {}).get('samples', 0)} OpenELIS samples, "
            f"{manifest.get('shr', {}).get('patients', 0)} SHR patients"
        )
    else:
        say(f"HIV baseline {baseline.image}: {sum(manifest['indices'].values())} indexed documents")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    defaults = mode_defaults(args.mode)
    settings = load_settings(args.mode)
    stack = Stack(settings, mode=args.mode)
    with Baseline(
        selected_image(settings, args.pin, mode=args.mode),
        expected_schema=str(defaults["schema"]),
    ) as baseline:
        manifest = baseline.manifest()
        writers = (
            [stack.proxy, stack.gateway, stack.backend, stack.shr_hapi, stack.openelis_sidecar, stack.openelis_app]
            if args.mode == "sandbox"
            else [stack.backend]
        )
        for container in writers:
            if container and stack.running(container):
                docker("stop", container)

        if args.mode == "sandbox":
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                futures = [
                    pool.submit(_restore_openmrs_unit, baseline, stack),
                    pool.submit(
                        _restore_postgres_dump,
                        baseline, OPENELIS_DB_FILE, stack.openelis_db, "postgres", "clinlims", "clinlims",
                    ),
                    pool.submit(
                        _restore_postgres_dump,
                        baseline, SHR_DB_FILE, stack.shr_db, stack.shr_db_user, stack.shr_db_user, stack.shr_db_name,
                    ),
                ]
                for fut in concurrent.futures.as_completed(futures):
                    fut.result()
            baseline.extract_file(LAUNCHPAD_FILE, args.local_state / LAUNCHPAD_FILE)
        else:
            _restore_openmrs_unit(baseline, stack)

    record_restore(args.local_state, manifest, stack.db_name, baseline.image, mode=args.mode)
    if args.mode == "sandbox":
        say(
            f"    restored all 3 stores ({manifest.get('openmrs', {}).get('patients', 0)} patients, "
            f"{sum(manifest['indices'].values())} QueryStore docs, "
            f"{manifest.get('openelis', {}).get('samples', 0)} OpenELIS samples, "
            f"{manifest.get('shr', {}).get('observations', 0)} SHR observations)"
        )
    else:
        say(f"    restored the database and {sum(manifest['indices'].values())} indexed documents")
    return 0


def record_restore(
    state: Path,
    manifest: dict,
    database: str,
    image: str,
    *,
    mode: str = "hiv",
) -> None:
    """Record which baseline the running stack holds, as seeding from the HIV dump does."""
    state.mkdir(parents=True, exist_ok=True)
    dataset = manifest.get("dataset") or {}
    receipt = {
        "schema_version": "validation_corpus.v1",
        "mode": mode,
        "target_database": database,
        "source_release": manifest.get("source_release"),
        "dump_sha256": dataset.get("sha256"),
        "dump_bytes": dataset.get("bytes"),
        "source_schema": dataset.get("source_schema"),
        "baseline_image": image,
        "restored_at": datetime.now(timezone.utc).isoformat(),
    }
    (state / "corpus-provenance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


DEPLOYED_MODULES = ("chartsearchai", "querystore")


def cmd_record_deployed(args: argparse.Namespace) -> int:
    """Record the module builds OpenMRS now loads, after it restarted on them.

    The backend mounts the built modules, so once it has restarted, the build
    provenance is what is deployed. Without this record the identity check reads
    every rebuild as a stale deployment.
    """
    state = args.local_state
    validated: list[tuple[str, str, str]] = []
    for module in DEPLOYED_MODULES:
        built = state / "module-provenance" / f"{module}-1.0.0-SNAPSHOT.omod.provenance.json"
        if not built.is_file():
            raise RuntimeError(f"no build provenance for {module} at {built}; build the modules first")
        raw = built.read_text(encoding="utf-8")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"malformed build provenance for {module} at {built}; build the modules first") from exc
        commit = payload.get("source_commit") if isinstance(payload, dict) else None
        if not isinstance(commit, str) or not commit.strip():
            raise RuntimeError(f"invalid build provenance for {module} at {built}; build the modules first")
        validated.append((module, raw, commit[:9]))
    for module, raw, short_commit in validated:
        (state / f"deployed-{module}-omod.json").write_text(raw, encoding="utf-8")
        say(f"recorded deployed {module} {short_commit}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    defaults = mode_defaults(args.mode)
    settings = load_settings(args.mode)
    stack = Stack(settings, mode=args.mode)
    with Baseline(
        selected_image(settings, args.pin, mode=args.mode),
        expected_schema=str(defaults["schema"]),
    ) as baseline:
        manifest = baseline.manifest()
    stack.wait_backend_healthy()
    stack.require_modules_started()
    if stack.embedding() != manifest["embedding"]:
        raise RuntimeError("OpenMRS loads a different embedding model than the baseline was built with; "
                           "rebuild the baseline with REBUILD_BASELINE=1")
    if args.mode == "hiv":
        stack.rest("searchindexupdate", method="POST", timeout=1800)
    deadline = time.monotonic() + 600
    while not stack.index_complete():
        if time.monotonic() > deadline:
            raise RuntimeError("QueryStore did not report the restored index complete within 10 minutes")
        time.sleep(10)
    counts = stack.counts()
    if counts != manifest["indices"]:
        raise RuntimeError(f"QueryStore document counts {counts} differ from the baseline {manifest['indices']}")
    written = stack.documents_written()
    if args.mode == "sandbox":
        if written != 0:
            raise RuntimeError(f"QueryStore re-indexed {written} document(s) after baseline restore (expected 0)")
        search_res = stack.rest("concept?q=HIV&limit=1", timeout=60)
        if not (isinstance(search_res, dict) and search_res.get("results")):
            raise RuntimeError("OpenMRS Lucene search returned no results for concept?q=HIV after restore")
        oe_actual = stack.openelis_counts()
        oe_expected = manifest.get("openelis") or {}
        if oe_actual != oe_expected:
            raise RuntimeError(f"OpenELIS counts {oe_actual} differ from baseline {oe_expected}")
        shr_actual = stack.shr_counts()
        shr_expected = manifest.get("shr") or {}
        if shr_actual != shr_expected:
            raise RuntimeError(f"SHR counts {shr_actual} differ from baseline {shr_expected}")
        launchpad = args.local_state / LAUNCHPAD_FILE
        expected_html_meta = (manifest.get("artifacts") or {}).get(LAUNCHPAD_FILE) or {}
        if expected_html_meta.get("sha256"):
            if not launchpad.is_file():
                raise RuntimeError(f"Missing restored launchpad at {launchpad}")
            actual_html = _file_sha256_and_bytes(launchpad)
            if actual_html["sha256"] != expected_html_meta["sha256"]:
                raise RuntimeError(
                    f"Restored {LAUNCHPAD_FILE} SHA-256 {actual_html['sha256']} != {expected_html_meta['sha256']}"
                )
        say(
            f"OK: {sum(counts.values())} QueryStore docs, Lucene ready, "
            f"{oe_actual['samples']} OpenELIS samples, {shr_actual['patients']} SHR patients "
            f"(0 documents re-embedded)"
        )
        return 0
    say(f"{sum(counts.values())} documents match the baseline; "
        + (f"QueryStore wrote {written} documents after the restore" if written else "nothing was re-embedded"))
    return 0


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def _capture_lucene_archive(stack: Stack, destination: Path) -> dict[str, object]:
    raw_tar = subprocess.run(
        ["docker", "cp", f"{stack.backend}:{OPENMRS_LUCENE_DIR}", "-"],
        capture_output=True,
    )
    if raw_tar.returncode != 0:
        raise RuntimeError(
            f"failed to copy {OPENMRS_LUCENE_DIR} from {stack.backend}: "
            f"{raw_tar.stderr.decode(errors='replace').strip()}"
        )
    file_count = 0
    with (
        tarfile.open(fileobj=io.BytesIO(raw_tar.stdout), mode="r:*") as src,
        tarfile.open(destination, mode="w:gz", compresslevel=6) as dst,
    ):
        for member in sorted(src.getmembers(), key=lambda m: m.name):
            parts = member.name.split("/", 1)
            rel = parts[1] if len(parts) == 2 else ""
            if not rel:
                continue
            info = tarfile.TarInfo(name=rel)
            info.size = member.size
            info.mode = member.mode
            info.type = member.type
            info.mtime = 0
            info.uid = 1001
            info.gid = 999
            if member.isfile():
                extracted = src.extractfile(member)
                dst.addfile(info, extracted)
                file_count += 1
            elif member.isdir():
                dst.addfile(info)
    if file_count == 0:
        raise RuntimeError(f"OpenMRS Lucene directory {OPENMRS_LUCENE_DIR} is empty; run searchindexupdate first")
    meta = _file_sha256_and_bytes(destination)
    meta["file_count"] = file_count
    return meta


def cmd_export(args: argparse.Namespace) -> int:
    defaults = mode_defaults(args.mode)
    settings = load_settings(args.mode)
    stack = Stack(settings, mode=args.mode)
    if args.mode == "sandbox":
        stack.require_modules_started()
    if not stack.index_complete():
        raise RuntimeError("QueryStore's index is not complete; wait for indexing to finish")
    receipt_path = args.local_state / "corpus-provenance.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else {}
    manifest: dict[str, object] = {
        "schema_version": str(defaults["schema"]),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {"sha256": receipt.get("dump_sha256"), "bytes": receipt.get("dump_bytes"),
                    "source_schema": receipt.get("source_schema")},
        "embedding": stack.embedding(),
        "elasticsearch_version": stack.es_call("GET", "/")["version"]["number"],
        "built_from": {
            "umbrella_commit": git(ROOT, "rev-parse", "HEAD"),
            "querystore_source_tree": git(ROOT / "targets" / "querystore", "rev-parse", "HEAD^{tree}"),
        },
    }
    if args.mode == "sandbox":
        launchpad_src = args.launchpad or (SANDBOX_LOCAL_STATE / "corpus-full" / LAUNCHPAD_FILE)
        if not launchpad_src.is_file():
            raise RuntimeError(f"Sandbox launchpad not found at {launchpad_src}")
        corpus_manifest_src = args.corpus_manifest or (launchpad_src.parent / "corpus-manifest.json")
        source_release = "datasets-v0.2.0"
        if corpus_manifest_src.is_file():
            cm = json.loads(corpus_manifest_src.read_text(encoding="utf-8"))
            source_release = str(cm.get("source_release") or source_release)
        manifest["source_release"] = source_release
        manifest["openmrs"] = stack.openmrs_counts()
        manifest["openelis"] = stack.openelis_counts()
        manifest["shr"] = stack.shr_counts()
        built_from = dict(manifest["built_from"])  # type: ignore[arg-type]
        built_from["chartsearchai_source_tree"] = git(ROOT / "targets" / "chartsearchai", "rev-parse", "HEAD^{tree}")
        built_from["med_agent_hub_commit"] = git(ROOT / "targets" / "med-agent-hub", "rev-parse", "HEAD")
        manifest["built_from"] = built_from

    work = args.output.with_name(args.output.name + ".partial")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    if args.mode == "sandbox":
        say("==> stopping OpenMRS, OpenELIS, and SHR writers for consistent multi-store capture")
        for container in (stack.proxy, stack.gateway, stack.backend, stack.shr_hapi, stack.openelis_sidecar, stack.openelis_app):
            if container and stack.running(container):
                docker("stop", container)
    else:
        say(f"==> stopping {stack.backend} so the database and index are captured together")
        docker("stop", stack.backend)
    try:
        manifest["indices"] = stack.counts()
        stack.reset_snapshot_dir()
        stack.es_call("PUT", f"_snapshot/{REPOSITORY}", {"type": "fs", "settings": {"location": SNAPSHOT_DIR}})
        say("==> snapshotting QueryStore's index with the Elasticsearch snapshot API")
        created = stack.es_call("PUT", f"_snapshot/{REPOSITORY}/{SNAPSHOT}?wait_for_completion=true",
                                {"indices": "querystore_*", "include_global_state": False}, timeout=7200)
        if created.get("snapshot", {}).get("state") != "SUCCESS":
            raise RuntimeError(f"snapshot did not succeed: {created}")
        docker("cp", f"{stack.es}:{SNAPSHOT_DIR}", str(work / "es-snapshot"))
        stack.remove_snapshot_repository()
        say("==> dumping the OpenMRS database")
        with (work / DATABASE_FILE).open("wb") as output:
            dump = subprocess.run(
                ["docker", "exec", stack.db, "bash", "-c",
                 'set -o pipefail; mariadb-dump --user=root --password="$MYSQL_ROOT_PASSWORD" '
                 '--single-transaction --routines --triggers --default-character-set=utf8mb4 '
                 f'"{stack.db_name}" | gzip -6'],
                stdout=output, stderr=subprocess.PIPE,
            )
        if dump.returncode != 0:
            raise RuntimeError(f"database dump failed: {dump.stderr.decode(errors='replace').strip()}")
        if args.mode == "sandbox":
            say("==> archiving OpenMRS Lucene indexes")
            manifest["lucene"] = _capture_lucene_archive(stack, work / LUCENE_ARCHIVE_FILE)
            say("==> dumping OpenELIS clinlims PostgreSQL database")
            with (work / OPENELIS_DB_FILE).open("wb") as output:
                oe_dump = subprocess.run(
                    ["docker", "exec", stack.openelis_db, "bash", "-c",
                     'set -o pipefail; pg_dump --username=postgres --no-acl --dbname=clinlims | gzip -6'],
                    stdout=output, stderr=subprocess.PIPE,
                )
            if oe_dump.returncode != 0:
                raise RuntimeError(f"OpenELIS dump failed: {oe_dump.stderr.decode(errors='replace').strip()}")
            say("==> dumping Central SHR PostgreSQL database")
            with (work / SHR_DB_FILE).open("wb") as output:
                shr_dump = subprocess.run(
                    ["docker", "exec", stack.shr_db, "bash", "-c",
                     'set -o pipefail; pg_dump --username="$POSTGRES_USER" --no-owner --no-acl --dbname="$POSTGRES_DB" | gzip -6'],
                    stdout=output, stderr=subprocess.PIPE,
                )
            if shr_dump.returncode != 0:
                raise RuntimeError(f"SHR dump failed: {shr_dump.stderr.decode(errors='replace').strip()}")
            shutil.copy2(launchpad_src, work / LAUNCHPAD_FILE)
            manifest["artifacts"] = {
                fn: _file_sha256_and_bytes(work / fn)
                for fn in (DATABASE_FILE, LUCENE_ARCHIVE_FILE, OPENELIS_DB_FILE, SHR_DB_FILE, LAUNCHPAD_FILE)
            }
    finally:
        if not args.leave_stopped:
            docker("start", stack.backend)
            stack.wait_backend_healthy()
            docker("start", stack.proxy)
            if args.mode == "sandbox":
                for container in (stack.gateway, stack.shr_hapi, stack.openelis_sidecar, stack.openelis_app):
                    if container:
                        docker("start", container)

    (work / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if args.mode == "sandbox":
        (work / "Dockerfile").write_text(
            "FROM scratch\n"
            f'LABEL org.opencontainers.image.source="{SOURCE_URL}"\n'
            'LABEL org.opencontainers.image.description="OpenClinAI clinical sandbox baseline: '
            'OpenMRS (DB, Lucene, QueryStore ES snapshot), OpenELIS clinlims, Central HAPI v8 SHR, and sandbox.html"\n'
            "COPY es-snapshot /baseline/es-snapshot\n"
            f"COPY {DATABASE_FILE} {LUCENE_ARCHIVE_FILE} {OPENELIS_DB_FILE} {SHR_DB_FILE} {LAUNCHPAD_FILE} manifest.json /baseline/\n",
            encoding="utf-8",
        )
    else:
        (work / "Dockerfile").write_text(
            "FROM scratch\n"
            f'LABEL org.opencontainers.image.source="{SOURCE_URL}"\n'
            'LABEL org.opencontainers.image.description="OpenClinAI HIV research baseline: '
            'OpenMRS database and QueryStore Elasticsearch snapshot"\n'
            "COPY es-snapshot /baseline/es-snapshot\n"
            f"COPY {DATABASE_FILE} manifest.json /baseline/\n",
            encoding="utf-8",
        )
    shutil.rmtree(args.output, ignore_errors=True)
    os.replace(work, args.output)
    local_image = str(defaults["local_image"])
    if subprocess.run(["docker", "build", "-q", "-t", local_image, str(args.output)]).returncode != 0:
        raise RuntimeError(f"could not build {local_image}")
    size = sum(path.stat().st_size for path in args.output.rglob("*") if path.is_file())
    say(f"exported {local_image} ({size / 1e9:.2f} GB, {sum(manifest['indices'].values())} indexed documents)")  # type: ignore[union-attr]
    if args.mode == "sandbox":
        say(f"Reset to it with BASELINE={local_image} make sandbox-reset; "
            "publish it with make sandbox-baseline-publish [NAME=<name>].")
    else:
        say(f"Reset to it with BASELINE={local_image} make chartsearch-research-setup; "
            "publish it with make hiv-baseline-publish [NAME=<name>].")
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    defaults = mode_defaults(args.mode)
    registry = str(defaults["registry"])
    manifest_path = args.output / "manifest.json"
    if not manifest_path.is_file():
        hint = "make sandbox-baseline-bake" if args.mode == "sandbox" else "make hiv-baseline-export"
        raise RuntimeError(f"no exported baseline in {args.output}; run {hint} first")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if args.name:
        tag = args.name
    elif args.tag:
        tag = args.tag
    elif args.mode == "sandbox":
        tag = str(defaults["default_tag"])
    else:
        tag = f"hiv-{manifest['created_at'][:19].replace('-', '').replace(':', '').replace('T', '-')}"
    with tempfile.TemporaryDirectory(prefix="baseline-publish-") as scratch:
        metadata = Path(scratch) / "metadata.json"
        say(f"==> pushing {registry}:{tag} for linux/amd64 and linux/arm64")
        pushed = subprocess.run([
            "docker", "buildx", "build", "--platform", "linux/amd64,linux/arm64", "--provenance=false",
            "--push", "--metadata-file", str(metadata), "-t", f"{registry}:{tag}", str(args.output),
        ])
        if pushed.returncode != 0:
            raise RuntimeError(f"could not push {registry}:{tag}; log in with docker login ghcr.io first")
        digest = json.loads(metadata.read_text(encoding="utf-8"))["containerimage.digest"]
    image = f"{registry}@{digest}"
    say(f"published {image} ({registry}:{tag})")
    if args.name:
        target = "make sandbox-reset" if args.mode == "sandbox" else "make chartsearch-research-setup"
        say(f"Reset to it with BASELINE={registry}:{tag} {target}")
    else:
        args.pin.parent.mkdir(parents=True, exist_ok=True)
        args.pin.write_text(json.dumps({"image": image, "tag": tag}, indent=2) + "\n", encoding="utf-8")
        say(f"pinned as the default in {args.pin}; commit it")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "restore", "verify", "record-deployed", "export", "publish"))
    parser.add_argument("--mode", choices=("hiv", "sandbox"), default="hiv",
                        help="hiv (OpenMRS+ES) or sandbox (OpenMRS+Lucene+ES+OpenELIS+SHR+sandbox.html)")
    parser.add_argument("--name", help="publish: push as this tag without changing the default")
    parser.add_argument("--tag", help="publish: tag for the pinned default baseline")
    parser.add_argument("--pin", type=Path, default=None, help="file pinning the default baseline")
    parser.add_argument("--output", type=Path, default=None, help="exported baseline directory")
    parser.add_argument("--local-state", type=Path, default=None,
                        help="receipts describing what the running stack holds")
    parser.add_argument("--launchpad", type=Path, default=None,
                        help="sandbox export: path to generated sandbox.html")
    parser.add_argument("--corpus-manifest", type=Path, default=None,
                        help="sandbox export: path to corpus-manifest.json")
    parser.add_argument("--leave-stopped", action="store_true",
                        help="export: leave writer containers stopped after capture")
    args = parser.parse_args()
    defaults = mode_defaults(args.mode)
    if args.pin is None:
        args.pin = defaults["pin"]
    if args.output is None:
        args.output = defaults["output"]
    if args.local_state is None:
        args.local_state = defaults["local_state"]
    command = {"check": cmd_check, "restore": cmd_restore, "verify": cmd_verify,
               "record-deployed": cmd_record_deployed,
               "export": cmd_export, "publish": cmd_publish}[args.command]
    try:
        return command(args)
    except Unavailable as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return UNAVAILABLE
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
