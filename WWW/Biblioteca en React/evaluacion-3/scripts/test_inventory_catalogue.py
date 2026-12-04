#!/usr/bin/env python3
"""Exercise synthetic inventory CRUD and in-room catalogue filters in H2."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import ssl
import subprocess
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid

from playwright.sync_api import expect, sync_playwright


def endpoint_name(path: str) -> str:
    clean = path.split("?", 1)[0]
    if clean.endswith("/copies") and clean.startswith("/api/documents/"):
        return "/api/documents/{id}/copies"
    if clean.startswith("/api/documents/"):
        return "/api/documents/{id}"
    if clean.startswith("/api/copies/"):
        return "/api/copies/{id}"
    if clean.endswith("/issue") and clean.startswith("/api/requests/"):
        return "/api/requests/{id}/issue"
    if clean.startswith("/api/requests/"):
        return "/api/requests/{id}"
    return clean


def error_code(value: object) -> str | None:
    if not isinstance(value, dict):
        return None
    error = value.get("error")
    if isinstance(error, dict):
        code = error.get("code")
        return code if isinstance(code, str) else None
    code = value.get("code")
    return code if isinstance(code, str) else None


class Api:
    def __init__(self, runtime: Path):
        self.runtime = runtime.resolve()
        self.profile = json.loads((self.runtime / "profile.json").read_text())
        self.base = f"https://localhost:{self.profile['ports']['gateway']}/api"
        self.context = ssl.create_default_context(
            cafile=str(self.runtime / "setup" / "ca.crt")
        )
        self.credentials = json.loads(
            (self.runtime / "demo-credentials.json").read_text()
        )
        self.events: list[dict[str, object]] = []

    def call(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        token: str | None = None,
        key: str | None = None,
    ) -> tuple[int, dict]:
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if key:
            headers["Idempotency-Key"] = key
        request = urllib.request.Request(
            self.base + path, data=data, method=method, headers=headers
        )
        status = 0
        payload: dict = {}
        response_headers = {}
        try:
            with urllib.request.urlopen(
                request, context=self.context, timeout=15
            ) as response:
                status = response.status
                response_headers = response.headers
                try:
                    value = json.loads(response.read())
                    payload = value if isinstance(value, dict) else {}
                except (json.JSONDecodeError, UnicodeDecodeError):
                    payload = {}
        except urllib.error.HTTPError as error:
            status = error.code
            response_headers = error.headers
            try:
                value = json.loads(error.read())
                payload = value if isinstance(value, dict) else {}
            except (json.JSONDecodeError, UnicodeDecodeError):
                payload = {}
        self.events.append(
            {
                "method": method,
                "endpoint": endpoint_name(path),
                "status": status,
                "error_code": error_code(payload),
                "correlation_present": bool(
                    response_headers.get("X-Correlation-ID")
                ),
            }
        )
        return status, payload

    def login(self, role: str) -> str:
        credential = self.credentials[role]
        status, data = self.call(
            "POST",
            "/auth/login",
            body={
                "email": credential["email"],
                "password": credential["password"],
            },
        )
        if status != 200 or not isinstance(data.get("token"), str):
            raise RuntimeError(f"login_{role}_failed")
        return data["token"]


def document_body(document: dict, *, stock: int | None = None) -> dict:
    fields = (
        "title",
        "author",
        "type",
        "medium",
        "category",
        "description",
        "publisher",
        "edition",
        "year",
        "shelf",
        "homeDays",
        "roomHours",
    )
    body = {field: document.get(field) for field in fields}
    body["stock"] = document.get("total", 0) if stock is None else stock
    return body


def verify_candidate(api: "Api") -> dict[str, object]:
    project = "bec-e3-close-20261204a"
    try:
        ids = subprocess.check_output(
            [
                "docker",
                "ps",
                "-q",
                "--filter",
                f"label=com.docker.compose.project={project}",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).split()
        if len(ids) != 10:
            raise RuntimeError("candidate_service_count_mismatch")
        inspected = json.loads(
            subprocess.check_output(
                ["docker", "inspect", *ids],
                text=True,
                stderr=subprocess.DEVNULL,
            )
        )
        services = set()
        for container in inspected:
            labels = container.get("Config", {}).get("Labels") or {}
            state = container.get("State") or {}
            if labels.get("com.docker.compose.project") != project:
                raise RuntimeError("candidate_project_label_mismatch")
            if state.get("Status") != "running":
                raise RuntimeError("candidate_service_not_running")
            services.add(labels.get("com.docker.compose.service"))
            ports = container.get("NetworkSettings", {}).get("Ports") or {}
            published = [
                binding
                for bindings in ports.values()
                if bindings
                for binding in bindings
            ]
            if labels.get("com.docker.compose.service") == "gateway":
                if len(published) != 1 or published[0].get("HostIp") != "127.0.0.1":
                    raise RuntimeError("candidate_gateway_not_loopback_only")
            elif published:
                raise RuntimeError("candidate_non_gateway_port_published")
        expected = {
            "auth",
            "clients",
            "gateway",
            "graphql",
            "inventory",
            "mail",
            "notifications",
            "orders",
            "payments",
            "secrets",
        }
        if services != expected:
            raise RuntimeError("candidate_service_set_mismatch")
        shared_resources: dict[str, dict[str, object]] = {}
        candidate_ports = {"20449", "20450"}
        candidate_networks = {
            name
            for container in inspected
            for name in (container.get("NetworkSettings", {}).get("Networks") or {})
        }
        candidate_volumes = {
            mount.get("Name")
            for container in inspected
            for mount in container.get("Mounts", [])
            if mount.get("Type") == "volume" and mount.get("Name")
        }
        for shared in ("bec-caso16", "bec-e3-ui-h2-20261202a"):
            shared_ids = subprocess.check_output(
                [
                    "docker",
                    "ps",
                    "-aq",
                    "--filter",
                    f"label=com.docker.compose.project={shared}",
                ],
                text=True,
                stderr=subprocess.DEVNULL,
            ).split()
            shared_containers = (
                json.loads(
                    subprocess.check_output(
                        ["docker", "inspect", *shared_ids],
                        text=True,
                        stderr=subprocess.DEVNULL,
                    )
                )
                if shared_ids
                else []
            )
            state_counts: dict[str, int] = {}
            shared_networks: set[str] = set()
            shared_volumes: set[str] = set()
            for container in shared_containers:
                labels = container.get("Config", {}).get("Labels") or {}
                if labels.get("com.docker.compose.project") != shared:
                    raise RuntimeError("shared_project_label_mismatch")
                state = (container.get("State") or {}).get("Status", "unknown")
                state_counts[state] = state_counts.get(state, 0) + 1
                shared_networks.update(
                    (container.get("NetworkSettings", {}).get("Networks") or {}).keys()
                )
                for mount in container.get("Mounts", []):
                    if mount.get("Type") == "volume" and mount.get("Name"):
                        shared_volumes.add(mount["Name"])
                bindings = (
                    container.get("HostConfig", {}).get("PortBindings") or {}
                )
                for host_bindings in bindings.values():
                    for binding in host_bindings or []:
                        if binding.get("HostPort") in candidate_ports:
                            raise RuntimeError("shared_candidate_port_collision")
            if candidate_networks.intersection(shared_networks):
                raise RuntimeError("candidate_shared_network_overlap")
            if candidate_volumes.intersection(shared_volumes):
                raise RuntimeError("candidate_shared_volume_overlap")
            shared_resources[shared] = {
                "containers": len(shared_containers),
                "states": state_counts,
                "shares_candidate_network": False,
                "shares_candidate_volume": False,
                "candidate_port_collision": False,
            }
    except (subprocess.CalledProcessError, OSError, json.JSONDecodeError):
        raise RuntimeError("docker_isolation_preflight_failed") from None

    status, payload = api.call("GET", "/health")
    if status != 200 or payload.get("status") != "UP":
        raise RuntimeError("candidate_gateway_health_failed")
    return {
        "compose_project": project,
        "running_services": len(services),
        "gateway_loopback_only": True,
        "shared_projects_untouched": True,
        "shared_resources": shared_resources,
        "gateway_health": "UP",
    }


def dismiss_notice(page, title: str) -> None:
    dialog = page.get_by_role("dialog", name=title, exact=True)
    expect(dialog).to_be_visible(timeout=10000)
    dialog.get_by_role("button", name="Aceptar", exact=True).click()


def fill_document_form(form, *, title: str, author: str, stock: int, shelf: str, room_hours: int) -> None:
    form.get_by_label("Título", exact=True).fill(title)
    form.get_by_label("Autor", exact=True).fill(author)
    form.get_by_label("Subcategoría", exact=True).fill("Pruebas sintéticas")
    form.get_by_label("Descripción", exact=True).fill("Material ficticio de evaluación.")
    form.get_by_label("Stock", exact=True).fill(str(stock))
    form.get_by_label("Editorial", exact=True).fill("Editorial TEST")
    form.get_by_label("Edición", exact=True).fill("1")
    form.get_by_label("Año", exact=True).fill(str(datetime.now().year))
    form.get_by_label("Ubicación / estante", exact=True).fill(shelf)
    form.get_by_label("Plazo domicilio (días)", exact=True).fill("7")
    form.get_by_label("Plazo sala (horas)", exact=True).fill(str(room_hours))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    api = Api(args.runtime)
    evidence: dict[str, object] = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "profile": api.profile.get("profile"),
        "test": "automated browser/API; synthetic H2 data",
        "api_tls": "runtime CA and hostname verification enabled",
        "manual_pmr": False,
        "checks": [],
        "http": api.events,
        "cleanup": {},
    }
    checks: list[dict[str, object]] = evidence["checks"]
    admin_token: str | None = None
    reader_token: str | None = None
    pending_request_id: str | None = None
    inventory_document_id: str | None = None
    room_document_id: str | None = None
    room_request_id: str | None = None
    room_copy_id: str | None = None
    room_loan_issued = False
    keep_room_fixture = False
    browser = None
    playwright = None
    page = None

    def check(name: str, passed: bool, **observed) -> None:
        checks.append({"name": name, "passed": bool(passed), **observed})
        if not passed:
            raise AssertionError(name)

    def create_document(page, title: str, *, stock: int, room_hours: int) -> str:
        page.get_by_role("button", name="Colección", exact=True).click()
        expect(page.get_by_role("heading", name="Colecciones", exact=True)).to_be_visible()
        page.locator(".table-tools").get_by_role(
            "button", name="Añadir documento", exact=True
        ).click()
        form = page.locator("form.document-form")
        fill_document_form(
            form,
            title=title,
            author="Autor sintético",
            stock=stock,
            shelf="E3-TEST-01",
            room_hours=room_hours,
        )
        with page.expect_response(
            lambda response: response.url.endswith("/api/documents")
            and response.request.method == "POST"
        ) as pending:
            form.get_by_role(
                "button", name="Añadir documento", exact=True
            ).click()
        response = pending.value
        if response.status != 201:
            raise RuntimeError("document_create_rejected")
        document_id = response.json()["id"]
        dismiss_notice(page, "Documento añadido")
        return document_id

    def find_collection_row(page, document_id: str, title: str):
        page.get_by_placeholder(
            "Buscar en la colección", exact=True
        ).fill(title)
        row = page.locator(f'tr[data-document-id="{document_id}"]')
        expect(row).to_be_visible(timeout=10000)
        return row

    def edit_document(page, document_id: str, title: str):
        row = find_collection_row(page, document_id, title)
        row.get_by_role("button", name="Editar", exact=False).click()
        form = page.locator("form.document-form")
        try:
            expect(
                form.get_by_role(
                    "heading", name="Editar documento", exact=True
                )
            ).to_be_visible(timeout=15000)
        except Exception:
            try:
                current_route = urllib.parse.urlsplit(page.url).fragment.split("/")[0]
                evidence["edit_transition_diagnostic"] = {
                    "page_closed": page.is_closed(),
                    "route": current_route
                    if current_route in {"home", "menu", "collections", "add", "edit"}
                    else "other",
                    "document_form_count": page.locator(
                        "form.document-form"
                    ).count(),
                    "edit_heading_count": page.get_by_role(
                        "heading", name="Editar documento", exact=True
                    ).count(),
                    "add_heading_count": page.get_by_role(
                        "heading", name="Añadir documento", exact=True
                    ).count(),
                    "loading_count": page.get_by_text(
                        "Cargando documento…", exact=True
                    ).count(),
                    "error_box_count": page.locator(".error-box").count(),
                }
                page.screenshot(
                    path=str(args.output / "private-failure-ui.png"),
                    full_page=True,
                )
            except Exception as diagnostic_error:
                evidence["edit_transition_diagnostic"] = {
                    "available": False,
                    "failure_type": type(diagnostic_error).__name__,
                }
            raise
        return form

    def save_document(page, form, expected_status: int, *, stock: int | None = None):
        if stock is not None:
            form.get_by_label("Stock", exact=True).fill(str(stock))
        with page.expect_response(
            lambda response: "/api/documents/" in response.url
            and response.request.method == "PUT"
        ) as pending:
            form.get_by_role("button", name="Confirmar edición", exact=True).click()
        response = pending.value
        if response.status == expected_status:
            if expected_status < 300:
                dismiss_notice(page, "Documento actualizado")
            return response
        return response

    run_tag = uuid.uuid4().hex[:10].upper()
    r02_title = f"E3 R02 {run_tag}"
    r02_edited_title = f"E3 R02 Editado {run_tag}"
    r07_title = f"E3 R07 Sala {run_tag}"
    stage = "preflight"

    try:
        if api.profile.get("profile") != "h2":
            raise RuntimeError("expected_h2_runtime")
        evidence["preflight"] = verify_candidate(api)
        admin_token = api.login("bibliotecario")
        reader_token = api.login("lector2")
        playwright = sync_playwright().start()
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            ignore_https_errors=True, viewport={"width": 1440, "height": 900}
        )
        page = context.new_page()
        js_errors: list[str] = []
        page.on("pageerror", lambda _error: js_errors.append("uncaught"))
        page.goto(args.url, wait_until="networkidle")
        expect(page.locator(".home-screen")).to_be_visible()
        page.locator(".auth-button").click()
        page.locator("form.login-card").wait_for(state="visible")
        credential = api.credentials["bibliotecario"]
        page.get_by_label("Correo electrónico", exact=True).fill(credential["email"])
        page.get_by_label("Contraseña", exact=True).fill(credential["password"])
        page.locator("form.login-card").get_by_role(
            "button", name="Ingresar", exact=True
        ).click()
        expect(page.get_by_role("heading", name="Menú principal", exact=True)).to_be_visible()

        stage = "R02_create_and_edit_document"
        inventory_document_id = create_document(
            page, r02_title, stock=1, room_hours=2
        )
        initial_status, initial = api.call(
            "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
        )
        check(
            "R02 UI document creation persists one copy",
            initial_status == 200 and initial.get("total") == 1,
            total=initial.get("total"),
        )

        page.get_by_role("button", name="Colección", exact=True).click()
        form = edit_document(page, inventory_document_id, r02_title)
        form.get_by_label("Título", exact=True).fill(r02_edited_title)
        form.get_by_label("Autor", exact=True).fill("Autor sintético editado")
        save_response = save_document(page, form, 200)
        check("R02 UI edit returns success", save_response.status == 200, status=save_response.status)
        page.reload(wait_until="networkidle")
        login_form = page.locator("form.login-card")
        expect(login_form).to_be_visible(timeout=10000)
        librarian_credentials = api.credentials["bibliotecario"]
        login_form.get_by_label("Correo electrónico", exact=True).fill(
            librarian_credentials["email"]
        )
        login_form.get_by_label("Contraseña", exact=True).fill(
            librarian_credentials["password"]
        )
        login_form.get_by_role("button", name="Ingresar", exact=True).click()
        expect(
            page.get_by_role("heading", name="Menú principal", exact=True)
        ).to_be_visible(timeout=10000)
        page.get_by_role("button", name="Colección", exact=True).click()
        expect(
            page.get_by_role("heading", name="Colecciones", exact=True)
        ).to_be_visible()
        reloaded_form = edit_document(page, inventory_document_id, r02_edited_title)
        expect(
            reloaded_form.get_by_label("Título", exact=True)
        ).to_have_value(r02_edited_title)
        expect(
            reloaded_form.get_by_label("Autor", exact=True)
        ).to_have_value("Autor sintético editado")
        check("R02 edited metadata survives reload and reauthentication", True)

        edited_status, edited = api.call(
            "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
        )
        check(
            "R02 independent API read confirms post-reload metadata",
            edited_status == 200
            and edited.get("title") == r02_edited_title
            and edited.get("author") == "Autor sintético editado",
            status=edited_status,
        )

        stage = "R02_add_move_and_resize_copies"
        page.get_by_role("button", name="Colección", exact=True).click()
        form = edit_document(page, inventory_document_id, r02_edited_title)
        added_copy_code = f"E3R02-{run_tag}"
        copy_form = page.locator("form.copy-add-form")
        copy_form.get_by_label("Código del ejemplar", exact=True).fill(added_copy_code)
        copy_form.get_by_label("Ubicación", exact=True).fill("E3-TEST-02")
        with page.expect_response(
            lambda response: response.url.endswith(
                f"/api/documents/{inventory_document_id}/copies"
            )
            and response.request.method == "POST"
        ) as add_copy_wait:
            copy_form.get_by_role("button", name="Añadir ejemplar", exact=True).click()
        add_copy_response = add_copy_wait.value
        check(
            "R02 UI adds an explicitly coded copy",
            add_copy_response.status == 201,
            status=add_copy_response.status,
        )
        dismiss_notice(page, "Ejemplar incorporado")
        copy_row = page.locator("tr").filter(has_text=added_copy_code)
        expect(copy_row).to_be_visible()
        copy_row.get_by_label(f"Nueva ubicación {added_copy_code}").fill("E3-TEST-03")
        with page.expect_response(
            lambda response: response.url.endswith(f"/api/copies/{added_copy_code}")
            and response.request.method == "PUT"
        ) as move_wait:
            copy_row.get_by_role("button", name="Guardar ubicación", exact=True).click()
        move_response = move_wait.value
        check("R02 UI changes copy location", move_response.status == 200, status=move_response.status)
        dismiss_notice(page, "Ubicación actualizada")

        page.get_by_role("button", name="Colección", exact=True).click()
        form = edit_document(page, inventory_document_id, r02_edited_title)
        increase_response = save_document(page, form, 200, stock=3)
        check("R02 stock increase succeeds", increase_response.status == 200, status=increase_response.status)
        expanded_status, expanded = api.call(
            "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
        )
        check(
            "R02 stock equals active copies after increase",
            expanded_status == 200
            and expanded.get("total") == 3
            and len(expanded.get("copies", [])) == 3,
            total=expanded.get("total"),
            copy_count=len(expanded.get("copies", [])),
        )

        stage = "R02 reject_roles_and_in_use_stock"
        copies = expanded.get("copies", [])
        held_copy = copies[0]["id"]
        request_status, request_data = api.call(
            "POST",
            "/requests",
            body={"copyIds": [held_copy], "mode": "HOME"},
            token=reader_token,
            key=uuid.uuid4().hex,
        )
        check(
            "R02 reader request creates a controlled active hold",
            request_status == 201 and bool(request_data.get("id")),
            status=request_status,
        )
        pending_request_id = request_data.get("id")
        held_status, held_document = api.call(
            "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
        )
        held_rows = held_document.get("copies", [])
        check(
            "R02 hold state is visible and copy count remains unchanged",
            held_status == 200
            and held_document.get("total") == 3
            and any(
                row.get("id") == held_copy and row.get("state") == "HELD"
                for row in held_rows
            ),
            total=held_document.get("total"),
        )
        reader_stock_status, _ = api.call(
            "PUT",
            f"/documents/{urllib.parse.quote(inventory_document_id)}",
            body=document_body(held_document, stock=2),
            token=reader_token,
        )
        reader_add_status, _ = api.call(
            "POST",
            f"/documents/{urllib.parse.quote(inventory_document_id)}/copies",
            body={"code": f"E3DENY-{run_tag}", "shelf": "E3-TEST-04"},
            token=reader_token,
        )
        check(
            "R02 reader role cannot edit stock or add copies",
            reader_stock_status == 403 and reader_add_status == 403,
            edit_status=reader_stock_status,
            add_copy_status=reader_add_status,
        )

        admin_stock_status, admin_stock_error = api.call(
            "PUT",
            f"/documents/{urllib.parse.quote(inventory_document_id)}",
            body=document_body(held_document, stock=0),
            token=admin_token,
        )
        held_delete_status, _ = api.call(
            "DELETE", f"/copies/{urllib.parse.quote(held_copy)}", token=admin_token
        )
        unchanged_status, unchanged = api.call(
            "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
        )
        check(
            "R02 stock cannot retire a held copy and transaction is atomic",
            admin_stock_status == 409
            and error_code(admin_stock_error) == "STOCK_IN_USE"
            and unchanged_status == 200
            and unchanged.get("total") == 3
            and any(
                row.get("id") == held_copy and row.get("state") == "HELD"
                for row in unchanged.get("copies", [])
            ),
            status=admin_stock_status,
            error_code=error_code(admin_stock_error),
            total_after=unchanged.get("total"),
        )
        check(
            "R02 held copy cannot be individually retired",
            held_delete_status == 409,
            status=held_delete_status,
        )

        cancel_status, _ = api.call(
            "DELETE",
            f"/requests/{urllib.parse.quote(pending_request_id)}",
            token=reader_token,
        )
        pending_request_id = None if cancel_status == 200 else pending_request_id
        check("R02 controlled hold is cancelled", cancel_status == 200, status=cancel_status)
        page.get_by_role("button", name="Colección", exact=True).click()
        form = edit_document(page, inventory_document_id, r02_edited_title)
        decrease_response = save_document(page, form, 200, stock=2)
        check("R02 stock decrease succeeds for available copy", decrease_response.status == 200, status=decrease_response.status)
        reduced_status, reduced = api.call(
            "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
        )
        check(
            "R02 stock decrease retires exactly one copy",
            reduced_status == 200
            and reduced.get("total") == 2
            and len(reduced.get("copies", [])) == 2,
            total=reduced.get("total"),
            copy_count=len(reduced.get("copies", [])),
        )

        stage = "R02 retire_and_archive"
        page.get_by_role("button", name="Colección", exact=True).click()
        form = edit_document(page, inventory_document_id, r02_edited_title)
        available = next(
            row for row in reduced["copies"] if row.get("state") == "AVAILABLE"
        )
        available_code = available["id"]
        copy_row = page.locator("tr").filter(has_text=available_code)
        copy_row.get_by_role("button", name="Retirar", exact=True).click()
        retire_dialog = page.get_by_role("dialog", name="Retirar ejemplar", exact=True)
        with page.expect_response(
            lambda response: response.url.endswith(f"/api/copies/{available_code}")
            and response.request.method == "DELETE"
        ) as retire_wait:
            retire_dialog.get_by_role(
                "button", name="Confirmar retiro", exact=True
            ).click()
        retire_response = retire_wait.value
        check("R02 available copy can be retired", retire_response.status == 200, status=retire_response.status)
        dismiss_notice(page, "Ejemplar retirado")

        page.get_by_role("button", name="Colección", exact=True).click()
        form = edit_document(page, inventory_document_id, r02_edited_title)
        form.get_by_role("button", name="Eliminar de colección", exact=True).click()
        archive_dialog = page.get_by_role("dialog", name="Confirmar eliminación", exact=True)
        with page.expect_response(
            lambda response: response.url.endswith(
                f"/api/documents/{inventory_document_id}"
            )
            and response.request.method == "DELETE"
        ) as archive_wait:
            archive_dialog.get_by_role(
                "button", name="Confirmar eliminación", exact=True
            ).click()
        archive_response = archive_wait.value
        check("R02 UI archives an unused document", archive_response.status == 200, status=archive_response.status)
        dismiss_notice(page, "Documento eliminado")
        archived_status, _ = api.call(
            "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
        )
        check("R02 archived document leaves public catalogue", archived_status == 404, status=archived_status)
        inventory_document_id = None

        stage = "R07_room_filter_and_pagination"
        room_document_id = create_document(page, r07_title, stock=1, room_hours=8)
        room_status, room_document = api.call(
            "GET", f"/catalog/{urllib.parse.quote(room_document_id)}"
        )
        check("R07 synthetic ROOM fixture has one available copy", room_status == 200 and room_document.get("available") == 1)
        room_copy = room_document["copies"][0]["id"]
        room_copy_id = room_copy
        request_status, request_data = api.call(
            "POST",
            "/requests",
            body={"copyIds": [room_copy], "mode": "ROOM"},
            token=reader_token,
            key=uuid.uuid4().hex,
        )
        check("R07 reader can request the synthetic ROOM copy", request_status == 201, status=request_status)
        room_request_id = request_data["id"]
        issue_status, issue_data = api.call(
            "POST",
            f"/requests/{urllib.parse.quote(room_request_id)}/issue",
            body={
                "rut": "11111111-1",
                "fingerprint": api.credentials["fingerprint2"],
            },
            token=admin_token,
        )
        check(
            "R07 librarian issues a real ROOM loan with TEST identity",
            issue_status == 200
            and issue_data.get("mode") == "ROOM"
            and issue_data.get("state") == "ACTIVE",
            status=issue_status,
        )
        room_loan_issued = issue_status == 200
        room_detail_status, room_detail = api.call(
            "GET", f"/catalog/{urllib.parse.quote(room_document_id)}"
        )
        check(
            "R07 ROOM issue persists inRoom and availability counts",
            room_detail_status == 200
            and room_detail.get("total") == 1
            and room_detail.get("available") == 0
            and room_detail.get("inRoom") == 1
            and room_detail.get("copies", [{}])[0].get("state") == "ROOM",
            total=room_detail.get("total"),
            available=room_detail.get("available"),
            in_room=room_detail.get("inRoom"),
        )
        query = urllib.parse.urlencode(
            {
                "title": r07_title,
                "author": "Autor sintético",
                "type": "BOOK",
                "publisher": "Editorial TEST",
                "availability": "IN_ROOM",
                "subcategory": "Pruebas sintéticas",
            }
        )
        filtered_status, filtered = api.call("GET", f"/catalog?{query}")
        check(
            "R07 combined filters identify exactly the ROOM fixture",
            filtered_status == 200
            and filtered.get("total") == 1
            and len(filtered.get("items", [])) == 1
            and filtered["items"][0].get("id") == room_document_id,
            status=filtered_status,
            total=filtered.get("total"),
            returned=len(filtered.get("items", [])),
        )
        individual_filters = [
            ("q", {"q": r07_title}, 1),
            ("title", {"title": r07_title}, 1),
            ("author", {"author": "Autor sintético"}, 1),
            ("type", {"type": "BOOK"}, 1),
            ("publisher", {"publisher": "Editorial TEST"}, 1),
            ("subcategory", {"subcategory": "Pruebas sintéticas"}, 1),
            ("availability IN_ROOM", {"availability": "IN_ROOM"}, 1),
            ("availability UNAVAILABLE", {"availability": "UNAVAILABLE"}, 1),
            ("availability AVAILABLE", {"availability": "AVAILABLE"}, 0),
        ]
        for filter_name, filter_params, expected_total in individual_filters:
            scoped_params = (
                filter_params
                if "q" in filter_params
                else {"q": r07_title, **filter_params}
            )
            filter_query = urllib.parse.urlencode(scoped_params)
            filter_status, filter_result = api.call(
                "GET", f"/catalog?{filter_query}"
            )
            filter_items = filter_result.get("items", [])
            fixture_matches = (
                expected_total == 0
                and filter_result.get("total") == 0
                and not filter_items
            ) or (
                expected_total == 1
                and filter_result.get("total") == 1
                and len(filter_items) == 1
                and filter_items[0].get("id") == room_document_id
            )
            check(
                f"R07 individual {filter_name} filter returns expected fixture set",
                filter_status == 200 and fixture_matches,
                status=filter_status,
                total=filter_result.get("total"),
                returned=len(filter_items),
            )

        page.get_by_role("button", name="Colección", exact=True).click()
        expect(page.get_by_role("heading", name="Colecciones", exact=True)).to_be_visible()
        filter_form = page.get_by_role("form", name="Filtros de la colección")
        filter_form.get_by_label("Título", exact=True).fill(r07_title)
        filter_form.get_by_label("Autor", exact=True).fill("Autor sintético")
        filter_form.get_by_label("Tipo de documento", exact=True).select_option("BOOK")
        filter_form.get_by_label("Editorial", exact=True).fill("Editorial TEST")
        filter_form.get_by_label("Disponibilidad", exact=True).select_option("IN_ROOM")
        filter_form.get_by_label("Subcategoría", exact=True).fill("Pruebas sintéticas")
        with page.expect_response(
            lambda response: "/api/catalog?" in response.url
            and response.request.method == "GET"
        ) as filter_wait:
            filter_form.get_by_role(
                "button", name="Aplicar filtros", exact=True
            ).click()
        filter_response = filter_wait.value
        check("R07 UI applies combined in-room filters", filter_response.status == 200, status=filter_response.status)
        page.get_by_text("1 documentos encontrados", exact=True).wait_for(timeout=10000)
        room_row = find_collection_row(page, room_document_id, r07_title)
        row_text = room_row.inner_text()
        check(
            "R07 UI displays one copy, zero available and one in-room",
            "1 unid." in row_text
            and "0 libres · 1 en sala" in row_text
            and "No disponible" in row_text,
        )

        page_size = 10
        first_status, first_page = api.call(
            "GET", f"/catalog?page=0&size={page_size}"
        )
        second_status, second_page = api.call(
            "GET", f"/catalog?page=1&size={page_size}"
        )
        first_ids = {item.get("id") for item in first_page.get("items", [])}
        second_ids = {item.get("id") for item in second_page.get("items", [])}
        check(
            "R07 catalogue pagination has disjoint pages and stable page size",
            first_status == second_status == 200
            and first_page.get("total", 0) > page_size
            and len(first_page.get("items", [])) == page_size
            and bool(second_ids)
            and not (first_ids & second_ids),
            total=first_page.get("total"),
            first_page_count=len(first_ids),
            second_page_count=len(second_ids),
        )
        check("No uncaught JavaScript errors", not js_errors, count=len(js_errors))
        keep_room_fixture = True
        evidence["passed"] = True
        evidence["counts"] = {
            "synthetic_document_archived": 1,
            "synthetic_room_loan_left_in_candidate_h2": 1,
            "catalogue_page_size": page_size,
        }
    except Exception as failure:
        evidence["passed"] = False
        evidence["failed_stage"] = stage
        evidence["failure_type"] = type(failure).__name__
        frames = [
            frame
            for frame in traceback.extract_tb(failure.__traceback__)
            if Path(frame.filename).resolve() == Path(__file__).resolve()
        ]
        if frames:
            frame = frames[-1]
            evidence["failure_location"] = {
                "file": Path(frame.filename).name,
                "function": frame.name,
                "line": frame.lineno,
            }
        if page:
            try:
                page_closed = page.is_closed()
                if page_closed:
                    evidence["failure_ui_state"] = {
                        "page_closed": True,
                        "route": "unavailable",
                    }
                else:
                    current_url = urllib.parse.urlsplit(page.url)
                    current_route = current_url.fragment.split("/")[0]
                    safe_route = (
                        current_route
                        if current_route
                        in {"home", "menu", "collections", "add", "edit"}
                        else "other"
                    )
                    evidence["failure_ui_state"] = {
                        "page_closed": False,
                        "route": safe_route,
                        "document_form_count": page.locator(
                            "form.document-form"
                        ).count(),
                    }
            except Exception as diagnostic_error:
                evidence["failure_ui_state"] = {
                    "available": False,
                    "failure_type": type(diagnostic_error).__name__,
                }
    finally:
        cleanup: dict[str, object] = {}
        if pending_request_id and reader_token:
            try:
                status, _ = api.call(
                    "DELETE",
                    f"/requests/{urllib.parse.quote(pending_request_id)}",
                    token=reader_token,
                )
                cleanup["cancelled_pending_request"] = status == 200
            except Exception as error:
                cleanup["cancelled_pending_request"] = False
                cleanup["pending_request_cleanup_error"] = type(error).__name__
        if inventory_document_id and admin_token:
            try:
                status, current = api.call(
                    "GET", f"/catalog/{urllib.parse.quote(inventory_document_id)}"
                )
                safe_to_archive = status == 200 and all(
                    row.get("state") in {"AVAILABLE", "RETIRED"}
                    for row in current.get("copies", [])
                )
                if safe_to_archive:
                    archive_status, _ = api.call(
                        "DELETE",
                        f"/documents/{urllib.parse.quote(inventory_document_id)}",
                        token=admin_token,
                    )
                    cleanup["archived_partial_r02_fixture"] = archive_status == 200
                else:
                    cleanup["archived_partial_r02_fixture"] = False
            except Exception as error:
                cleanup["archived_partial_r02_fixture"] = False
                cleanup["r02_document_cleanup_error"] = type(error).__name__
        if room_request_id and reader_token and not room_loan_issued:
            try:
                status, _ = api.call(
                    "DELETE",
                    f"/requests/{urllib.parse.quote(room_request_id)}",
                    token=reader_token,
                )
                cleanup["cancelled_partial_room_request"] = status == 200
            except Exception as error:
                cleanup["cancelled_partial_room_request"] = False
                cleanup["room_request_cleanup_error"] = type(error).__name__
        if room_loan_issued and room_copy_id and admin_token and not keep_room_fixture:
            try:
                status, _ = api.call(
                    "POST",
                    "/returns",
                    body={"copyId": room_copy_id},
                    token=admin_token,
                    key=uuid.uuid4().hex,
                )
                cleanup["returned_partial_room_loan"] = status == 200
            except Exception as error:
                cleanup["returned_partial_room_loan"] = False
                cleanup["room_loan_cleanup_error"] = type(error).__name__
        if room_document_id and admin_token and not keep_room_fixture:
            cleanup["partial_room_document_retained_in_candidate"] = True
        for token in (admin_token, reader_token):
            if token:
                try:
                    api.call(
                        "POST",
                        "/auth/logout",
                        body={"token": token},
                        token=token,
                    )
                except Exception:
                    pass
        if page:
            try:
                signout = page.locator(".auth-button")
                if signout.count() and signout.inner_text().strip().lower().startswith(
                    "cerrar"
                ):
                    signout.click(timeout=1000)
            except Exception:
                pass
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        if playwright:
            playwright.stop()
        evidence["cleanup"] = cleanup
        evidence["http"] = api.events
        evidence["recorded_at_end_utc"] = datetime.now(timezone.utc).isoformat()
        (args.output / "inventory-catalogue.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        )

    if evidence.get("passed"):
        print(
            "PASS: R02/R07 synthetic UI/API checks; "
            f"{len(checks)} checks, evidence at {args.output}"
        )
        return 0
    print(
        "FAIL: R02/R07 run recorded; "
        f"stage={evidence.get('failed_stage')} "
        f"type={evidence.get('failure_type')} "
        f"evidence={args.output}"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
