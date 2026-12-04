#!/usr/bin/env python3
"""Exercise E3 request persistence/idempotency and GraphQL ownership on disposable H2."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid

from playwright.sync_api import expect, sync_playwright
import room_cycle

FRONTEND = Path(__file__).resolve().parents[2]
WORKSPACE = FRONTEND.parent
E3 = FRONTEND / "evaluacion-3"
os.environ["PATH"] = (
    str(E3 / "scripts") + os.pathsep + os.environ.get("PATH", "")
)
sys.path.insert(0, str(FRONTEND / "scripts"))
import test_frontend_local as frontend_harness  # noqa: E402
from test_frontend_local import (  # noqa: E402
    BACKEND_PATHS,
    SERVICES,
    free_port,
    free_port_block,
    start_services,
    stop_services,
    wait_frontend,
    wait_health,
)

HEALTH_PROBE_FAILURES: dict[str, str] = {}
_wait_health = frontend_harness.wait_health


def tracked_wait_health(runtime: Path, name: str, timeout: float = 25) -> None:
    try:
        _wait_health(runtime, name, timeout)
    except Exception as error:
        HEALTH_PROBE_FAILURES[name] = f"{type(error).__name__}: {error}"
        raise


frontend_harness.wait_health = tracked_wait_health

RUN_ID_PATTERN = re.compile(r"RUN-E3-P02P03-[0-9]{2,}")
ACCOUNT_QUERY = """
query AccountProbe($readerId: ID, $first: Int!, $page: Int!) {
  account(readerId: $readerId, first: $first, page: $page) {
    reader { id }
    totalLoans
    loans {
      id mode state
      items { copyId title document { id title } }
      assessment { loanId amount currency state }
    }
  }
}
"""
PAGE_LIMIT_QUERY = """
query AccountPageProbe($readerId: ID, $first: Int!, $page: Int!) {
  account(readerId: $readerId, first: $first, page: $page) {
    reader { id }
    totalLoans
    page
    hasMore
  }
}
"""
OWNER_QUERY = """
query OwnerProbe($readerId: ID!) {
  account(readerId: $readerId) { reader { id email } totalLoans }
}
"""
COST_QUERY = "query CostProbe { " + " ".join(
    f"a{index}: account {{ totalLoans }}" for index in range(101)
) + " }"


def compact_graphql(query: str) -> str:
    """Match the backend's text validator, which rejects control characters."""
    return " ".join(query.split())


ACCOUNT_QUERY = compact_graphql(ACCOUNT_QUERY)
PAGE_LIMIT_QUERY = compact_graphql(PAGE_LIMIT_QUERY)
OWNER_QUERY = compact_graphql(OWNER_QUERY)
COST_QUERY = compact_graphql(COST_QUERY)


class RunAbort(RuntimeError):
    """A prerequisite failed; the sanitized report is still written."""


class RunBlocked(RunAbort):
    """A test prerequisite was unavailable; no product protocol was executed."""


class DeferredTemporaryDirectory:
    """Keep mounted files alive until Docker resources have been stopped."""

    def __init__(self, prefix: str):
        self.path = Path(tempfile.mkdtemp(prefix=prefix))

    def __enter__(self):
        return str(self.path)

    def __exit__(self, _exc_type, _exc_value, _traceback):
        return False

    def cleanup(self):
        shutil.rmtree(self.path, ignore_errors=True)


def source_hash() -> str:
    paths = sorted((FRONTEND / "src").rglob("*"))
    paths += sorted((FRONTEND / "config").rglob("*"))
    paths += [
        FRONTEND / name
        for name in ("vite.config.ts", "package.json", "pnpm-lock.yaml")
    ]
    digest = hashlib.sha256()
    for path in paths:
        if path.is_file():
            digest.update(path.relative_to(FRONTEND).as_posix().encode() + b"\0")
            digest.update(path.read_bytes())
    return digest.hexdigest()


def tree_hash(root: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = sorted(path for path in root.rglob("*") if path.is_file())
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest(), len(files)


def screenshot_reference(path: Path, run_dir: Path) -> str:
    """Keep evidence links portable for both in-repo and external run outputs."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(E3.resolve()).as_posix()
    except ValueError:
        return resolved.relative_to(run_dir.resolve()).as_posix()


def json_response(response) -> dict:
    try:
        value = json.loads(response.read())
        return value if isinstance(value, dict) else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


class Api:
    def __init__(self, runtime: Path):
        self.runtime = runtime.resolve()
        self.profile = json.loads((self.runtime / "profile.json").read_text())
        self.base = f"https://localhost:{self.profile['ports']['gateway']}/api"
        self.tls = ssl.create_default_context(cafile=str(self.runtime / "setup/ca.crt"))
        self.credentials = json.loads((self.runtime / "demo-credentials.json").read_text())

    def call(self, method: str, path: str, body=None, token=None, key=None):
        correlation = str(uuid.uuid4())
        headers = {
            "Accept": "application/json",
            "X-Correlation-ID": correlation,
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        request = urllib.request.Request(
            self.base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers=headers,
            method=method,
        )
        try:
            response = urllib.request.urlopen(request, context=self.tls, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        result = json_response(response)
        return (
            response.status,
            result,
            response.headers.get("X-Correlation-ID", correlation),
        )

    def login(self, role: str):
        status, result, correlation = self.call(
            "POST", "/auth/login", self.credentials[role]
        )
        if status != 200 or not result.get("token"):
            raise RunAbort(f"login_{role}_failed")
        return result["token"], correlation


def graphql_result(status: int, payload: dict, correlation: str) -> dict:
    errors = [
        {
            "code": error.get("extensions", {}).get("code", ""),
            "path": error.get("path", []),
        }
        for error in payload.get("errors", [])
        if isinstance(error, dict)
    ]
    data = payload.get("data")
    account = data.get("account") if isinstance(data, dict) else None
    projected = None
    if isinstance(account, dict):
        projected_loans = []
        for loan in account.get("loans", []):
            items = []
            for item in loan.get("items", []):
                document = item.get("document")
                items.append({
                    "copy_id": item.get("copyId"),
                    "title": item.get("title"),
                    "document_id": document.get("id") if isinstance(document, dict) else None,
                })
            assessment = loan.get("assessment")
            projected_loans.append({
                "id": loan.get("id"),
                "mode": loan.get("mode"),
                "state": loan.get("state"),
                "items": items,
                "assessment": assessment if isinstance(assessment, dict) else None,
            })
        projected = {
            "reader_id": account.get("reader", {}).get("id"),
            "total_loans": account.get("totalLoans"),
            "loans": projected_loans,
        }
    return {
        "http_status": status,
        "correlation_id": correlation,
        "account": projected,
        "errors": errors,
        "problem": {
            "code": error_code(payload),
            "message": safe_message(
                payload.get("error", {}).get("message")
                or payload.get("message")
                or payload.get("detail")
            ),
            "payload_keys": sorted(payload.keys()),
        } if status >= 400 or not data and not errors else None,
    }


def safe_message(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"/tmp/[^\s:]+", "<tmp-path>", value)
    text = re.sub(r"(?i)(https?://)[^/@\s]+@", r"\1[REDACTED]@", text)
    text = re.sub(
        r"(?i)\b(token|password|secret|authorization|cookie|api[_-]?key|private[_ -]?key)"
        r"\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        text,
    )
    text = re.sub(
        r"\b[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[REDACTED_EMAIL]",
        text,
    )
    return text[:240]


def trace_for(log_dir: Path, correlation: str) -> dict:
    events = []
    for log_path in sorted(log_dir.glob("*.log")):
        for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if item.get("correlationId") == correlation:
                events.append({
                    "service": item.get("service", log_path.stem),
                    "method": item.get("method", ""),
                    "status": item.get("status"),
                    "event": item.get("event", ""),
                })
    return {
        "correlation_id": correlation,
        "services": sorted({item["service"] for item in events}),
        "events": events,
    }


def wait_for_trace(
    log_dir: Path,
    correlation: str,
    service: str,
    status: int,
    timeout: float = 5,
) -> dict:
    deadline = time.monotonic() + timeout
    trace = trace_for(log_dir, correlation)
    while time.monotonic() < deadline:
        if any(
            event.get("service") == service and event.get("status") == status
            for event in trace["events"]
        ):
            return trace
        time.sleep(0.1)
        trace = trace_for(log_dir, correlation)
    return trace


def secret_manager_probe(
    runtime: Path,
    port: int,
    scope: str,
    token: str,
    correlation: str,
) -> dict:
    """Call the H2 secret endpoint but return no secret values to the caller."""
    request = urllib.request.Request(
        f"https://localhost:{port}/v1/secrets/{scope}",
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + token,
            "X-Correlation-ID": correlation,
        },
        method="GET",
    )
    tls = ssl.create_default_context(cafile=str(runtime / "setup/ca.crt"))
    response = None
    try:
        try:
            response = urllib.request.urlopen(request, context=tls, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        payload = json_response(response)
        status = response.status
        returned_correlation = response.headers.get(
            "X-Correlation-ID", correlation
        )
        if status == 200:
            return {
                "status": status,
                "correlation_id": returned_correlation,
                "field_names": sorted(payload.keys()),
                "error_code": None,
            }
        return {
            "status": status,
            "correlation_id": returned_correlation,
            "field_names": [],
            "error_code": error_code(payload),
        }
    finally:
        if response is not None:
            response.close()


def error_code(payload: dict) -> str:
    return str(payload.get("error", {}).get("code", ""))


def check(record: dict, name: str, passed: bool, detail=None) -> bool:
    item = {"name": name, "passed": bool(passed)}
    if detail is not None:
        item["detail"] = detail
    record["checks"].append(item)
    print(("OK " if passed else "FAIL ") + name, flush=True)
    return bool(passed)


def require_check(record: dict, name: str, passed: bool, detail=None):
    if not check(record, name, passed, detail):
        raise RunAbort(name)


def http_event(
    record: dict,
    name: str,
    method: str,
    path: str,
    status: int,
    payload: dict,
    correlation: str,
    expected_status: int,
    expected_code: str | None = None,
) -> bool:
    actual_code = error_code(payload)
    passed = status == expected_status and (
        expected_code is None or actual_code == expected_code
    )
    record["http"].append({
        "name": name,
        "method": method,
        "path": path.split("?", 1)[0],
        "status": status,
        "error_code": actual_code or None,
        "correlation_id": correlation,
        "expected_status": expected_status,
        "expected_error_code": expected_code,
        "passed": passed,
    })
    return passed


def check_http(record, *args, detail=None):
    passed = http_event(record, *args)
    item = record["http"][-1]
    check(record, item["name"], passed, detail)
    if not passed:
        raise RunAbort(item["name"])


def service_log_summary(log_dir: Path) -> dict[str, dict]:
    summary = {}
    for log_path in sorted(log_dir.glob("*.log")):
        counts = {"job_retry": 0, "internal_error": 0}
        error_types = set()
        for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if item.get("event") in counts:
                counts[item["event"]] += 1
                if item.get("type"):
                    error_types.add(str(item["type"]))
        if any(counts.values()):
            summary[log_path.stem] = {
                **counts,
                "error_types": sorted(error_types),
            }
    return summary


def capture_service_start_failure(record: dict, error: Exception, log_dir: Path) -> None:
    match = re.search(r"El servicio local ([a-z-]+) no inició\.", str(error))
    if not match:
        return
    service = match.group(1)
    log_path = log_dir / f"{service}.log"
    content = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    safe_log = content[-2000:]
    safe_log = re.sub(r"/tmp/[^\s:]+", "<tmp-path>", safe_log)
    safe_log = re.sub(r"(?i)(https?://)[^/@\s]+@", r"\1[REDACTED]@", safe_log)
    safe_log = re.sub(
        r"(?i)\b(token|password|secret|authorization|cookie|api[_-]?key|private[_ -]?key)"
        r"(\s*[:=]\s*)([^,\s;]+)",
        r"\1\2[REDACTED]",
        safe_log,
    )
    safe_log = re.sub(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        "[REDACTED-EMAIL]",
        safe_log,
        flags=re.IGNORECASE,
    )
    safe_log = safe_log[-1200:]
    probe_error = HEALTH_PROBE_FAILURES.get(service)
    if probe_error:
        probe_error = re.sub(r"/tmp/[^\s:]+", "<tmp-path>", probe_error)[:500]
    error_types = sorted(set(re.findall(
        r"\b(?:[A-Za-z_$][\w$]*\.)*[A-Za-z_$][\w$]*(?:Exception|Error)\b",
        content,
    )))
    record.setdefault("harness_diagnostics", []).append({
        "stage": "start_h2_services",
        "service": service,
        "log_bytes": len(content.encode("utf-8")),
        "exception_types": error_types,
        "sanitized_log_tail": safe_log,
        "health_probe_error": probe_error,
    })


def create_docker_network(network: str, run_id: str) -> None:
    subprocess.run(
        [
            "docker", "network", "create", "--driver", "bridge",
            "--label", f"com.bec.e3.run={run_id}", network,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def cleanup_docker_network(network: str | None, run_id: str) -> dict:
    if not network:
        return {
            "labeled_containers_found": 0,
            "network_removed": False,
            "network_error": "network was not created",
        }
    containers = subprocess.run(
        [
            "docker", "ps", "-aq",
            "--filter", f"label=com.bec.e3.run={run_id}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    container_ids = [item for item in containers.stdout.splitlines() if item]
    if container_ids:
        subprocess.run(
            ["docker", "rm", "-f", *container_ids],
            capture_output=True,
            text=True,
            check=False,
        )
    removed_network = False
    network_error = None
    if network:
        result = subprocess.run(
            ["docker", "network", "rm", network],
            capture_output=True,
            text=True,
            check=False,
        )
        removed_network = result.returncode == 0
        if not removed_network:
            network_error = result.stderr.strip()[:300] or "network remove failed"
    return {
        "labeled_containers_found": len(container_ids),
        "network_removed": removed_network,
        "network_error": network_error,
    }


def stop_one(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def start_one(runtime: Path, jar: Path, backend_source: Path, logs_dir: Path, service: str):
    log = (logs_dir / f"{service}.log").open("a", encoding="utf-8")
    process = subprocess.Popen(
        [
            "java", "-Xms24m", "-Xmx160m", "-XX:ActiveProcessorCount=2",
            "-jar", str(jar), service, str(runtime),
        ],
        cwd=backend_source,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    log.close()
    wait_health(runtime, service)
    return process


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="RUN-E3-P02P03-01")
    parser.add_argument(
        "--output",
        type=Path,
        default=E3 / "evidencias/p02-p03",
    )
    args = parser.parse_args()
    if not RUN_ID_PATTERN.fullmatch(args.run_id):
        parser.error("--run-id debe tener el formato RUN-E3-P02P03-NN")
    os.environ["PATH"] = (
        str(E3 / "scripts") + os.pathsep + os.environ.get("PATH", "")
    )
    run_dir = args.output.resolve() / args.run_id
    report_path = run_dir / f"{args.run_id}.json"
    if run_dir.exists():
        parser.error(f"El directorio de evidencia ya existe; no se sobrescribe: {run_dir}")
    repository_head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=WORKSPACE.parent, text=True
    ).strip()
    git_status = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=WORKSPACE.parent,
        text=True,
    )
    run_dir.mkdir(parents=True)

    def handle_termination(signum, _frame):
        raise KeyboardInterrupt(f"signal {signum}")

    signal.signal(signal.SIGINT, handle_termination)
    signal.signal(signal.SIGTERM, handle_termination)

    record: dict = {
        "run_id": args.run_id,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": {
            "repository_head": repository_head,
            "working_tree": "clean" if not git_status else "dirty",
            "working_tree_status_sha256": hashlib.sha256(
                git_status.encode()
            ).hexdigest(),
            "working_tree_status_entries": len(git_status.splitlines()),
            "frontend_source_sha256": source_hash(),
            "backend_source": "git archive HEAD",
            "test_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        "environment": {
            "profile": "temporary H2",
            "browser": "Chromium headless / Playwright Python 1.55.0",
            "java_maven_toolchain": os.environ.get(
                "BEC_E3_JAVA_MAVEN_TOOLCHAIN", "host PATH"
            ),
            "java_container_image": os.environ.get(
                "BEC_E3_JAVA_IMAGE",
                "maven@sha256:3a4ab3276a087bf276f79cae96b1af04f53731bec53fb2e651aca79e4b10211e",
            ),
            "service_network": "dedicated per-run Docker bridge, removed afterward",
            "run_id": args.run_id,
            "graphql_limits": {
                "max_query_depth": 6,
                "max_query_complexity": 100,
                "depth_probe": (
                    "Not independently triggerable: schema.graphqls has no recursive "
                    "object path and its deepest valid selection is below depth 6."
                ),
            },
            "viewports": ["1440x900", "390x844"],
            "seed": "synthetic only",
            "oracle": "not used",
        },
        "checks": [],
        "http": [],
        "graphql": [],
        "traces": [],
        "screenshots": [],
    }

    stage = "initialization"
    processes = []
    frontend_server = None
    logs_dir = None
    backend = None
    browser = None
    page = None
    docker_network = None
    temp_context = None
    graphql_events: list[dict] = []
    policy_events: list[dict] = []

    try:
        temp_context = DeferredTemporaryDirectory(prefix="bec-e3-p02-p03-")
        with temp_context as temp_name:
            temp = Path(temp_name)
            runtime = temp / "runtime"
            backend_source = temp / "backend-source"
            backend_source.mkdir()
            logs_dir = temp / "service-logs"
            maven_repo = Path(
                os.environ.get(
                    "BEC_TEST_MAVEN_REPO", "/tmp/opencode/bec-e3-m2-user"
                )
            ).resolve()

            stage = "backend_snapshot_and_build"
            archive = subprocess.check_output(
                ["git", "archive", "--format=tar", "HEAD", *BACKEND_PATHS],
                cwd=WORKSPACE.parent,
            )
            subprocess.run(
                ["tar", "-xf", "-", "--strip-components=2", "-C", str(backend_source)],
                input=archive,
                check=True,
            )
            subprocess.run(
                [
                    "mvn", "-B", "-ntp", "-f", str(backend_source / "pom.xml"),
                    f"-Dmaven.repo.local={maven_repo}",
                    "-Dmaven.test.skip=true", "package",
                ],
                cwd=backend_source,
                check=True,
            )
            jar = backend_source / "target/bec.jar"
            record["version"]["backend_jar_sha256"] = hashlib.sha256(
                jar.read_bytes()
            ).hexdigest()

            stage = "create_disposable_h2"
            base_port = free_port_block(10)
            gateway_port = base_port + 9
            stage = "create_private_docker_network"
            docker_network = "bec-e3-" + uuid.uuid4().hex[:12]
            create_docker_network(docker_network, args.run_id)
            os.environ["BEC_E3_DOCKER_NETWORK"] = docker_network
            os.environ["BEC_E3_DOCKER_RUN_ID"] = args.run_id
            os.environ["BEC_E3_JAVA_IMAGE"] = os.environ.get(
                "BEC_E3_JAVA_IMAGE",
                "maven@sha256:3a4ab3276a087bf276f79cae96b1af04f53731bec53fb2e651aca79e4b10211e",
            )
            subprocess.run(
                [
                    sys.executable, str(backend_source / "scripts/setup.py"),
                    "--profile", "h2", "--docker", "--runtime", str(runtime),
                    "--base-port", str(base_port), "--gateway-port", str(gateway_port),
                ],
                cwd=backend_source,
                check=True,
            )
            stage = "configure_disposable_h2"
            bootstrap_path = runtime / "gateway/bootstrap.json"
            bootstrap = json.loads(bootstrap_path.read_text())
            bootstrap["loginRate"] = 10000
            bootstrap_path.write_text(json.dumps(bootstrap, indent=2) + "\n")
            bootstrap_path.chmod(0o600)
            stage = "start_h2_services"
            try:
                processes = start_services(runtime, jar, backend_source, temp)
            except Exception as error:
                capture_service_start_failure(record, error, logs_dir)
                raise
            stage = "probe_h2_secret_manager"
            runtime_profile = json.loads((runtime / "profile.json").read_text())
            secrets_port = runtime_profile["ports"]["secrets"]
            auth_bootstrap = json.loads(
                (runtime / "auth/bootstrap.json").read_text()
            )
            inventory_bootstrap = json.loads(
                (runtime / "inventory/bootstrap.json").read_text()
            )
            expected_auth_fields = {
                "dbUrl", "dbUser", "dbPassword", "dataKey", "biometricKey",
                "inbound", "outbound", "initialAccounts",
            }
            auth_correlation = str(uuid.uuid4())
            auth_probe = secret_manager_probe(
                runtime, secrets_port, "auth",
                auth_bootstrap["bootstrapToken"], auth_correlation,
            )
            auth_trace = wait_for_trace(
                logs_dir, auth_correlation, "secrets", 200
            )
            record["secret_manager_probes"] = [{
                "scope": "auth",
                **auth_probe,
                "trace": auth_trace,
            }]
            require_check(
                record,
                "Secrets Manager returns the authorized auth bundle",
                auth_probe["status"] == 200
                and expected_auth_fields.issubset(set(auth_probe["field_names"])),
                {
                    "http_status": auth_probe["status"],
                    "field_names": auth_probe["field_names"],
                    "correlation_id": auth_probe["correlation_id"],
                },
            )
            require_check(
                record,
                "Secrets Manager logs the authorized read without exporting values",
                any(
                    event.get("service") == "secrets"
                    and event.get("method") == "GET"
                    and event.get("status") == 200
                    for event in auth_trace["events"]
                ),
                {
                    "services": auth_trace["services"],
                    "event_count": len(auth_trace["events"]),
                    "correlation_id": auth_correlation,
                },
            )

            denied_correlation = str(uuid.uuid4())
            denied_probe = secret_manager_probe(
                runtime, secrets_port, "auth",
                inventory_bootstrap["bootstrapToken"], denied_correlation,
            )
            denied_trace = wait_for_trace(
                logs_dir, denied_correlation, "secrets", 403
            )
            record["secret_manager_probes"].append({
                "scope": "auth",
                **denied_probe,
                "trace": denied_trace,
            })
            require_check(
                record,
                "Secrets Manager rejects another service token",
                denied_probe["status"] == 403
                and denied_probe["error_code"] == "SECRET_SCOPE"
                and not denied_probe["field_names"],
                {
                    "http_status": denied_probe["status"],
                    "error_code": denied_probe["error_code"],
                    "field_names_returned": len(denied_probe["field_names"]),
                    "correlation_id": denied_probe["correlation_id"],
                },
            )
            require_check(
                record,
                "Secrets Manager logs the denied scope without returning a bundle",
                any(
                    event.get("service") == "secrets"
                    and event.get("method") == "GET"
                    and event.get("status") == 403
                    for event in denied_trace["events"]
                ),
                {
                    "services": denied_trace["services"],
                    "event_count": len(denied_trace["events"]),
                    "correlation_id": denied_correlation,
                },
            )
            stage = "seed_h2"
            subprocess.run(
                [
                    sys.executable, str(backend_source / "scripts/seed.py"),
                    "--runtime", str(runtime), "--titles", "12",
                ],
                cwd=backend_source,
                check=True,
            )
            stage = "load_synthetic_fixtures"
            backend = Api(runtime)
            seed_state = json.loads((runtime / "seed-state.json").read_text())
            reader_a, reader_b = seed_state["readers"]
            record["fixtures"] = {
                "reader_a_id": reader_a,
                "reader_b_id": reader_b,
            }
            catalog_status, catalog_payload, catalog_correlation = backend.call(
                "GET", "/catalog?size=20"
            )
            catalog_ready = (
                catalog_status == 200
                and catalog_payload.get("total") == 12
                and len(catalog_payload.get("items", [])) == 12
            )
            http_event(
                record,
                "Preflight H2 catalog API",
                "GET",
                "/api/catalog",
                catalog_status,
                catalog_payload,
                catalog_correlation,
                200,
            )
            check(
                record,
                "Preflight H2 has all 12 seeded catalog titles",
                catalog_ready,
                {
                    "http_status": catalog_status,
                    "total": catalog_payload.get("total"),
                    "returned": len(catalog_payload.get("items", [])),
                },
            )
            if not catalog_ready:
                raise RunBlocked("preflight_h2_catalog_not_seeded")
            stage = "build_react_frontend"
            frontend_port = free_port()
            frontend_url = f"https://localhost:{frontend_port}"
            env = os.environ.copy()
            env.update({
                "BEC_RUNTIME": str(runtime),
                "BEC_BACKEND_URL": f"https://localhost:{gateway_port}",
                "FIGMA_DEV_SERVER_HOST": "127.0.0.1",
                "npm_config_cache": str(temp / "npm-cache"),
            })
            frontend_dist = temp / "react-dist"
            frontend_build_log = temp / "frontend-build.log"
            with frontend_build_log.open("w", encoding="utf-8") as build_log:
                build_result = subprocess.run(
                    [
                        "corepack", "pnpm@10.34.3", "exec", "vite", "build",
                        "--outDir", str(frontend_dist),
                    ],
                    cwd=FRONTEND,
                    env=env,
                    stdout=build_log,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
            if build_result.returncode:
                record["frontend_build"] = {
                    "exit_code": build_result.returncode,
                    "log_bytes": frontend_build_log.stat().st_size,
                }
                raise RunAbort("react_production_build_failed")
            dist_hash, dist_files = tree_hash(frontend_dist)
            record["version"]["frontend_dist_sha256"] = dist_hash
            record["version"]["frontend_dist_file_count"] = dist_files
            record["frontend_build"] = {
                "exit_code": 0,
                "log_bytes": frontend_build_log.stat().st_size,
                "bundler": "Vite production build; no Vite server",
            }

            stage = "start_static_react_frontend"
            frontend_log_path = temp / "frontend-server.log"
            with frontend_log_path.open("w", encoding="utf-8") as frontend_log:
                frontend_server = subprocess.Popen(
                    [
                        sys.executable, "-B",
                        str(E3 / "scripts/serve_h2_frontend.py"),
                        "--dist", str(frontend_dist),
                        "--runtime", str(runtime),
                        "--port", str(frontend_port),
                    ],
                    cwd=FRONTEND,
                    env=env,
                    stdout=frontend_log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            wait_frontend(frontend_server, frontend_url, frontend_log_path)

            reader_token, _ = backend.login("lector")
            request_body = None
            request_key = None
            request_id = None
            stage = "preflight_react_catalog_and_P02_GUI_request"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                context = browser.new_context(
                    ignore_https_errors=True,
                    viewport={"width": 1440, "height": 900},
                )
                page = context.new_page()
                catalog_responses = []
                record["javascript_errors"] = []

                def on_catalog_response(response):
                    parsed = urllib.parse.urlsplit(response.url)
                    if parsed.path != "/api/catalog":
                        return
                    try:
                        body = response.json()
                    except Exception:
                        body = {}
                    if isinstance(body, dict):
                        catalog_responses.append({
                            "status": response.status,
                            "total": body.get("total"),
                            "titles": [
                                item.get("title")
                                for item in body.get("items", [])
                                if isinstance(item, dict)
                            ],
                            "items": [
                                item
                                for item in body.get("items", [])
                                if isinstance(item, dict)
                            ],
                            "error_code": error_code(body),
                            "correlation_id": response.headers.get(
                                "x-correlation-id", ""
                            ),
                        })

                page.on("response", on_catalog_response)
                page.on(
                    "pageerror",
                    lambda _error: record["javascript_errors"].append("page_error"),
                )
                page.goto(frontend_url, wait_until="networkidle")
                expect(page.get_by_role("status")).to_contain_text(
                    "12 documentos encontrados", timeout=15000
                )
                expect(page.locator("article.book-card").first).to_be_visible()
                visible_titles = [
                    title.strip()
                    for title in page.locator("article.book-card h2").all_text_contents()
                ]
                ui_catalog = catalog_responses[-1] if catalog_responses else {}
                react_catalog_ready = (
                    ui_catalog.get("status") == 200
                    and ui_catalog.get("total") == 12
                    and bool(ui_catalog.get("titles"))
                    and visible_titles == ui_catalog.get("titles")
                    and set(visible_titles).issubset(
                        {
                        item.get("title")
                        for item in catalog_payload.get("items", [])
                        }
                    )
                )
                check(
                    record,
                    "Preflight React displays the first catalog page from its API response",
                    react_catalog_ready,
                    {
                        "api_total": ui_catalog.get("total"),
                        "api_page_titles": len(ui_catalog.get("titles", [])),
                        "visible_titles": len(visible_titles),
                        "titles_match": visible_titles == ui_catalog.get("titles", []),
                        "correlation_id": ui_catalog.get("correlation_id"),
                    },
                )
                if not react_catalog_ready:
                    raise RunBlocked("preflight_react_catalog_mismatch")
                target_document = None
                available_copy_ids = []
                for title in visible_titles:
                    candidate = next(
                        (
                            item
                            for item in ui_catalog.get("items", [])
                            if item.get("title") == title
                        ),
                        None,
                    )
                    candidate_copy_ids = (
                        [
                            copy.get("id")
                            for copy in candidate.get("copies", [])
                            if copy.get("state") == "AVAILABLE" and copy.get("id")
                        ]
                        if candidate
                        else []
                    )
                    if candidate and len(candidate_copy_ids) >= 2:
                        target_document = candidate
                        available_copy_ids = candidate_copy_ids
                        break
                if not target_document:
                    check(
                        record,
                        "Preflight visible React title has two available synthetic copies",
                        False,
                        {"visible_title_count": len(visible_titles)},
                    )
                    raise RunBlocked("preflight_visible_document_copies_missing")
                record["fixtures"]["document_title"] = target_document["title"]
                record["fixtures"]["document_id"] = target_document.get("id")
                record["fixtures"]["available_copy_ids"] = available_copy_ids
                check(
                    record,
                    "Preflight selected a visible title with two available copies",
                    bool(record["fixtures"]["document_id"])
                    and len(available_copy_ids) >= 2,
                    {
                        "title_visible": True,
                        "available_copy_count": len(available_copy_ids),
                    },
                )
                catalog_screenshot = run_dir / f"{args.run_id}-catalog-1440x900.png"
                page.screenshot(
                    path=str(catalog_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(catalog_screenshot, run_dir)
                )

                stage = "P01_inventory_failure_and_recovery"
                inventory_index = SERVICES.index("inventory")
                stop_one(processes[inventory_index])
                page.reload(wait_until="networkidle")
                expect(page.locator(".service-state.service-error")).to_be_visible(
                    timeout=15000
                )
                failure_events = [
                    event for event in catalog_responses
                    if event.get("status", 0) >= 400
                ]
                inventory_failure = failure_events[-1] if failure_events else {}
                stale_catalog_visible = page.locator("article.book-card").count() > 0
                failure_ok = (
                    inventory_failure.get("status") == 502
                    and inventory_failure.get("error_code") == "DEPENDENCY_UNAVAILABLE"
                    and not stale_catalog_visible
                )
                require_check(
                    record,
                    "P01-R Inventory outage is surfaced without stale catalog",
                    failure_ok,
                    {
                        "http_status": inventory_failure.get("status"),
                        "error_code": inventory_failure.get("error_code"),
                        "stale_catalog_visible": stale_catalog_visible,
                        "correlation_id": inventory_failure.get("correlation_id"),
                    },
                )
                failure_correlation = inventory_failure.get("correlation_id", "")
                if failure_correlation:
                    record["traces"].append(trace_for(logs_dir, failure_correlation))
                outage_screenshot = run_dir / f"{args.run_id}-inventory-outage-1440x900.png"
                page.screenshot(
                    path=str(outage_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(outage_screenshot, run_dir)
                )
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.locator(".service-state.service-error")).to_be_visible()
                mobile_outage_safe = (
                    page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    and page.locator("article.book-card").count() == 0
                )
                check(
                    record,
                    "P01-R outage message remains usable on mobile without stale results",
                    mobile_outage_safe,
                    {"no_horizontal_overflow": page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )},
                )
                mobile_outage_screenshot = run_dir / f"{args.run_id}-inventory-outage-390x844.png"
                page.screenshot(
                    path=str(mobile_outage_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(mobile_outage_screenshot, run_dir)
                )

                processes[inventory_index] = start_one(
                    runtime, jar, backend_source, logs_dir, "inventory"
                )
                with page.expect_response(
                    lambda response: (
                        urllib.parse.urlsplit(response.url).path == "/api/catalog"
                        and response.request.method == "GET"
                        and response.status == 200
                    ),
                    timeout=20000,
                ) as recovered_catalog_info:
                    page.get_by_role("button", name="Reintentar", exact=True).click()
                recovered_catalog_response = recovered_catalog_info.value
                recovered_catalog_payload = recovered_catalog_response.json()
                expect(page.locator("article.book-card").first).to_be_visible(
                    timeout=15000
                )
                recovered_visible_titles = [
                    title.strip()
                    for title in page.locator("article.book-card h2").all_text_contents()
                ]
                recovered_api_titles = [
                    item.get("title")
                    for item in recovered_catalog_payload.get("items", [])
                    if isinstance(item, dict)
                ]
                recovered_correlation = recovered_catalog_response.headers.get(
                    "x-correlation-id", ""
                )
                if recovered_correlation:
                    record["traces"].append(trace_for(logs_dir, recovered_correlation))
                require_check(
                    record,
                    "P01-R Inventory recovery restores the current catalog after retry",
                    recovered_catalog_response.status == 200
                    and recovered_catalog_payload.get("total") == 12
                    and recovered_visible_titles == recovered_api_titles
                    and page.locator(".service-state.service-error").count() == 0,
                    {
                        "http_status": recovered_catalog_response.status,
                        "api_total": recovered_catalog_payload.get("total"),
                        "api_page_titles": len(recovered_api_titles),
                        "visible_titles": len(recovered_visible_titles),
                        "titles_match": recovered_visible_titles == recovered_api_titles,
                        "correlation_id": recovered_correlation,
                    },
                )
                require_check(
                    record,
                    "P01-R recovered mobile catalog has no horizontal overflow",
                    page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                )
                recovery_screenshot = run_dir / f"{args.run_id}-inventory-recovery-390x844.png"
                page.screenshot(
                    path=str(recovery_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(recovery_screenshot, run_dir)
                )
                page.set_viewport_size({"width": 1440, "height": 900})

                page.evaluate("window.location.hash = 'login'")
                page.get_by_label("Correo electrónico", exact=True).fill(
                    backend.credentials["lector"]["email"]
                )
                page.get_by_label("Contraseña", exact=True).fill(
                    backend.credentials["lector"]["password"]
                )
                page.locator("form.login-card").get_by_role(
                    "button", name="Ingresar", exact=True
                ).click()
                expect(
                    page.get_by_role("heading", name="Mi cuenta", exact=True)
                ).to_be_visible(timeout=15000)
                page.set_viewport_size({"width": 390, "height": 844})
                require_check(
                    record,
                    "P02-A mobile account navigation has no horizontal overflow",
                    page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                )
                page.get_by_role("button", name="Catálogo", exact=True).click()
                expect(page.locator("article.book-card").first).to_be_visible(
                    timeout=15000
                )
                require_check(
                    record,
                    "P02-A mobile catalog has no horizontal overflow before requesting",
                    page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                )
                target_card = page.locator("article.book-card").filter(
                    has=page.get_by_role(
                        "heading",
                        name=record["fixtures"]["document_title"],
                        exact=True,
                    )
                )
                expect(target_card).to_have_count(1)
                target_card.get_by_role(
                    "button", name="Solicitar", exact=True
                ).click()
                expect(
                    page.get_by_role(
                        "heading",
                        name=f"Solicitar {record['fixtures']['document_title']}",
                        exact=True,
                    )
                ).to_be_visible()
                modal_mobile_safe = page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                require_check(
                    record,
                    "P02-A HOME request dialog fits the mobile viewport",
                    modal_mobile_safe,
                    {"no_horizontal_overflow": modal_mobile_safe},
                )
                request_dialog_screenshot = (
                    run_dir / f"{args.run_id}-request-dialog-390x844.png"
                )
                page.screenshot(
                    path=str(request_dialog_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(request_dialog_screenshot, run_dir)
                )
                selected_copy = page.get_by_label("Ejemplar", exact=True).input_value()
                selected_mode = page.get_by_label("Modalidad", exact=True).input_value()
                record["fixtures"]["copy_id"] = selected_copy
                record["fixtures"]["negative_test_copy_id"] = next(
                    (
                        copy_id
                        for copy_id in available_copy_ids
                        if copy_id != selected_copy
                    ),
                    None,
                )
                with page.expect_response(
                    lambda response: (
                        urllib.parse.urlsplit(response.url).path == "/api/requests"
                        and response.request.method == "POST"
                    ),
                    timeout=15000,
                ) as request_response_info:
                    page.get_by_role(
                        "button", name="Confirmar solicitud", exact=True
                    ).click()
                request_response = request_response_info.value
                request_payload = request_response.json()
                request_headers = request_response.request.headers
                request_key = next(
                    (
                        value
                        for key, value in request_headers.items()
                        if key.lower() == "idempotency-key"
                    ),
                    None,
                )
                try:
                    request_body = request_response.request.post_data_json
                except Exception:
                    request_body = json.loads(
                        request_response.request.post_data or "{}"
                    )
                request_id = request_payload.get("id")
                check_http(
                    record,
                    "P02-A React HOME request accepted",
                    "POST",
                    "/api/requests",
                    request_response.status,
                    request_payload,
                    request_response.headers.get("x-correlation-id", ""),
                    201,
                    detail={
                        "mode": request_payload.get("mode"),
                        "state": request_payload.get("state"),
                        "correlation_id": request_response.headers.get(
                            "x-correlation-id", ""
                        ),
                    },
                )
                require_check(
                    record,
                    "P02-A React sent selected HOME copy and generated idempotency key",
                    bool(request_key)
                    and isinstance(request_body, dict)
                    and request_body.get("copyIds") == [selected_copy]
                    and request_body.get("mode") == "HOME"
                    and selected_mode == "HOME"
                    and selected_copy in available_copy_ids
                    and bool(record["fixtures"]["negative_test_copy_id"])
                    and bool(request_id),
                    {
                        "selected_copy": selected_copy,
                        "selected_mode": selected_mode,
                        "body_copy_matches": (
                            isinstance(request_body, dict)
                            and request_body.get("copyIds") == [selected_copy]
                        ),
                        "idempotency_key_present": bool(request_key),
                        "request_id_present": bool(request_id),
                    },
                )
                record["fixtures"]["request_id"] = request_id
                expect(
                    page.get_by_role("heading", name="Solicitud registrada", exact=True)
                ).to_be_visible(timeout=10000)
                page.get_by_role("button", name="Aceptar", exact=True).click()
                page.get_by_role("button", name="Mi cuenta", exact=True).click()
                request_row = page.locator("tr").filter(has_text=request_id)
                expect(request_row).to_be_visible(timeout=15000)
                require_check(
                    record,
                    "P02-A mobile Mi cuenta displays the GUI-created request",
                    request_row.count() == 1
                    and page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    ),
                    {
                        "matching_rows": request_row.count(),
                        "viewport": "390x844",
                        "no_horizontal_overflow": page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth"
                        ),
                    },
                )
                mobile_account_screenshot = (
                    run_dir / f"{args.run_id}-request-account-390x844.png"
                )
                page.screenshot(
                    path=str(mobile_account_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(mobile_account_screenshot, run_dir)
                )
                page.set_viewport_size({"width": 1440, "height": 900})
                desktop_account_screenshot = (
                    run_dir / f"{args.run_id}-request-account-1440x900.png"
                )
                page.screenshot(
                    path=str(desktop_account_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(desktop_account_screenshot, run_dir)
                )
                require_check(
                    record,
                    "Preflight React emitted no uncaught JavaScript errors",
                    not record["javascript_errors"],
                    {"count": len(record["javascript_errors"])},
                )
                browser.close()
                browser = None

            stage = "P02_idempotency_and_session"
            status, payload, correlation = backend.call(
                "POST", "/requests",
                {"copyIds": [record["fixtures"]["negative_test_copy_id"]], "mode": "HOME"},
                key="e3-no-session-" + uuid.uuid4().hex,
            )
            check_http(
                record, "P02-R missing session rejected", "POST",
                "/api/requests", status, payload, correlation, 401, "SESSION_REQUIRED",
            )

            require_check(
                record,
                "P02-A React request has owner and pending state",
                bool(request_id)
                and request_payload.get("ownerId") == reader_a
                and request_payload.get("state") == "PENDING",
                {
                    "state": request_payload.get("state"),
                    "owner_matches_session": request_payload.get("ownerId") == reader_a,
                },
            )

            replay_status, replay, replay_correlation = backend.call(
                "POST", "/requests", request_body, reader_token, request_key
            )
            check_http(
                record, "P02-L same-key replay accepted", "POST", "/api/requests",
                replay_status, replay, replay_correlation, 201,
            )
            require_check(
                record,
                "P02-L replay returns original request ID",
                replay.get("id") == request_id,
                {"same_id": replay.get("id") == request_id},
            )

            conflict_status, conflict, conflict_correlation = backend.call(
                "POST", "/requests",
                {
                    "copyIds": [record["fixtures"]["negative_test_copy_id"]],
                    "mode": "HOME",
                },
                reader_token, request_key,
            )
            check_http(
                record, "P02-L changed payload with same key conflicts", "POST",
                "/api/requests", conflict_status, conflict, conflict_correlation,
                409, "IDEMPOTENCY_CONFLICT",
            )

            status, requests, correlation = backend.call(
                "GET", "/requests?page=0&size=20", token=reader_token
            )
            check_http(
                record, "P02-A request persisted in owner query", "GET",
                "/api/requests", status, requests, correlation, 200,
            )
            rows = [
                row for row in requests.get("items", [])
                if row.get("id") == request_id
            ]
            require_check(
                record,
                "P02-A exactly one persisted request",
                len(rows) == 1 and rows[0].get("ownerId") == reader_a
                and rows[0].get("state") == "PENDING"
                and len(requests.get("items", [])) == 1,
                {"matching_rows": len(rows), "total_rows": len(requests.get("items", []))},
            )
            status, catalogue, correlation = backend.call(
                "GET", "/catalog?size=20"
            )
            check_http(
                record, "P02-A catalog state readable", "GET", "/api/catalog",
                status, catalogue, correlation, 200,
            )
            copy_state = next(
                (
                    copy.get("state")
                    for document in catalogue.get("items", [])
                    for copy in document.get("copies", [])
                    if copy.get("id") == record["fixtures"]["copy_id"]
                ),
                None,
            )
            require_check(
                record,
                "P02-A Inventory holds requested copy",
                copy_state == "HELD",
                {"copy_state": copy_state},
            )

            librarian_token, librarian_login_correlation = backend.login("bibliotecario")
            role_status, role_payload, role_correlation = backend.call(
                "POST",
                "/requests",
                {
                    "copyIds": [record["fixtures"]["negative_test_copy_id"]],
                    "mode": "HOME",
                },
                librarian_token,
                "e3-wrong-role-" + uuid.uuid4().hex,
            )
            check_http(
                record,
                "P02-R librarian cannot create a reader request",
                "POST",
                "/api/requests",
                role_status,
                role_payload,
                role_correlation,
                403,
                "FORBIDDEN",
            )
            record["http"][-1]["login_correlation_id"] = librarian_login_correlation
            status, after_wrong_role, correlation = backend.call(
                "GET", "/requests?page=0&size=20", token=reader_token
            )
            check_http(
                record,
                "P02-R owner request list remains readable after role rejection",
                "GET",
                "/api/requests",
                status,
                after_wrong_role,
                correlation,
                200,
            )
            after_wrong_role_rows = after_wrong_role.get("items", [])
            require_check(
                record,
                "P02-R wrong role caused no additional request",
                len(after_wrong_role_rows) == 1
                and after_wrong_role_rows[0].get("id") == request_id,
                {"request_count": len(after_wrong_role_rows)},
            )
            status, after_wrong_role_catalog, correlation = backend.call(
                "GET", "/catalog?size=20"
            )
            check_http(
                record,
                "P02-R catalog unchanged after wrong-role rejection",
                "GET",
                "/api/catalog",
                status,
                after_wrong_role_catalog,
                correlation,
                200,
            )
            negative_copy_state = next(
                (
                    copy.get("state")
                    for document in after_wrong_role_catalog.get("items", [])
                    for copy in document.get("copies", [])
                    if copy.get("id") == record["fixtures"]["negative_test_copy_id"]
                ),
                None,
            )
            require_check(
                record,
                "P02-R wrong role caused no Inventory mutation",
                negative_copy_state == "AVAILABLE",
                {"copy_state": negative_copy_state},
            )

            logout_status, logout, logout_correlation = backend.call(
                "POST", "/auth/logout", {"token": reader_token}, reader_token
            )
            check_http(
                record, "P02-R reader session revoked", "POST", "/api/auth/logout",
                logout_status, logout, logout_correlation, 200,
            )
            old_status, old_session, old_correlation = backend.call(
                "GET", "/requests?page=0&size=20", token=reader_token
            )
            check_http(
                record, "P02-R revoked session rejected", "GET", "/api/requests",
                old_status, old_session, old_correlation, 401, "SESSION_EXPIRED",
            )
            reader_token, _ = backend.login("lector")
            status, new_session_requests, correlation = backend.call(
                "GET", "/requests?page=0&size=20", token=reader_token
            )
            check_http(
                record, "P02-A new session can read request", "GET",
                "/api/requests", status, new_session_requests, correlation, 200,
            )
            new_rows = [
                row for row in new_session_requests.get("items", [])
                if row.get("id") == request_id
            ]
            require_check(
                record,
                "P02-A request survives a new authenticated session",
                len(new_rows) == 1 and new_rows[0].get("state") == "PENDING"
                and new_rows[0].get("ownerId") == reader_a,
                {"matching_rows": len(new_rows), "state": new_rows[0].get("state") if new_rows else None},
            )

            stage = "issue_synthetic_home_loan"
            librarian_token, _ = backend.login("bibliotecario")
            credentials = backend.credentials
            issue_status, loan, issue_correlation = backend.call(
                "POST", f"/requests/{request_id}/issue",
                {"rut": "12345678-5", "fingerprint": credentials["fingerprint"]},
                librarian_token,
            )
            check_http(
                record, "P03 fixture HOME loan issued", "POST",
                "/api/requests/{id}/issue", issue_status, loan, issue_correlation, 200,
            )
            loan_id = loan.get("id")
            require_check(
                record,
                "P03 fixture loan is active with a document",
                loan.get("state") == "ACTIVE"
                and bool(loan.get("items"))
                and loan.get("items", [{}])[0].get("documentId"),
                {"state": loan.get("state"), "has_items": bool(loan.get("items"))},
            )
            record["fixtures"]["loan_id"] = loan_id
            record["fixtures"]["document_id"] = loan["items"][0]["documentId"]

            stage = "P03_react_graphql_aggregation"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                context = browser.new_context(
                    ignore_https_errors=True,
                    viewport={"width": 1440, "height": 900},
                )
                page = context.new_page()

                def on_response(response):
                    parsed = urllib.parse.urlsplit(response.url)
                    if parsed.path == "/api/graphql":
                        try:
                            body = response.json()
                        except Exception:
                            body = {}
                        event = graphql_result(
                            response.status,
                            body if isinstance(body, dict) else {},
                            response.headers.get("x-correlation-id", ""),
                        )
                        graphql_events.append(event)
                        record["graphql"].append(
                            {"name": "P03-A React Mi cuenta GraphQL", **event}
                        )
                    elif parsed.path == "/api/payments/policy":
                        policy_events.append({
                            "status": response.status,
                            "correlation_id": response.headers.get("x-correlation-id", ""),
                        })

                page.on("response", on_response)
                page.on("pageerror", lambda _error: record.setdefault("javascript_errors", []).append("page_error"))
                page.goto(frontend_url, wait_until="networkidle")
                page.evaluate("window.location.hash = 'login'")
                page.get_by_label("Correo electrónico", exact=True).fill(
                    credentials["lector"]["email"]
                )
                page.get_by_label("Contraseña", exact=True).fill(
                    credentials["lector"]["password"]
                )
                page.locator("form.login-card").get_by_role(
                    "button", name="Ingresar", exact=True
                ).click()
                expect(page.get_by_role("heading", name="Mi cuenta", exact=True)).to_be_visible()
                expect(page.locator("article.account-loan")).to_have_count(1, timeout=15000)
                expect(page.locator("article.account-loan")).to_contain_text(loan_id)
                expect(page.locator("article.account-loan")).to_contain_text(
                    record["fixtures"]["document_title"]
                )
                request_row = page.locator("tr").filter(has_text=request_id)
                expect(request_row).to_be_visible()
                require_check(
                    record,
                    "P02-A React account shows the persisted request",
                    request_row.count() == 1,
                    {"request_visible": request_row.count() == 1},
                )

                matching_ui_graphql = [
                    event for event in graphql_events
                    if event["account"]
                    and event["account"]["reader_id"] == reader_a
                    and any(item["id"] == loan_id for item in event["account"]["loans"])
                ]
                require_check(
                    record,
                    "P03-A React received the active loan through GraphQL",
                    bool(matching_ui_graphql),
                    {"matching_graphql_responses": len(matching_ui_graphql)},
                )
                ui_graphql = matching_ui_graphql[-1]
                ui_loan = next(
                    item for item in ui_graphql["account"]["loans"]
                    if item["id"] == loan_id
                )
                require_check(
                    record,
                    "P03-A React GraphQL resolves Clients, Orders, Inventory and Payments fields",
                    ui_graphql["http_status"] == 200
                    and not ui_graphql["errors"]
                    and ui_graphql["account"]["reader_id"] == reader_a
                    and ui_loan["items"]
                    and ui_loan["items"][0]["document_id"] == record["fixtures"]["document_id"]
                    and isinstance(ui_loan["assessment"], dict)
                    and ui_loan["assessment"].get("amount") == 0
                    and ui_loan["assessment"].get("currency") == "CLP"
                    and ui_loan["assessment"].get("state") == "EXEMPT",
                    {
                        "reader_matches": ui_graphql["account"]["reader_id"] == reader_a,
                        "document_id_matches": bool(ui_loan["items"])
                        and ui_loan["items"][0]["document_id"] == record["fixtures"]["document_id"],
                        "assessment": ui_loan["assessment"],
                        "errors": ui_graphql["errors"],
                    },
                )
                correlation = ui_graphql["correlation_id"]
                require_check(
                    record,
                    "P03-A browser GraphQL response exposes a correlation ID",
                    bool(correlation),
                )
                trace = trace_for(logs_dir, correlation)
                record["traces"].append(trace)
                expected_services = {"gateway", "graphql", "clients", "orders", "inventory", "payments"}
                require_check(
                    record,
                    "P03-A correlation traverses Gateway and four internal subsystems",
                    expected_services.issubset(set(trace["services"])),
                    {"observed_services": trace["services"], "expected_services": sorted(expected_services)},
                )

                for width, height, label in [
                    (1440, 900, "1440x900"),
                    (390, 844, "390x844"),
                ]:
                    page.set_viewport_size({"width": width, "height": height})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    screenshot = run_dir / f"{args.run_id}-account-{label}.png"
                    page.screenshot(path=str(screenshot), full_page=True, animations="disabled")
                    record["screenshots"].append(
                        screenshot_reference(screenshot, run_dir)
                    )
                    check(
                        record,
                        f"P03-A React account viewport {label} has no horizontal overflow",
                        page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                    )

                stage = "P03_graphql_authz_and_limits"
                unauth_status, unauth_payload, unauth_correlation = backend.call(
                    "POST", "/graphql",
                    {"query": ACCOUNT_QUERY, "variables": {"first": 10, "page": 0}},
                )
                check_http(
                    record, "P03-R GraphQL rejects missing session", "POST",
                    "/api/graphql", unauth_status, unauth_payload, unauth_correlation,
                    401, "SESSION_REQUIRED",
                )

                status, own_page, correlation = backend.call(
                    "POST", "/graphql",
                    {"query": PAGE_LIMIT_QUERY, "variables": {"readerId": None, "first": 20, "page": 0}},
                    reader_token,
                )
                own_summary = graphql_result(status, own_page, correlation)
                record["graphql"].append({"name": "P03-L first=20", **own_summary})
                record["traces"].append(trace_for(logs_dir, correlation))
                require_check(
                    record,
                    "P03-L first=20 accepted",
                    status == 200 and not own_summary["errors"]
                    and own_summary["account"] is not None,
                    {
                        "http_status": status,
                        "errors": own_summary["errors"],
                        "problem": own_summary["problem"],
                    },
                )

                status, oversized, correlation = backend.call(
                    "POST", "/graphql",
                    {"query": PAGE_LIMIT_QUERY, "variables": {"readerId": None, "first": 21, "page": 0}},
                    reader_token,
                )
                oversized_summary = graphql_result(status, oversized, correlation)
                record["graphql"].append({"name": "P03-L first=21", **oversized_summary})
                record["traces"].append(trace_for(logs_dir, correlation))
                require_check(
                    record,
                    "P03-L first=21 rejected with PAGINATION",
                    status == 200
                    and any(error["code"] == "PAGINATION" for error in oversized_summary["errors"]),
                    {
                        "http_status": status,
                        "errors": oversized_summary["errors"],
                        "problem": oversized_summary["problem"],
                    },
                )

                status, costly, correlation = backend.call(
                    "POST", "/graphql", {"query": COST_QUERY}, reader_token
                )
                cost_errors = [
                    error for error in costly.get("errors", [])
                    if isinstance(error, dict)
                ]
                cost_data = costly.get("data")
                no_cost_data = cost_data is None or (
                    isinstance(cost_data, dict)
                    and not any(value is not None for value in cost_data.values())
                )
                record["graphql"].append({
                    "name": "P03-L complexity above 100",
                    "http_status": status,
                    "correlation_id": correlation,
                    "errors": [
                        {
                            "code": error.get("extensions", {}).get("code", ""),
                            "path": error.get("path", []),
                        }
                        for error in cost_errors
                    ],
                    "error_count": len(cost_errors),
                    "data_unavailable": no_cost_data,
                })
                require_check(
                    record,
                    "P03-L query complexity above 100 rejected before returning data",
                    status == 200 and bool(cost_errors) and no_cost_data,
                    {
                        "http_status": status,
                        "error_count": len(cost_errors),
                        "data_unavailable": no_cost_data,
                    },
                )

                status, cross_owner, correlation = backend.call(
                    "POST", "/graphql",
                    {"query": OWNER_QUERY, "variables": {"readerId": reader_b}},
                    reader_token,
                )
                cross_summary = graphql_result(status, cross_owner, correlation)
                serialized_cross = json.dumps(cross_owner, ensure_ascii=False)
                no_b_data = reader_b not in serialized_cross
                record["graphql"].append({
                    "name": "P03-R reader A queries reader B",
                    **cross_summary,
                    "reader_b_data_absent": no_b_data,
                })
                require_check(
                    record,
                    "P03-R cross-owner GraphQL denies without revealing reader B",
                    status == 200 and cross_summary["account"] is None
                    and any(error["code"] == "RESOURCE_FORBIDDEN" for error in cross_summary["errors"])
                    and no_b_data,
                    {"errors": cross_summary["errors"], "reader_b_data_absent": no_b_data},
                )

                stage = "P03_payments_failure_and_recovery"
                payments_index = SERVICES.index("payments")
                payments_process = processes[payments_index]
                stop_one(payments_process)
                down_status, down_payload, down_correlation = backend.call(
                    "POST", "/graphql",
                    {"query": ACCOUNT_QUERY, "variables": {"readerId": None, "first": 10, "page": 0}},
                    reader_token,
                )
                down_summary = graphql_result(down_status, down_payload, down_correlation)
                record["graphql"].append({
                    "name": "P03-L Payments unavailable",
                    **down_summary,
                })
                partial_codes = [error["code"] for error in down_summary["errors"]]
                partial_account = down_summary["account"]
                partial_available = bool(
                    partial_account
                    and partial_account["reader_id"] == reader_a
                    and any(loan_item["id"] == loan_id for loan_item in partial_account["loans"])
                )
                require_check(
                    record,
                    "P03-L GraphQL returns other account fields with a Payments partial error",
                    down_status == 200
                    and "DEPENDENCY_UNAVAILABLE" in partial_codes
                    and partial_available,
                    {
                        "http_status": down_status,
                        "error_codes": partial_codes,
                        "other_fields_available": partial_available,
                    },
                )
                partial_trace = trace_for(logs_dir, down_correlation)
                record["traces"].append(partial_trace)

                page.get_by_role("button", name="Catálogo", exact=True).click()
                page.get_by_role("button", name="Mi cuenta", exact=True).click()
                expect(
                    page.get_by_role("status").filter(has_text="Resumen parcial")
                ).to_be_visible(timeout=5000)
                expect(
                    page.get_by_text("Política de cobro", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_role("button", name="Reintentar política", exact=True)
                ).to_be_visible()
                expect(page.locator("article.account-loan")).to_have_count(1)
                expect(page.locator("article.account-loan")).to_contain_text(loan_id)
                page.screenshot(
                    path=str(run_dir / f"{args.run_id}-payments-outage.png"),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(
                        run_dir / f"{args.run_id}-payments-outage.png", run_dir
                    )
                )
                partial_warning_visible = page.get_by_role("status").filter(
                    has_text="Resumen parcial"
                ).count() > 0
                check(
                    record,
                    "P03-L React presents partial account data when Payments batch fails",
                    partial_warning_visible
                    and page.locator("article.account-loan").count() > 0,
                    {
                        "partial_warning_visible": partial_warning_visible,
                        "account_loan_visible": page.locator("article.account-loan").count() > 0,
                        "payment_policy_failed": any(item["status"] >= 400 for item in policy_events),
                    },
                )
                check(
                    record,
                    "P03-L React marks only the failed policy as unavailable and offers retry",
                    page.get_by_text("No disponible", exact=True).count() == 1
                    and page.get_by_role("button", name="Reintentar política", exact=True).count() == 1,
                )

                with (logs_dir / "payments.log").open("a", encoding="utf-8") as log:
                    processes[payments_index] = subprocess.Popen(
                        [
                            "java", "-Xms24m", "-Xmx160m", "-XX:ActiveProcessorCount=2",
                            "-jar", str(jar), "payments", str(runtime),
                        ],
                        cwd=backend_source,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
                wait_health(runtime, "payments")
                recovered_status, recovered_payload, recovered_correlation = backend.call(
                    "POST", "/graphql",
                    {"query": ACCOUNT_QUERY, "variables": {"readerId": None, "first": 10, "page": 0}},
                    reader_token,
                )
                recovered_summary = graphql_result(
                    recovered_status, recovered_payload, recovered_correlation
                )
                record["graphql"].append({
                    "name": "P03-L Payments restored",
                    **recovered_summary,
                })
                recovery_trace = trace_for(logs_dir, recovered_correlation)
                record["traces"].append(recovery_trace)
                recovered_assessment = None
                if recovered_summary["account"]:
                    recovered_loan = next(
                        (
                            item for item in recovered_summary["account"]["loans"]
                            if item["id"] == loan_id
                        ),
                        None,
                    )
                    recovered_assessment = recovered_loan.get("assessment") if recovered_loan else None
                require_check(
                    record,
                    "P03-L GraphQL recovers after Payments is restored",
                    recovered_status == 200
                    and not recovered_summary["errors"]
                    and recovered_assessment is not None
                    and "payments" in recovery_trace["services"],
                    {
                        "http_status": recovered_status,
                        "errors": recovered_summary["errors"],
                        "payments_in_trace": "payments" in recovery_trace["services"],
                    },
                )

                with page.expect_response(
                    lambda response: (
                        urllib.parse.urlsplit(response.url).path == "/api/payments/policy"
                        and response.status == 200
                    ),
                    timeout=20000,
                ):
                    page.get_by_role(
                        "button", name="Reintentar política", exact=True
                    ).click()
                expect(page.locator("article.account-loan")).to_contain_text(loan_id)
                expect(page.locator("article.account-loan")).to_contain_text("Sin cobro")
                recovered_ui_screenshot = run_dir / f"{args.run_id}-payments-recovery.png"
                page.screenshot(
                    path=str(recovered_ui_screenshot),
                    full_page=True,
                    animations="disabled",
                )
                record["screenshots"].append(
                    screenshot_reference(recovered_ui_screenshot, run_dir)
                )
                require_check(
                    record,
                    "P03-L React retries and restores the policy while retaining account data",
                    page.locator(".service-state.service-error").count() == 0
                    and page.locator("article.account-loan").count() == 1
                    and page.get_by_role("status").filter(
                        has_text="Resumen parcial"
                    ).count() == 0
                    and page.get_by_role(
                        "button", name="Reintentar política", exact=True
                    ).count() == 0,
                )
                stage = "P05_ROOM_end_to_end"
                room_cycle.run(
                    sys.modules[__name__],
                    record=record,
                    runtime=runtime,
                    backend=backend,
                    browser=browser,
                    frontend_url=frontend_url,
                    processes=processes,
                    jar=jar,
                    backend_source=backend_source,
                    logs_dir=logs_dir,
                    run_dir=run_dir,
                    run_id=args.run_id,
                    maven_repo=maven_repo,
                )
                record["javascript_errors"] = record.get("javascript_errors", [])
                require_check(
                    record,
                    "React emitted no uncaught JavaScript errors",
                    not record["javascript_errors"],
                    {"count": len(record["javascript_errors"])},
                )
                browser.close()
                browser = None

            record["result"] = (
                "PASSED" if all(item["passed"] for item in record["checks"]) else "FAILED"
            )
    except KeyboardInterrupt as error:
        record["result"] = "INTERRUPTED"
        record["failure"] = {
            "stage": stage,
            "type": "KeyboardInterrupt",
            "signal": str(error) if str(error).startswith("signal ") else None,
        }
    except RunBlocked as error:
        record["result"] = "BLOCKED"
        record["failure"] = {"stage": stage, "precondition": str(error)}
    except RunAbort as error:
        record["result"] = "INCOMPLETE"
        record["failure"] = {"stage": stage, "check": str(error)}
    except Exception as error:
        record["result"] = "HARNESS_ERROR"
        record["failure"] = {"stage": stage, "type": type(error).__name__}
        if isinstance(error, OSError):
            record["failure"]["errno"] = error.errno
            if error.filename:
                record["failure"]["resource"] = Path(error.filename).name
        record["failure"]["frames"] = [
            {
                "file": Path(frame.filename).name,
                "line": frame.lineno,
                "function": frame.name,
            }
            for frame in traceback.extract_tb(error.__traceback__)
        ]
    finally:
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        if frontend_server and frontend_server.poll() is None:
            frontend_server.terminate()
            try:
                frontend_server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                frontend_server.kill()
                frontend_server.wait(timeout=5)
        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, signal.SIG_IGN)
        try:
            stop_services(processes)
        except Exception as error:
            record["process_cleanup_error"] = type(error).__name__
        if logs_dir and logs_dir.exists():
            record["service_log_summary"] = service_log_summary(logs_dir)
        try:
            record["docker_cleanup"] = cleanup_docker_network(
                docker_network, args.run_id
            )
        except Exception as error:
            record["docker_cleanup"] = {"error_type": type(error).__name__}
        if temp_context:
            temp_context.cleanup()
        record["cleanup"] = (
            "Static HTTPS test server and temporary services stopped; labeled containers and the private "
            "H2 bridge network removed; synthetic H2 runtime, data and credentials "
            "removed; Oracle not used."
        )
        record["result"] = record.get("result", "HARNESS_ERROR")
        report_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")

    print(f"{record['result']}: sanitized evidence at {report_path}", flush=True)
    if record["result"] != "PASSED":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
