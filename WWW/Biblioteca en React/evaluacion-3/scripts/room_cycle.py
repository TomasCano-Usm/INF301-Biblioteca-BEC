"""End-to-end ROOM loan, overdue, return, and sanction checks on disposable H2."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import ssl
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid
from zoneinfo import ZoneInfo

from playwright.sync_api import expect


IMAGE = (
    "maven@sha256:"
    "3a4ab3276a087bf276f79cae96b1af04f53731bec53fb2e651aca79e4b10211e"
)
ZONE = ZoneInfo("America/Santiago")


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _trace(protocol, record: dict, logs_dir: Path, correlation: str, service: str, status: int):
    if not correlation:
        return
    protocol.wait_for_trace(logs_dir, correlation, service, status, timeout=4)
    record["traces"].append(protocol.trace_for(logs_dir, correlation))


def _http_event(protocol, record, name, method, path, response, payload, expected_status):
    correlation = response.headers.get("x-correlation-id", "")
    protocol.http_event(
        record, name, method, path, response.status, payload,
        correlation, expected_status,
    )
    return correlation


def _api_check(protocol, record, logs_dir, backend, name, method, path, *,
               token=None, body=None, key=None, status=200, code=None):
    actual_status, payload, correlation = backend.call(
        method, path, body=body, token=token, key=key
    )
    protocol.check_http(
        record, name, method, "/api" + path.split("?", 1)[0],
        actual_status, payload, correlation, status, code,
    )
    _trace(protocol, record, logs_dir, correlation, "gateway", actual_status)
    return payload, correlation


def _login(page, frontend_url: str, credentials: dict, role: str):
    page.goto(frontend_url, wait_until="networkidle")
    page.evaluate("window.location.hash = 'login'")
    page.get_by_label("Correo electrónico", exact=True).fill(credentials[role]["email"])
    page.get_by_label("Contraseña", exact=True).fill(credentials[role]["password"])
    page.locator("form.login-card").get_by_role(
        "button", name="Ingresar", exact=True
    ).click()
    if role in ("lector", "lector2"):
        expect(page.get_by_role("heading", name="Mi cuenta", exact=True)).to_be_visible(
            timeout=15000
        )
    else:
        expect(page.get_by_role("heading", name="Menú principal", exact=True)).to_be_visible(
            timeout=15000
        )


def _capture(protocol, record, run_dir: Path, page, name: str):
    target = run_dir / name
    page.screenshot(path=str(target), full_page=True, animations="disabled")
    record["screenshots"].append(protocol.screenshot_reference(target, run_dir))


def _secret_bundle(runtime: Path, scope: str) -> dict:
    """Fetch a disposable H2 service bundle and keep its values in memory only."""
    profile = json.loads((runtime / "profile.json").read_text(encoding="utf-8"))
    bootstrap = json.loads(
        (runtime / scope / "bootstrap.json").read_text(encoding="utf-8")
    )
    request = urllib.request.Request(
        f"https://localhost:{profile['ports']['secrets']}/v1/secrets/{scope}",
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + bootstrap["bootstrapToken"],
            "X-Correlation-ID": str(uuid.uuid4()),
        },
        method="GET",
    )
    tls = ssl.create_default_context(cafile=str(runtime / "setup/ca.crt"))
    response = None
    try:
        response = urllib.request.urlopen(request, context=tls, timeout=10)
        bundle = json.loads(response.read())
        if not all(bundle.get(key) for key in ("dbUrl", "dbUser", "dbPassword")):
            raise RuntimeError("H2 service bundle is incomplete")
        return bundle
    except urllib.error.HTTPError as error:
        error.close()
        raise RuntimeError("H2 service bundle request failed") from None
    finally:
        if response is not None:
            response.close()


def _write_db_properties(path: Path, bundles: dict[str, dict]):
    values = {}
    for service, bundle in bundles.items():
        for key, field in (("url", "dbUrl"), ("user", "dbUser"), ("password", "dbPassword")):
            encoded = base64.b64encode(bundle[field].encode("utf-8")).decode("ascii")
            values[f"{service}.{key}"] = encoded
    path.write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()),
        encoding="ascii",
    )
    path.chmod(0o600)


def _shift_due(
    runtime: Path,
    run_id: str,
    loan_id: str,
    copy_id: str,
    due_at: datetime,
    maven_repo: Path,
    helper_source: Path,
):
    properties = runtime / "room-db.properties"
    _write_db_properties(
        properties,
        {
            "orders": _secret_bundle(runtime, "orders"),
            "inventory": _secret_bundle(runtime, "inventory"),
        },
    )
    h2_jar = maven_repo / "com/h2database/h2/2.3.232/h2-2.3.232.jar"
    if not h2_jar.is_file():
        properties.unlink(missing_ok=True)
        raise RuntimeError("H2 JDBC driver is unavailable")
    command = [
        "docker", "run", "--rm", "--network", "none",
        "--user", f"{os.getuid()}:{os.getgid()}",
        "--label", f"com.bec.e3.run={run_id}",
        "--env", "HOME=/tmp",
        "--mount", f"type=bind,src={runtime / 'orders/data'},dst=/runtime/orders/data",
        "--mount", f"type=bind,src={runtime / 'inventory/data'},dst=/runtime/inventory/data",
        "--mount", f"type=bind,src={h2_jar},dst=/tmp/h2.jar,readonly",
        "--mount", f"type=bind,src={helper_source},dst=/opt/ShiftRoomDue.java,readonly",
        "--mount", f"type=bind,src={properties},dst=/tmp/room-db.properties,readonly",
        "--entrypoint", "java",
        os.environ.get("BEC_E3_JAVA_IMAGE", IMAGE),
        "--class-path", "/tmp/h2.jar", "/opt/ShiftRoomDue.java",
        "/tmp/room-db.properties", loan_id, copy_id, due_at.isoformat(),
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=90, check=False
        )
        if completed.returncode != 0:
            # Do not place Docker/JDBC diagnostics in evidence; they can contain paths.
            raise RuntimeError(f"isolated H2 fixture failed (exit {completed.returncode})")
        result = json.loads(completed.stdout.strip().splitlines()[-1])
        if result.get("result") != "UPDATED" or result.get("loan_rows") != 1 \
                or result.get("copy_rows") != 1:
            raise RuntimeError("isolated H2 fixture did not update the expected rows")
        return result
    finally:
        properties.unlink(missing_ok=True)


def _run_fixture(
    protocol, record, runtime, run_id, loan_id, copy_id, processes,
    jar, backend_source, logs_dir, maven_repo,
):
    from test_frontend_local import SERVICES

    indexes = {name: SERVICES.index(name) for name in ("orders", "inventory")}
    stopped = []
    try:
        for service in ("orders", "inventory"):
            index = indexes[service]
            process = processes[index]
            protocol.stop_one(process)
            stopped.append(service)
        fixture_due = datetime.now(timezone.utc) - timedelta(seconds=120)
        helper_source = protocol.E3 / "scripts/ShiftRoomDue.java"
        result = _shift_due(
            runtime, run_id, loan_id, copy_id,
            fixture_due, maven_repo, helper_source,
        )
        record["room_cycle"]["fixture"] = {
            "method": "direct H2 dueAt adjustment after stopping Orders and Inventory",
            "due_at": result["due_at"],
            "loan_rows": result["loan_rows"],
            "copy_rows": result["copy_rows"],
            "loan_due_fields": result["loan_due_fields"],
            "copy_due_fields": result["copy_due_fields"],
            "real_clock_waited": False,
        }
    finally:
        restart_failures = []
        for service in ("inventory", "orders"):
            if service in stopped:
                index = indexes[service]
                try:
                    processes[index] = protocol.start_one(
                        runtime, jar, backend_source, logs_dir, service
                    )
                except Exception:
                    restart_failures.append(service)
        if restart_failures:
            raise RuntimeError(
                "could not restart isolated H2 service(s): "
                + ", ".join(restart_failures)
            ) from None


def run(
    protocol, *, record: dict, runtime: Path, backend, browser,
    frontend_url: str, processes: list, jar: Path, backend_source: Path,
    logs_dir: Path, run_dir: Path, run_id: str, maven_repo: Path,
):
    """Append the ROOM workflow to an already-running, isolated H2 protocol run."""
    runtime = Path(runtime)
    logs_dir = Path(logs_dir)
    run_dir = Path(run_dir)
    contexts = []
    record["room_cycle"] = {
        "status": "IN_PROGRESS",
        "mode": "ROOM",
        "time_control": "synthetic dueAt fixture in disposable H2 only",
        "biometric_adapter": "synthetic test sample; no physical hardware claim",
    }

    def new_page():
        context = browser.new_context(
            ignore_https_errors=True, viewport={"width": 1440, "height": 900}
        )
        contexts.append(context)
        page = context.new_page()
        page.on(
            "pageerror",
            lambda _error: record.setdefault("javascript_errors", []).append("page_error"),
        )
        return page

    try:
        stage = "ROOM select synthetic reader and copies"
        catalog, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM catalog fixture",
            "GET", "/catalog?size=20",
        )
        candidates = [
            document for document in catalog.get("items", [])
            if sum(copy.get("state") == "AVAILABLE" for copy in document.get("copies", [])) >= 2
        ]
        protocol.require_check(
            record, "P05 ROOM has two available synthetic copies",
            bool(candidates),
        )
        document = candidates[0]
        available_copies = [
            copy for copy in document["copies"] if copy.get("state") == "AVAILABLE"
        ]
        copy_id = available_copies[0]["id"]
        rejection_copy_id = available_copies[1]["id"]
        room_hours = int(document.get("roomHours", 3))

        reader_token, _ = backend.login("lector2")
        reader_page = new_page()
        _login(reader_page, frontend_url, backend.credentials, "lector2")
        reader_page.evaluate("window.location.hash = 'home'")
        search = reader_page.get_by_label("Buscar en la colección", exact=True).first
        search.fill(document["title"])
        card = reader_page.locator("article.book-card").filter(
            has=reader_page.get_by_role(
                "heading", name=document["title"], exact=True
            )
        )
        expect(card).to_be_visible(timeout=10000)
        card.get_by_role("button", name="Solicitar", exact=True).click()
        dialog = reader_page.get_by_role(
            "dialog", name=f"Solicitar {document['title']}", exact=True
        )
        expect(dialog).to_be_visible()
        dialog.get_by_label("Ejemplar", exact=True).select_option(value=copy_id)
        dialog.get_by_label("Modalidad", exact=True).select_option(value="ROOM")
        request_body = {"copyIds": [copy_id], "mode": "ROOM"}
        with reader_page.expect_response(
            lambda response: (
                urllib.parse.urlsplit(response.url).path == "/api/requests"
                and response.request.method == "POST"
            ),
            timeout=20000,
        ) as request_info:
            dialog.get_by_role("button", name="Confirmar solicitud", exact=True).click()
        request_response = request_info.value
        request_payload = request_response.json()
        request_idempotency_key = request_response.request.headers.get(
            "idempotency-key", ""
        )
        request_correlation = _http_event(
            protocol, record, "P05 ROOM request from React", "POST",
            "/api/requests", request_response, request_payload, 201,
        )
        protocol.require_check(
            record, "P05 ROOM UI request returns 201 and idempotency key",
            request_response.status == 201 and bool(request_idempotency_key)
            and request_payload.get("mode") == "ROOM"
            and request_payload.get("state") == "PENDING",
            {"status": request_response.status, "mode": request_payload.get("mode"),
             "state": request_payload.get("state"), "idempotency_key_present": bool(request_idempotency_key)},
        )
        request_id = request_payload.get("id", "")
        protocol.require_check(record, "P05 ROOM request ID returned", bool(request_id))
        _trace(protocol, record, logs_dir, request_correlation, "orders", 201)
        _capture(protocol, record, run_dir, reader_page, f"{run_id}-room-request.png")
        expect(reader_page.get_by_role("dialog", name="Solicitud registrada")).to_be_visible(
            timeout=10000
        )
        reader_page.get_by_role("dialog", name="Solicitud registrada").get_by_role(
            "button", name="Aceptar", exact=True
        ).click()

        replay, replay_correlation = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM request idempotency replay",
            "POST", "/requests", token=reader_token, body=request_body,
            key=request_idempotency_key, status=201,
        )
        protocol.require_check(
            record, "P05 ROOM idempotency returns original request",
            replay.get("id") == request_id and replay.get("mode") == "ROOM",
            {"same_request": replay.get("id") == request_id},
        )
        requests, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM owner request persisted",
            "GET", "/requests?page=0&size=20", token=reader_token,
        )
        matching_requests = [
            row for row in requests.get("items", []) if row.get("id") == request_id
        ]
        protocol.require_check(
            record, "P05 ROOM exactly one persisted pending request",
            len(matching_requests) == 1
            and matching_requests[0].get("state") == "PENDING"
            and matching_requests[0].get("mode") == "ROOM",
            {"matching_rows": len(matching_requests)},
        )
        reader_page.get_by_role("button", name="Mi cuenta", exact=True).click()
        expect(reader_page.get_by_text(request_id, exact=True)).to_be_visible(timeout=10000)
        _capture(protocol, record, run_dir, reader_page, f"{run_id}-room-account-request.png")

        stage = "ROOM issue in librarian UI"
        librarian_token, _ = backend.login("bibliotecario")
        librarian_page = new_page()
        _login(librarian_page, frontend_url, backend.credentials, "bibliotecario")
        librarian_page.evaluate("window.location.hash = 'requests'")
        expect(librarian_page.get_by_role("heading", name="Preparar y entregar", exact=True)).to_be_visible()
        request_row = librarian_page.locator("tr").filter(has_text=request_id)
        expect(request_row).to_be_visible(timeout=15000)
        expect(request_row).to_contain_text("Sala")
        expect(request_row).to_contain_text("Pendiente")
        protocol.require_check(
            record, "P05 ROOM librarian queue shows Sala and pending request",
            request_row.is_visible(),
        )
        request_row.get_by_role("button", name="Verificar y entregar", exact=True).click()
        issue_dialog = librarian_page.get_by_role(
            "dialog", name="Verificar y confirmar entrega", exact=True
        )
        expect(issue_dialog).to_be_visible()
        fingerprint = backend.credentials["fingerprint2"]
        if len(fingerprint) < 32:
            raise protocol.RunAbort("synthetic_biometric_sample_too_short")
        issue_dialog.get_by_label("RUN presentado", exact=True).fill("11111111-1")
        issue_dialog.get_by_label(
            "Muestra del adaptador biométrico (base64)", exact=True
        ).fill(fingerprint)
        with librarian_page.expect_response(
            lambda response: (
                urllib.parse.urlsplit(response.url).path
                == f"/api/requests/{request_id}/issue"
                and response.request.method == "POST"
            ),
            timeout=20000,
        ) as issue_info:
            issue_dialog.get_by_role(
                "button", name="Verificar y confirmar entrega", exact=True
            ).click()
        issue_response = issue_info.value
        loan = issue_response.json()
        issue_correlation = _http_event(
            protocol, record, "P05 ROOM issue from librarian UI", "POST",
            f"/api/requests/{request_id}/issue", issue_response, loan, 200,
        )
        protocol.require_check(
            record, "P05 ROOM issue returns active ROOM loan",
            issue_response.status == 200 and loan.get("state") == "ACTIVE"
            and loan.get("mode") == "ROOM"
            and bool(loan.get("issuedAt")) and bool(loan.get("items")),
            {"status": issue_response.status, "state": loan.get("state"),
             "mode": loan.get("mode"), "items": len(loan.get("items", []))},
        )
        _trace(protocol, record, logs_dir, issue_correlation, "orders", 200)
        loan_id = loan["id"]
        item = next(
            (entry for entry in loan["items"] if entry.get("copyId") == copy_id), {}
        )
        issued_at = _instant(loan["issuedAt"])
        due_at = _instant(item["dueAt"])
        end_of_local_day = (
            issued_at.astimezone(ZONE).replace(
                hour=23, minute=59, second=59, microsecond=999999
            )
        ).astimezone(timezone.utc)
        expected_due = min(issued_at + timedelta(hours=room_hours), end_of_local_day)
        protocol.require_check(
            record, "P05 ROOM dueAt follows hours and Santiago day boundary",
            bool(item) and abs((due_at - expected_due).total_seconds()) <= 0.001,
            {"room_hours": room_hours, "due_at": item.get("dueAt"),
             "expected_due_at": expected_due.isoformat()},
        )
        protocol.require_check(
            record, "P05 ROOM loan item references selected copy",
            bool(item) and item.get("state") == "ACTIVE",
            {"copy_id": copy_id, "item_state": item.get("state")},
        )
        try:
            librarian_page.get_by_role("dialog", name="Entrega procesada").get_by_role(
                "button", name="Aceptar", exact=True
            ).click(timeout=3000)
        except Exception:
            pass
        _capture(protocol, record, run_dir, librarian_page, f"{run_id}-room-issued.png")

        librarian_catalog, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM inventory persisted",
            "GET", "/catalog?size=20",
        )
        copy_after_issue = next(
            (copy for doc in librarian_catalog.get("items", [])
             for copy in doc.get("copies", []) if copy.get("id") == copy_id),
            {},
        )
        protocol.require_check(
            record, "P05 ROOM copy persists in ROOM state",
            copy_after_issue.get("state") == "ROOM"
            and copy_after_issue.get("dueAt") == item.get("dueAt"),
            {"copy_state": copy_after_issue.get("state")},
        )
        exit_check, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM exit check is denied",
            "GET", f"/exit-check/{copy_id}", token=librarian_token,
        )
        protocol.require_check(
            record, "P05 ROOM software exit check disallows leaving",
            exit_check.get("allowExit") is False
            and exit_check.get("adapter") == "SOFTWARE_TEST_NO_PHYSICAL_RFID",
            {"allow_exit": exit_check.get("allowExit"),
             "adapter": exit_check.get("adapter")},
        )

        stage = "ROOM overdue initial state"
        admin_token, _ = backend.login("admin")
        initial_overdue, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM overdue starts empty",
            "GET", "/overdue?size=20&mode=ROOM", token=admin_token,
        )
        protocol.require_check(
            record, "P05 ROOM not overdue before dueAt",
            initial_overdue.get("total") == 0
            and not initial_overdue.get("items"),
            {"total": initial_overdue.get("total")},
        )
        admin_page = new_page()
        _login(admin_page, frontend_url, backend.credentials, "admin")
        admin_page.evaluate("window.location.hash = 'overdue'")
        expect(admin_page.get_by_role(
            "heading", name="Administración de morosidad", exact=True
        )).to_be_visible()
        room_mode_select = admin_page.locator("form.table-tools select")
        expect(room_mode_select).to_be_visible(timeout=10000)
        expect(room_mode_select.locator('option[value="ROOM"]')).to_have_count(1)
        room_mode_select.select_option(value="ROOM", timeout=5000)
        protocol.require_check(
            record,
            "P05 ROOM overdue filter selects Sala",
            room_mode_select.input_value() == "ROOM",
            {"selected_mode": room_mode_select.input_value()},
        )
        admin_page.get_by_role("button", name="Consultar morosidad", exact=True).click()
        expect(
            admin_page.get_by_role("status").filter(
                has_text="No hay ejemplares atrasados en esta modalidad."
            )
        ).to_be_visible(timeout=10000)
        _capture(protocol, record, run_dir, admin_page, f"{run_id}-room-overdue-empty.png")

        stage = "ROOM disposable overdue fixture"
        _run_fixture(
            protocol, record, runtime, run_id, loan_id, copy_id, processes,
            jar, backend_source, logs_dir, maven_repo,
        )
        overdue, overdue_correlation = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM overdue after H2 fixture",
            "GET", "/overdue?size=20&mode=ROOM", token=admin_token,
        )
        overdue_item = next(
            (row for row in overdue.get("items", [])
             if row.get("loanId") == loan_id and row.get("copyId") == copy_id),
            {},
        )
        protocol.require_check(
            record, "P05 ROOM overdue query returns the loan after fixture",
            overdue.get("total") == 1 and bool(overdue_item)
            and overdue_item.get("mode") == "ROOM",
            {"total": overdue.get("total"), "matching_loan": bool(overdue_item)},
        )
        admin_page.get_by_role("button", name="Consultar morosidad", exact=True).click()
        overdue_row = admin_page.locator("tr").filter(has_text=copy_id)
        expect(overdue_row).to_be_visible(timeout=10000)
        _capture(protocol, record, run_dir, admin_page, f"{run_id}-room-overdue.png")

        stage = "ROOM late return and sanction"
        librarian_page.evaluate("window.location.hash = 'returns'")
        expect(librarian_page.get_by_role(
            "heading", name="Registrar devolución", exact=True
        )).to_be_visible()
        librarian_page.get_by_label("Código del ejemplar", exact=True).fill(copy_id)
        with librarian_page.expect_response(
            lambda response: (
                urllib.parse.urlsplit(response.url).path == "/api/returns"
                and response.request.method == "POST"
            ),
            timeout=20000,
        ) as return_info:
            librarian_page.get_by_role(
                "button", name="Registrar devolución", exact=True
            ).click()
        return_response = return_info.value
        returned = return_response.json()
        return_correlation = _http_event(
            protocol, record, "P05 ROOM late return from librarian UI", "POST",
            "/api/returns", return_response, returned, 200,
        )
        returned_at = _instant(returned["returnedAt"]) if returned.get("returnedAt") else None
        ready_at = _instant(returned["readyAt"]) if returned.get("readyAt") else None
        sanction_until = _instant(returned["sanctionUntil"]) if returned.get("sanctionUntil") else None
        protocol.require_check(
            record, "P05 ROOM return registers overdue sanction",
            return_response.status == 200 and returned.get("late") is True
            and sanction_until is not None and returned.get("state") == "RETURNED",
            {"status": return_response.status, "late": returned.get("late"),
             "sanction_present": sanction_until is not None,
             "return_state": returned.get("state")},
        )
        protocol.require_check(
            record, "P05 ROOM readyAt is thirty minutes after return",
            returned_at is not None and ready_at is not None
            and abs((ready_at - returned_at).total_seconds() - 1800) <= 0.001,
            {"ready_at": returned.get("readyAt"),
             "returned_at": returned.get("returnedAt")},
        )
        protocol.require_check(
            record, "P05 ROOM short overdue applies one sanction day",
            returned_at is not None and sanction_until is not None
            and abs((sanction_until - returned_at).total_seconds() - 86400) <= 1,
            {"sanction_until": returned.get("sanctionUntil")},
        )
        _trace(protocol, record, logs_dir, return_correlation, "orders", 200)
        _capture(protocol, record, run_dir, librarian_page, f"{run_id}-room-return.png")

        loan_after, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM loan state after return",
            "GET", f"/loans/{loan_id}", token=reader_token,
        )
        loans_after, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM reader sanction persisted",
            "GET", "/loans?page=0&size=20", token=reader_token,
        )
        persisted_sanction = _instant(loans_after["sanctionUntil"]) \
            if loans_after.get("sanctionUntil") else None
        protocol.require_check(
            record, "P05 ROOM loan closes and item returns",
            loan_after.get("state") == "CLOSED"
            and any(entry.get("copyId") == copy_id and entry.get("state") == "RETURNED"
                    for entry in loan_after.get("items", [])),
            {"loan_state": loan_after.get("state"),
             "item_states": [entry.get("state") for entry in loan_after.get("items", [])]},
        )
        protocol.require_check(
            record, "P05 ROOM sanction is persisted on reader account",
            persisted_sanction is not None and persisted_sanction > datetime.now(timezone.utc),
            {"sanction_persisted": persisted_sanction is not None},
        )
        inventory_after, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 ROOM copy reshelving persists",
            "GET", "/catalog?size=20",
        )
        returned_copy = next(
            (copy for doc in inventory_after.get("items", [])
             for copy in doc.get("copies", []) if copy.get("id") == copy_id),
            {},
        )
        protocol.require_check(
            record, "P05 ROOM copy is reshelving with readyAt",
            returned_copy.get("state") == "RESHELVING"
            and returned_copy.get("readyAt") == returned.get("readyAt"),
            {"copy_state": returned_copy.get("state"),
             "ready_at_present": bool(returned_copy.get("readyAt"))},
        )

        stage = "ROOM sanction UI and blocked follow-up"
        fresh_reader_page = new_page()
        _login(fresh_reader_page, frontend_url, backend.credentials, "lector2")
        fresh_reader_token, _ = backend.login("lector2")
        expect(fresh_reader_page.get_by_text("No puedes solicitar hasta", exact=False)).to_be_visible(
            timeout=15000
        )
        loan_card = fresh_reader_page.locator("article.account-loan").filter(has_text=loan_id)
        expect(loan_card).to_be_visible()
        _capture(protocol, record, run_dir, fresh_reader_page, f"{run_id}-room-sanction-account.png")
        fresh_reader_page.evaluate("window.location.hash = 'home'")
        search = fresh_reader_page.get_by_label("Buscar en la colección", exact=True).first
        search.fill(document["title"])
        card = fresh_reader_page.locator("article.book-card").filter(
            has=fresh_reader_page.get_by_role("heading", name=document["title"], exact=True)
        )
        expect(card).to_be_visible(timeout=10000)
        card.get_by_role("button", name="Solicitar", exact=True).click()
        rejected_dialog = fresh_reader_page.get_by_role(
            "dialog", name=f"Solicitar {document['title']}", exact=True
        )
        rejected_dialog.get_by_label("Ejemplar", exact=True).select_option(
            value=rejection_copy_id
        )
        rejected_dialog.get_by_label("Modalidad", exact=True).select_option(value="ROOM")
        with fresh_reader_page.expect_response(
            lambda response: (
                urllib.parse.urlsplit(response.url).path == "/api/requests"
                and response.request.method == "POST"
            ),
            timeout=20000,
        ) as rejected_info:
            rejected_dialog.get_by_role(
                "button", name="Confirmar solicitud", exact=True
            ).click()
        rejected_response = rejected_info.value
        rejected_payload = rejected_response.json()
        rejected_response_correlation = _http_event(
            protocol, record, "P05 sanctioned reader request rejected in React",
            "POST", "/api/requests", rejected_response, rejected_payload, 409,
        )
        protocol.require_check(
            record, "P05 sanction blocks subsequent UI request",
            rejected_response.status == 409
            and protocol.error_code(rejected_payload) == "READER_SANCTIONED",
            {"status": rejected_response.status,
             "error_code": protocol.error_code(rejected_payload)},
        )
        expect(fresh_reader_page.get_by_role("alert")).to_be_visible(timeout=10000)
        _trace(protocol, record, logs_dir, rejected_response_correlation, "orders", 409)
        _capture(protocol, record, run_dir, fresh_reader_page, f"{run_id}-room-request-blocked.png")

        requests_after, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 rejected request creates no row",
            "GET", "/requests?page=0&size=20", token=fresh_reader_token,
        )
        ids_after = [row.get("id") for row in requests_after.get("items", [])]
        inventory_final, _ = _api_check(
            protocol, record, logs_dir, backend, "P05 rejected request leaves other copy available",
            "GET", "/catalog?size=20",
        )
        final_rejection_copy = next(
            (copy for doc in inventory_final.get("items", [])
             for copy in doc.get("copies", []) if copy.get("id") == rejection_copy_id),
            {},
        )
        protocol.require_check(
            record, "P05 blocked follow-up has no request or inventory mutation",
            ids_after == [request_id] and final_rejection_copy.get("state") == "AVAILABLE",
            {"request_rows": len(ids_after),
             "rejection_copy_state": final_rejection_copy.get("state")},
        )
        record["room_cycle"].update({
            "status": "PASSED",
            "request_id": request_id,
            "loan_id": loan_id,
            "copy_id": copy_id,
            "rejection_copy_id": rejection_copy_id,
            "room_hours": room_hours,
            "issued_at": loan.get("issuedAt"),
            "original_due_at": item.get("dueAt"),
            "return_state": returned.get("state"),
            "sanction_until": returned.get("sanctionUntil"),
            "ready_at": returned.get("readyAt"),
            "ui_correlations": [
                value for value in (
                    request_correlation, issue_correlation, overdue_correlation,
                    return_correlation, rejected_response_correlation,
                ) if value
            ],
            "time_control_limit": (
                "The overdue condition was induced by changing dueAt in disposable H2; "
                "this does not prove a real-time wait or the ROOM clock boundary."
            ),
        })
    except Exception:
        record["room_cycle"]["status"] = "INCOMPLETE"
        record["room_cycle"]["failed_stage"] = locals().get("stage", "unknown")
        raise
    finally:
        for context in reversed(contexts):
            try:
                context.close()
            except Exception:
                pass
