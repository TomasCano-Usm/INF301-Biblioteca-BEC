#!/usr/bin/env python3
"""Diagnose activation-mail timing on a disposable H2 stack; never uses Oracle."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

from playwright.sync_api import expect, sync_playwright

FRONTEND = Path(__file__).resolve().parents[2]
WORKSPACE = FRONTEND.parent
E3 = FRONTEND / "evaluacion-3"
PHOTO = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aB1kAAAAASUVORK5CYII="

sys.path.insert(0, str(FRONTEND / "scripts"))
from test_frontend_local import (  # noqa: E402
    BACKEND_PATHS,
    free_port,
    free_port_block,
    start_services,
    stop_services,
    wait_frontend,
)


def source_hash() -> str:
    paths = sorted((FRONTEND / "src").rglob("*"))
    paths += sorted((FRONTEND / "config").rglob("*"))
    paths += [FRONTEND / name for name in ("vite.config.ts", "package.json", "pnpm-lock.yaml")]
    digest = hashlib.sha256()
    for path in paths:
        if path.is_file():
            digest.update(path.relative_to(FRONTEND).as_posix().encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def rut_for(number: int) -> str:
    digits = str(number)
    total = sum(
        int(digit) * multiplier
        for digit, multiplier in zip(reversed(digits), [2, 3, 4, 5, 6, 7] * 10)
    )
    remainder = 11 - total % 11
    verifier = "0" if remainder == 11 else "K" if remainder == 10 else str(remainder)
    return f"{digits}-{verifier}"


def mailbox_call(base: str, context: ssl.SSLContext, token: str, path: str, body=None):
    correlation = str(uuid.uuid4())
    headers = {"Accept": "application/json", "X-Correlation-ID": correlation}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    method = "POST" if body is not None else "GET"
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        response = urllib.request.urlopen(request, context=context, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    result = json.loads(response.read())
    return response.status, result, response.headers.get("X-Correlation-ID", correlation)


def related_messages(base, context, admin_token, email, deadline, minimum=1):
    last = []
    while time.monotonic() < deadline:
        status, result, correlation = mailbox_call(
            base, context, admin_token, "/api/lab/mailbox?page=0&size=20"
        )
        if status != 200:
            raise AssertionError(f"Buzón devolvió HTTP {status}.")
        last = [
            item for item in result.get("items", [])
            if item.get("to") == email and "?activation=" in item.get("text", "")
        ]
        if len(last) >= minimum:
            return last, correlation
        time.sleep(0.4)
    return last, correlation


def service_log_summary(log_dir: Path) -> dict[str, object]:
    result: dict[str, object] = {}
    for log in sorted(log_dir.glob("*.log")):
        counts = {"job_retry": 0, "internal_error": 0}
        error_types: set[str] = set()
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            event = record.get("event")
            if event in counts:
                counts[event] += 1
                if record.get("type"):
                    error_types.add(str(record["type"]))
        if any(counts.values()):
            result[log.stem] = {**counts, "error_types": sorted(error_types)}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=E3 / "evidencias/h2/RUN-E3-H2-04.json",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, object] = {
        "run_id": "RUN-E3-H2-04",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": {
            "repository_head": subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], cwd=WORKSPACE.parent, text=True
            ).strip(),
            "frontend_source_sha256": source_hash(),
            "backend_source": "git archive HEAD",
            "working_tree": "dirty and not frozen",
        },
        "environment": {
            "profile": "temporary H2",
            "browser": "Chromium headless / Playwright Python 1.55.0",
            "viewport": "1440x900",
            "seed": "synthetic only",
            "oracle": "not used",
        },
        "checks": [],
        "http": [],
    }

    with tempfile.TemporaryDirectory(prefix="bec-e3-p05-") as temp_name:
        temp = Path(temp_name)
        runtime = temp / "runtime"
        backend_source = temp / "backend-source"
        backend_source.mkdir()
        archive = subprocess.check_output(
            ["git", "archive", "--format=tar", "HEAD", *BACKEND_PATHS],
            cwd=WORKSPACE.parent,
        )
        subprocess.run(
            ["tar", "-xf", "-", "--strip-components=2", "-C", str(backend_source)],
            input=archive,
            check=True,
        )
        maven_repo = Path(
            os.environ.get("BEC_TEST_MAVEN_REPO", "/tmp/opencode/bec-e3-m2")
        ).resolve()
        subprocess.run(
            [
                "mvn", "-B", "-ntp", "-f", str(backend_source / "pom.xml"),
                f"-Dmaven.repo.local={maven_repo}", "-Dmaven.test.skip=true", "package",
            ],
            cwd=backend_source,
            check=True,
        )
        jar = backend_source / "target/bec.jar"
        record["version"]["backend_jar_sha256"] = hashlib.sha256(jar.read_bytes()).hexdigest()

        base_port = free_port_block(10)
        gateway_port = base_port + 9
        subprocess.run(
            [
                sys.executable, str(backend_source / "scripts/setup.py"),
                "--profile", "h2", "--runtime", str(runtime),
                "--base-port", str(base_port), "--gateway-port", str(gateway_port),
            ],
            cwd=backend_source,
            check=True,
        )
        bootstrap_path = runtime / "gateway/bootstrap.json"
        bootstrap = json.loads(bootstrap_path.read_text())
        bootstrap["loginRate"] = 10000
        bootstrap_path.write_text(json.dumps(bootstrap, indent=2) + "\n")
        bootstrap_path.chmod(0o600)

        processes = []
        vite = None
        browser = None
        logs_dir = temp / "service-logs"
        base = f"https://localhost:{gateway_port}"
        tls = ssl.create_default_context(cafile=str(runtime / "setup/ca.crt"))
        try:
            processes = start_services(runtime, jar, backend_source, temp)
            subprocess.run(
                [
                    sys.executable, str(backend_source / "scripts/seed.py"),
                    "--runtime", str(runtime), "--titles", "12",
                ],
                cwd=backend_source,
                check=True,
            )

            frontend_port = free_port()
            url = f"https://localhost:{frontend_port}"
            env = os.environ.copy()
            env.update({
                "BEC_RUNTIME": str(runtime),
                "BEC_BACKEND_URL": f"https://localhost:{gateway_port}",
                "PORT": str(frontend_port),
                "FIGMA_DEV_SERVER_HOST": "127.0.0.1",
                "npm_config_cache": str(temp / "npm-cache"),
            })
            vite_log_path = temp / "vite.log"
            vite_log = vite_log_path.open("w", encoding="utf-8")
            vite = subprocess.Popen(
                [
                    "node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1",
                    "--port", str(frontend_port), "--strictPort",
                ],
                cwd=FRONTEND,
                env=env,
                stdout=vite_log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            vite_log.close()
            wait_frontend(vite, url, vite_log_path)

            credentials = json.loads((runtime / "demo-credentials.json").read_text())
            admin_login_status, admin_login, login_correlation = mailbox_call(
                base, tls, "", "/api/auth/login", credentials["admin"]
            )
            # Login is public; call helper above also supports the JSON request.
            if admin_login_status != 200:
                raise AssertionError(f"Login administrativo devolvió HTTP {admin_login_status}.")
            admin_token = admin_login["token"]
            record["http"].append({
                "method": "POST", "path": "/api/auth/login", "status": admin_login_status,
                "correlation_id": login_correlation,
            })

            email = f"e3-diagnostico-{uuid.uuid4().hex[:10]}@bec.example.invalid"
            name = "Diagnóstico E3"
            password = "PruebaE3Temporal2026!"
            suffix = int(uuid.uuid4().hex[:6], 16) % 20_000_000 + 70_000_000
            reader_payload = {
                "rut": rut_for(suffix),
                "names": name,
                "surnames": "Cuenta Sintética",
                "address": "Dirección ficticia de laboratorio",
                "email": email,
                "telephone": "+56900000001",
                "photo": PHOTO,
                "fingerprint": credentials["fingerprint"],
                "password": password,
                "documentsChecked": True,
            }
            http_events: list[dict[str, object]] = []
            old_tokens: list[str] = []
            new_tokens: list[str] = []

            def record_response(response):
                if "/api/" not in response.url:
                    return
                path = "/api/" + response.url.split("/api/", 1)[1].split("?", 1)[0]
                http_events.append({
                    "method": response.request.method,
                    "path": path,
                    "status": response.status,
                    "correlation_id": response.headers.get("x-correlation-id", ""),
                })

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                context = browser.new_context(
                    ignore_https_errors=True, viewport={"width": 1440, "height": 900}
                )
                page = context.new_page()
                page.on("response", record_response)
                page.on("pageerror", lambda error: record["checks"].append({
                    "name": "javascript_error", "passed": False, "detail": str(error)[:160]
                }))
                page.goto(url, wait_until="networkidle")
                page.evaluate("window.location.hash = 'login'")
                page.get_by_label("Correo electrónico", exact=True).fill(credentials["admin"]["email"])
                page.get_by_label("Contraseña", exact=True).fill(credentials["admin"]["password"])
                page.locator("form.login-card").get_by_role(
                    "button", name="Ingresar", exact=True
                ).click()
                expect(page.get_by_role("heading", name="Menú principal", exact=True)).to_be_visible()
                page.get_by_role("button", name="Lectores", exact=True).click()
                expect(page.get_by_role("heading", name="Inscribir lector", exact=True)).to_be_visible()

                form = page.locator("form.screen-form").first
                for label, value in [
                    ("RUN", reader_payload["rut"]),
                    ("Nombres", reader_payload["names"]),
                    ("Apellidos", reader_payload["surnames"]),
                    ("Correo", email),
                    ("Dirección", reader_payload["address"]),
                    ("Teléfono", reader_payload["telephone"]),
                    ("Contraseña inicial", password),
                    ("Muestra del adaptador (base64)", reader_payload["fingerprint"]),
                ]:
                    form.get_by_label(label, exact=True).fill(value)
                form.locator('input[name="photo"]').set_input_files({
                    "name": "fixture.png", "mimeType": "image/png",
                    "buffer": __import__("base64").b64decode(PHOTO),
                })
                form.get_by_label("Confirmo que revisé los documentos de inscripción.", exact=True).check()
                with page.expect_response(
                    lambda response: response.url.endswith("/api/readers")
                    and response.request.method == "POST"
                ) as create_response:
                    form.get_by_role("button", name="Inscribir y solicitar activación", exact=True).click()
                if create_response.value.status != 201:
                    raise AssertionError("La inscripción sintética no devolvió HTTP 201.")
                reader_id = create_response.value.json()["id"]
                record["checks"].append({"name": "reader_created_http_201", "passed": True})
                notice = page.get_by_role("dialog", name="Ficha registrada", exact=True)
                expect(notice).to_be_visible()
                notice.get_by_role("button", name="Aceptar", exact=True).click()

                first_messages, correlation = related_messages(
                    base, tls, admin_token, email, time.monotonic() + 30
                )
                record["http"].append({
                    "method": "GET", "path": "/api/lab/mailbox", "status": 200,
                    "correlation_id": correlation,
                })
                if len(first_messages) < 1:
                    raise AssertionError("El mensaje de activación inicial no llegó al buzón en 30 s.")
                for message in first_messages:
                    match = re.search(r"[?&]activation=([A-Za-z0-9_-]{43})", message["text"])
                    if match:
                        old_tokens.append(match.group(1))
                if not old_tokens:
                    raise AssertionError("El mensaje inicial no contiene un token de activación.")
                record["checks"].append({
                    "name": "initial_activation_mail_arrived_before_resend",
                    "passed": True,
                    "matching_messages": len(first_messages),
                })

                search = page.locator(".table-tools input[type=search]")
                search.fill(name)
                page.locator(".table-tools").get_by_role("button", name="Buscar", exact=True).click()
                row = page.locator("tr").filter(has_text=name)
                expect(row).to_be_visible()
                row.get_by_role("button", name="Ver ficha", exact=True).click()
                expect(page.get_by_role("dialog", name="Ficha de Diagnóstico E3 Cuenta Sintética", exact=True)).to_be_visible()
                profile_dialog = page.get_by_role(
                    "dialog", name="Ficha de Diagnóstico E3 Cuenta Sintética", exact=True
                )
                with page.expect_response(
                    lambda response: response.url.endswith(f"/api/readers/{reader_id}/activation")
                    and response.request.method == "POST"
                ) as resend_response:
                    profile_dialog.get_by_role("button", name="Reenviar activación", exact=True).click()
                if resend_response.value.status != 200:
                    raise AssertionError("El reenvío no devolvió HTTP 200.")
                record["checks"].append({"name": "resend_activation_http_200", "passed": True})
                notice = page.get_by_role("dialog", name="Activación reenviada", exact=True)
                expect(notice).to_be_visible()
                notice.get_by_role("button", name="Aceptar", exact=True).click()

                final_messages, correlation = related_messages(
                    base, tls, admin_token, email, time.monotonic() + 30, minimum=2
                )
                record["checks"].append({
                    "name": "mailbox_waited_for_initial_and_renewed_delivery",
                    "passed": len(final_messages) >= 2,
                    "matching_messages": len(final_messages),
                })
                record["http"].append({
                    "method": "GET", "path": "/api/lab/mailbox", "status": 200,
                    "correlation_id": correlation,
                })
                for message in final_messages:
                    match = re.search(r"[?&]activation=([A-Za-z0-9_-]{43})", message["text"])
                    if match and match.group(1) not in old_tokens:
                        new_tokens.append(match.group(1))
                page.evaluate("window.location.hash = 'mailbox'")
                expect(page.get_by_role("heading", name="Bandeja de mensajes", exact=True)).to_be_visible()
                visible = page.locator("article.mail-card").filter(has_text=email)
                expect(visible).to_have_count(len(final_messages), timeout=10000)
                if len(final_messages) < 2 or not new_tokens:
                    raise AssertionError("No se observó el mensaje nuevo y distinto tras el reenvío.")
                page.locator("pre.mail-content").evaluate_all(
                    """nodes => nodes.forEach(node => {
                      node.textContent = node.textContent.replace(
                        /([?&]activation=)[A-Za-z0-9_-]{43}/g, "$1[REDACTADO]"
                      );
                    })"""
                )
                page.screenshot(
                    path=str(E3 / "evidencias/h2/RUN-E3-H2-04-mailbox-1440x900.png"),
                    full_page=True,
                    animations="disabled",
                )
                record["checks"].append({
                    "name": "initial_and_renewed_messages_rendered",
                    "passed": True,
                    "matching_messages": len(final_messages),
                })

                old_status, old_result, old_correlation = mailbox_call(
                    base, tls, admin_token, "/api/auth/activate", {"token": old_tokens[0]}
                )
                new_status, new_result, new_correlation = mailbox_call(
                    base, tls, admin_token, "/api/auth/activate", {"token": new_tokens[-1]}
                )
                old_code = old_result.get("error", {}).get("code")
                if old_status != 400 or old_code != "INVALID_ACTIVATION":
                    raise AssertionError("El enlace anterior no fue rechazado como inválido.")
                if new_status != 200 or new_result.get("activated") is not True:
                    raise AssertionError("El nuevo enlace no activó la cuenta.")
                record["http"].extend([
                    {
                        "method": "POST", "path": "/api/auth/activate",
                        "status": old_status, "error_code": old_code,
                        "correlation_id": old_correlation,
                    },
                    {
                        "method": "POST", "path": "/api/auth/activate",
                        "status": new_status, "correlation_id": new_correlation,
                    },
                ])
                record["checks"].append({
                    "name": "previous_activation_revoked",
                    "passed": True,
                    "http_status": old_status,
                    "error_code": old_code,
                })
                record["checks"].append({
                    "name": "renewed_activation_accepted",
                    "passed": True,
                    "http_status": new_status,
                })
                record["checks"] = [
                    {
                        "name": item["name"],
                        "passed": item["passed"],
                        **({"matching_messages": item["matching_messages"]} if "matching_messages" in item else {}),
                        **({"http_status": item["http_status"]} if "http_status" in item else {}),
                        **({"error_code": item["error_code"]} if "error_code" in item else {}),
                    }
                    for item in record["checks"]
                ]
                record["http"].extend(http_events)
                record["result"] = "PASSED"
        except Exception as error:
            record["result"] = "FAILED"
            message = str(error)
            for secret in [value for value in [locals().get("email")] + locals().get("old_tokens", []) + locals().get("new_tokens", []) if value]:
                message = message.replace(secret, "[REDACTADO]")
            record["failure"] = {"type": type(error).__name__, "message": message[:240]}
            raise
        finally:
            if vite and vite.poll() is None:
                vite.terminate()
                try:
                    vite.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    vite.kill()
                    vite.wait(timeout=5)
            stop_services(processes)
            record["service_log_summary"] = service_log_summary(logs_dir)
            record["cleanup"] = (
                "Vite y servicios detenidos; runtime y H2 sintéticos eliminados; Oracle no utilizado."
            )
            output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(f"{record.get('result', 'UNKNOWN')}: evidencia en {output}")


if __name__ == "__main__":
    main()
