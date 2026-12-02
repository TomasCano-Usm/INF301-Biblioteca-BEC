#!/usr/bin/env python3
"""Smoke E2E de solo lectura para el catálogo público React → Gateway → Inventory."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


VIEWPORTS = (
    (1440, 900, "desktop"),
    (390, 844, "mobile"),
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="https://localhost:5173")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run-id", default="RUN-E3-P01-01")
    parser.add_argument("--version", default="5e86d46 + árbol de trabajo sin congelar")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    result: dict[str, object] = {
        "run_id": args.run_id,
        "test_id": "P01-A",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": args.version,
        "url_origin": urlsplit(args.url)._replace(path="", query="", fragment="").geturl(),
        "browser": "Chromium headless / Playwright",
        "emulated_viewports": [],
        "api_responses": [],
        "javascript_errors": [],
        "checks": [],
        "passed": False,
    }
    failures: list[str] = []

    def check(name: str, passed: bool, observed: object = None) -> None:
        result["checks"].append(
            {"name": name, "passed": passed, "observed": observed}
        )
        if not passed:
            failures.append(name)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for width, height, label in VIEWPORTS:
                api_items: list[dict[str, object]] = []
                context = browser.new_context(
                    ignore_https_errors=True,
                    viewport={"width": width, "height": height},
                )
                page = context.new_page()
                page.on(
                    "pageerror",
                    lambda error: result["javascript_errors"].append(str(error)),
                )

                def record_response(response) -> None:
                    if "/api/" not in response.url:
                        return
                    path = response.url.split("/api/", 1)[1].split("?", 1)[0]
                    entry = {
                        "method": response.request.method,
                        "path": "/api/" + path,
                        "status": response.status,
                        "x_correlation_id": response.headers.get(
                            "x-correlation-id"
                        ),
                    }
                    result["api_responses"].append(entry)
                    if path == "catalog" and response.status == 200:
                        try:
                            payload = response.json()
                            api_items[:] = payload.get("items", [])
                            entry["returned_items"] = len(api_items)
                            entry["total"] = payload.get("total")
                        except Exception:
                            failures.append("No se pudo decodificar la respuesta de catálogo")

                page.on("response", record_response)
                try:
                    response = page.goto(args.url, wait_until="networkidle", timeout=30000)
                    check(
                        f"{label}:documento HTTP 200",
                        response is not None and response.status == 200,
                        response.status if response is not None else None,
                    )
                    page.locator("article.book-card").first.wait_for(timeout=15000)
                    displayed_titles = [
                        title.strip()
                        for title in page.locator("article.book-card h2").all_text_contents()
                    ]
                    check(
                        f"{label}:catálogo real con al menos un resultado",
                        bool(displayed_titles) and bool(api_items),
                        {"visible": len(displayed_titles), "api_items": len(api_items)},
                    )
                    api_titles = {
                        str(item.get("title", "")).strip() for item in api_items
                    }
                    titles_match = bool(displayed_titles) and all(
                        title in api_titles for title in displayed_titles
                    )
                    check(
                        f"{label}:títulos de interfaz presentes en respuesta de API",
                        titles_match,
                        {"visible_titles": displayed_titles},
                    )
                    no_overflow = page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    )
                    check(
                        f"{label}:sin desbordamiento horizontal",
                        no_overflow,
                        {
                            "viewport_width": width,
                            "document_width": page.evaluate(
                                "document.documentElement.scrollWidth"
                            ),
                        },
                    )
                    screenshot = f"{args.run_id}-catalog-{width}x{height}.png"
                    page.screenshot(
                        path=str(args.output / screenshot),
                        full_page=True,
                        animations="disabled",
                    )
                    result["emulated_viewports"].append(
                        {
                            "label": label,
                            "width": width,
                            "height": height,
                            "screenshot": screenshot,
                        }
                    )
                    if label == "desktop":
                        limits = page.evaluate(
                            """async () => {
                              const accepted = await fetch('/api/catalog?size=20');
                              const acceptedPayload = await accepted.json();
                              const rejected = await fetch('/api/catalog?size=21');
                              const rejectedPayload = await rejected.json();
                              return {
                                size20: {
                                  status: accepted.status,
                                  returned_items: acceptedPayload.items?.length,
                                  total: acceptedPayload.total,
                                  x_correlation_id: accepted.headers.get('x-correlation-id')
                                },
                                size21: {
                                  status: rejected.status,
                                  error_code: rejectedPayload.error?.code,
                                  x_correlation_id: rejected.headers.get('x-correlation-id')
                                }
                              };
                            }"""
                        )
                        check(
                            "P01-L: size=20 aceptado y size=21 rechazado",
                            limits["size20"]["status"] == 200
                            and limits["size20"]["returned_items"] <= 20
                            and limits["size21"]["status"] == 400
                            and limits["size21"]["error_code"] == "PAGINATION",
                            limits,
                        )
                except Exception as error:
                    failures.append(f"{label}: {type(error).__name__}: {error}")
                finally:
                    context.close()
            check(
                "sin errores JavaScript",
                not result["javascript_errors"],
                len(result["javascript_errors"]),
            )
            catalog_success = any(
                item["path"] == "/api/catalog"
                and item["method"] == "GET"
                and 200 <= item["status"] < 300
                for item in result["api_responses"]
            )
            check("GET /api/catalog exitoso desde React", catalog_success)
        finally:
            browser.close()

    result["failures"] = failures
    result["passed"] = not failures and all(
        item["passed"] for item in result["checks"]
    )
    report = args.output / f"{args.run_id}.json"
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "run_id": args.run_id,
                "passed": result["passed"],
                "checks": result["checks"],
                "report": str(report),
            },
            ensure_ascii=False,
        )
    )
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
