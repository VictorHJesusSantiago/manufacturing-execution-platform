"""Dependency-free WSGI API, static UI delivery and request authorization."""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote
from wsgiref.util import FileWrapper

from .database import Database
from .dispatch import DispatchService
from .material_quality import MaterialQualityService
from .inventory_control import InventoryControlService
from .oee import OeeService
from .security import SessionManager, require_role
from .seed import seed_database
from .service import ManufacturingService
from .scrap import ScrapService
from .shift_handover import ShiftHandoverService
from .spc import SpcService
from .simulator import simulator_policy
from .suppliers import SupplierService
from .traceability import TraceabilityService
from .validation import DomainError, Unauthorized, validate_bearer


LOG = logging.getLogger("manufacturing_execution_platform")
MAX_BODY_BYTES = 64 * 1024
STATIC_ROOT = Path(__file__).resolve().parent / "web"


RESOURCE_PERMISSIONS = {
    "products": "catalog.read", "stations": "catalog.read", "operators": "catalog.read",
    "shifts": "schedule.read", "materials": "catalog.read", "instructions": "catalog.read",
    "bom": "catalog.read", "routing": "catalog.read", "schedules": "schedule.read",
    "orders": "order.read", "lots": "quality.read", "serials": "traceability.read",
    "inspections": "quality.read", "nonconformities": "quality.read", "capa": "quality.read",
    "calibrations": "calibration.manage", "maintenance": "maintenance.read",
    "engineering": "engineering.read", "telemetry": "oee.read", "downtime": "oee.read",
    "audit": "audit.read", "state_transitions": "audit.read", "machine_transitions": "audit.read",
    "material_quality": "quality.read",
    "suppliers": "supplier.read",
    "inventory": "inventory.read", "cycle_counts": "inventory.read",
    "inventory_movements": "inventory.read",
}


class ManufacturingApplication:
    """Compose persistence, domain services and HTTP handlers for one local cell."""

    def __init__(self, database_path: str | Path | None = None, seed: bool = True):
        path = database_path or os.environ.get("MES_DATABASE", "data/manufacturing-execution.sqlite3")
        self.database = Database(path)
        self.database.initialize()
        self.seed_report = seed_database(self.database) if seed else {"seeded": False}
        self.sessions = SessionManager(self.database)
        self.service = ManufacturingService(self.database)
        self.traceability = TraceabilityService(self.database)
        self.oee = OeeService(self.database)
        self.dispatch = DispatchService(self.database)
        self.material_quality = MaterialQualityService(self.database)
        self.suppliers = SupplierService(self.database)
        self.inventory = InventoryControlService(self.database)
        self.scrap = ScrapService(self.database)
        self.handovers = ShiftHandoverService(self.database)
        self.spc = SpcService(self.database)

    def __call__(self, environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
        """Handle a WSGI request and convert all expected errors to JSON responses."""
        method = str(environ.get("REQUEST_METHOD", "GET")).upper()
        path = str(environ.get("PATH_INFO", "/"))
        query = parse_qs(str(environ.get("QUERY_STRING", "")), keep_blank_values=False)
        try:
            if path == "/" and method == "GET":
                return self._static("index.html", start_response, "text/html; charset=utf-8")
            if path in {"/app.js", "/styles.css"} and method == "GET":
                name = path.removeprefix("/")
                content_type = "text/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8"
                return self._static(name, start_response, content_type)
            payload = self._read_json(environ) if method in {"POST", "PUT", "PATCH"} else {}
            response = self._dispatch(method, path, query, payload, environ)
            return self._json_response(start_response, 200 if method == "GET" else 200, response)
        except DomainError as error:
            return self._json_response(start_response, error.status, {
                "error": {"code": error.code, "message": error.message},
            })
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self._json_response(start_response, 400, {
                "error": {"code": "invalid_json", "message": "Request body must contain valid UTF-8 JSON"},
            })
        except Exception:
            LOG.exception("Unhandled request failure method=%s path=%s", method, path)
            return self._json_response(start_response, 500, {
                "error": {"code": "internal_error", "message": "The request could not be completed"},
            })

    def _dispatch(
        self, method: str, path: str, query: dict[str, list[str]],
        payload: dict[str, Any], environ: dict[str, Any],
    ) -> dict[str, Any] | list[dict[str, Any]]:
        """Match fixed API resources and explicit action routes."""
        if path == "/api/health" and method == "GET":
            return {"status": "healthy", "database": "ready", "mode": "SIMULATION_ONLY",
                    "seed": self.seed_report, "policy": simulator_policy(),
                    "persistence": self.database.integrity_report()}
        if path == "/api/auth/login" and method == "POST":
            self._same_origin(environ)
            result = self.sessions.sign_in(str(payload.get("username", "")), str(payload.get("password", "")))
            return result
        if path.startswith("/api/"):
            user, token = self._authenticated_user(environ)
            username = str(user["username"])
            if path == "/api/auth/me" and method == "GET":
                return user
            if path == "/api/auth/logout" and method == "POST":
                self.sessions.sign_out(token, username)
                return {"signed_out": True}
            if path == "/api/dashboard" and method == "GET":
                require_role(user, "catalog.read")
                return {"metrics": self.oee.summary(), "orders": self.service.list_resource("orders")[:8]}
            if path == "/api/dispatch" and method == "GET":
                require_role(user, "schedule.read")
                return self.dispatch.list_assignments(self._first(query, "work_date"))
            if path == "/api/material-quality" and method == "GET":
                require_role(user, "quality.read")
                return self.material_quality.list_lots(self._first(query, "quality_status"))
            if path == "/api/suppliers" and method == "GET":
                require_role(user, "supplier.read")
                return self.suppliers.list_suppliers()
            if path == "/api/suppliers" and method == "POST":
                require_role(user, "supplier.manage")
                return self.suppliers.register(payload, username)
            if path == "/api/inventory" and method == "GET":
                require_role(user, "inventory.read")
                return self.inventory.list_inventory()
            if path == "/api/scrap-requests" and method == "GET":
                require_role(user, "inventory.read")
                return self.scrap.list_requests(self._first(query, "state"))
            if path == "/api/scrap-summary" and method == "GET":
                require_role(user, "inventory.read")
                return self.scrap.summary()
            if path == "/api/spc/characteristics" and method == "GET":
                require_role(user, "quality.read")
                return self.spc.characteristics(self._first(query, "product_code"), self._first(query, "revision"))
            if path == "/api/spc/chart" and method == "GET":
                require_role(user, "quality.read")
                return self.spc.chart(
                    self._first(query, "product_code"), self._first(query, "revision"),
                    self._first(query, "characteristic"), self._first(query, "phase") or "FINAL",
                    self._first(query, "limit") or 200,
                )
            if path == "/api/shift-handovers" and method == "GET":
                require_role(user, "schedule.read")
                return self.handovers.list_handovers(self._first(query, "state"))
            if path == "/api/shift-handovers" and method == "POST":
                require_role(user, "schedule.manage")
                return self.handovers.create(payload, username)
            handover = re.fullmatch(r"/api/shift-handovers/([^/]+)(?:/(items|publish|acknowledge))?", path)
            if handover:
                handover_code, action = unquote(handover.group(1)), handover.group(2)
                if method == "GET" and action is None:
                    require_role(user, "schedule.read")
                    return self.handovers.get(handover_code)
                if method == "POST" and action == "items":
                    require_role(user, "schedule.manage")
                    return self.handovers.add_item(handover_code, payload, username)
                if method == "POST" and action == "publish":
                    require_role(user, "schedule.manage")
                    return self.handovers.publish(handover_code, username)
                if method == "POST" and action == "acknowledge":
                    require_role(user, "production.execute")
                    return self.handovers.acknowledge(handover_code, payload, username)
            handover_resolution = re.fullmatch(r"/api/shift-handovers/([^/]+)/items/([^/]+)/resolve", path)
            if handover_resolution and method == "POST":
                require_role(user, "production.execute")
                return self.handovers.resolve_item(
                    unquote(handover_resolution.group(1)), unquote(handover_resolution.group(2)), payload, username,
                )
            scrap_request = re.fullmatch(r"/api/material-lots/([^/]+)/scrap-requests", path)
            if scrap_request and method == "POST":
                require_role(user, "inventory.manage")
                return self.scrap.request(unquote(scrap_request.group(1)), payload, username)
            scrap_decision = re.fullmatch(r"/api/scrap-requests/([^/]+)/decision", path)
            if scrap_decision and method == "POST":
                require_role(user, "material.inspect")
                return self.scrap.decide(unquote(scrap_decision.group(1)), payload, username)
            if path == "/api/inventory-movements" and method == "GET":
                require_role(user, "inventory.read")
                return self.inventory.list_movements(self._first(query, "lot_code"))
            if path == "/api/cycle-counts" and method == "GET":
                require_role(user, "inventory.read")
                return self.inventory.list_cycle_counts(self._first(query, "state"))
            if path == "/api/inventory/cycle-counts" and method == "POST":
                require_role(user, "inventory.manage")
                return self.inventory.open_cycle_count(str(payload.get("lot_code", "")), username)
            count_reconciliation = re.fullmatch(
                r"/api/inventory/cycle-counts/([^/]+)/reconcile", path,
            )
            if count_reconciliation and method == "POST":
                require_role(user, "inventory.manage")
                return self.inventory.reconcile_cycle_count(
                    unquote(count_reconciliation.group(1)), payload, username,
                )
            count_cancellation = re.fullmatch(r"/api/inventory/cycle-counts/([^/]+)/cancel", path)
            if count_cancellation and method == "POST":
                require_role(user, "inventory.manage")
                return self.inventory.cancel_cycle_count(
                    unquote(count_cancellation.group(1)), payload.get("reason"), username,
                )
            if path == "/api/dispatch/assignments" and method == "POST":
                require_role(user, "schedule.manage")
                return self.dispatch.create(payload, username)
            if path == "/api/material-receipts" and method == "POST":
                require_role(user, "inventory.receive")
                return self.material_quality.receive(payload, username)
            material_inspection = re.fullmatch(r"/api/material-lots/([^/]+)/inspections", path)
            if material_inspection:
                lot_code = unquote(material_inspection.group(1))
                if method == "POST":
                    require_role(user, "material.inspect")
                    return self.material_quality.inspect(lot_code, payload, username)
                if method == "GET":
                    require_role(user, "quality.read")
                    return self.material_quality.history(lot_code)
            material_move = re.fullmatch(r"/api/material-lots/([^/]+)/moves", path)
            if material_move and method == "POST":
                require_role(user, "inventory.manage")
                return self.inventory.move_lot(unquote(material_move.group(1)), payload, username)
            supplier_action = re.fullmatch(
                r"/api/suppliers/([^/]+)/(qualifications|suspend|scorecard)", path,
            )
            if supplier_action:
                supplier_code = unquote(supplier_action.group(1))
                action = supplier_action.group(2)
                if action == "qualifications" and method == "POST":
                    require_role(user, "supplier.qualify")
                    return self.suppliers.assess(supplier_code, payload, username)
                if action == "qualifications" and method == "GET":
                    require_role(user, "supplier.read")
                    return self.suppliers.history(supplier_code)
                if action == "suspend" and method == "POST":
                    require_role(user, "supplier.manage")
                    return self.suppliers.suspend(supplier_code, str(payload.get("reason", "")), username)
                if action == "scorecard" and method == "GET":
                    require_role(user, "supplier.read")
                    return self.suppliers.scorecard(supplier_code)
            dispatch_action = re.fullmatch(
                r"/api/dispatch/assignments/([^/]+)/(release|cancel)", path,
            )
            if dispatch_action and method == "POST":
                require_role(user, "schedule.manage")
                assignment_id, action = unquote(dispatch_action.group(1)), dispatch_action.group(2)
                if action == "release":
                    return self.dispatch.release(assignment_id, username)
                return self.dispatch.cancel(
                    assignment_id, username, str(payload.get("reason", "")),
                )
            if path == "/api/connectors" and method == "GET":
                require_role(user, "maintenance.read")
                return {"telemetry": self._telemetry_health(), "maintenance": {
                    "name": "Local maintenance ticket bridge", "state": "READY",
                    "source": "synthetic telemetry threshold events", "external_calls": False}}
            if path == "/api/system/policy" and method == "GET":
                require_role(user, "audit.read")
                return simulator_policy()
            if path == "/api/demo/run" and method == "POST":
                require_role(user, "demo.run")
                return self.service.run_demo(username)
            if path == "/api/orders" and method == "GET":
                require_role(user, "order.read")
                return self.service.list_resource("orders")
            if path == "/api/orders" and method == "POST":
                require_role(user, "order.manage")
                return self.service.create_order(payload, username)
            next_instruction = re.fullmatch(r"/api/orders/([^/]+)/next-instruction", path)
            if next_instruction and method == "GET":
                require_role(user, "order.read")
                return self.service.instructions.next_for_order(unquote(next_instruction.group(1)))
            acknowledge_instruction = re.fullmatch(
                r"/api/orders/([^/]+)/instruction-acknowledgements", path,
            )
            if acknowledge_instruction and method == "POST":
                require_role(user, "production.execute")
                return self.service.instructions.acknowledge(
                    unquote(acknowledge_instruction.group(1)), payload, username,
                )
            detail = re.fullmatch(r"/api/orders/([^/]+)", path)
            if detail and method == "GET":
                require_role(user, "order.read")
                return self.service.order_detail(unquote(detail.group(1)))
            order_action = re.fullmatch(r"/api/orders/([^/]+)/(release|consume|simulate-next|downtime|inspections|release-lot)", path)
            if order_action:
                order_id, action = unquote(order_action.group(1)), order_action.group(2)
                if method == "POST" and action == "release":
                    require_role(user, "order.manage")
                    return self.service.release_order(order_id, username)
                if method == "POST" and action == "consume":
                    require_role(user, "production.execute")
                    return self.service.consume_materials(order_id, username)
                if method == "POST" and action == "simulate-next":
                    require_role(user, "machine.simulate")
                    return self.service.simulate_next_operation(order_id, username)
                if method == "POST" and action == "downtime":
                    require_role(user, "downtime.record")
                    return self.service.record_downtime(order_id, payload, username)
                if method == "POST" and action == "inspections":
                    require_role(user, "quality.inspect")
                    return self.service.record_inspection(order_id, payload, str(user["id"]), username)
                if method == "POST" and action == "release-lot":
                    require_role(user, "quality.release")
                    return self.service.release_lot(order_id, username)
            nc_capa = re.fullmatch(r"/api/nonconformities/([^/]+)/capa", path)
            if nc_capa and method == "POST":
                require_role(user, "capa.manage")
                return self.service.create_capa(unquote(nc_capa.group(1)), payload, username)
            capa_verify = re.fullmatch(r"/api/capa/([^/]+)/verify", path)
            if capa_verify and method == "POST":
                require_role(user, "capa.manage")
                return self.service.verify_capa(unquote(capa_verify.group(1)), str(payload.get("evidence", "")), username)
            if path == "/api/engineering-changes" and method == "POST":
                require_role(user, "engineering.manage")
                return self.service.create_engineering_change(payload, username)
            eco_action = re.fullmatch(r"/api/engineering-changes/([^/]+)/(approve|release)", path)
            if eco_action and method == "POST":
                require_role(user, "engineering.manage")
                change_id = unquote(eco_action.group(1))
                return (self.service.approve_engineering_change(change_id, username)
                        if eco_action.group(2) == "approve"
                        else self.service.release_engineering_change(change_id, username))
            calibration_action = re.fullmatch(r"/api/calibrations/([^/]+)/complete", path)
            if calibration_action and method == "POST":
                require_role(user, "calibration.manage")
                return self.service.complete_calibration(unquote(calibration_action.group(1)), payload, username)
            maintenance_action = re.fullmatch(r"/api/maintenance/([^/]+)/complete", path)
            if maintenance_action and method == "POST":
                require_role(user, "maintenance.manage")
                return self.service.complete_maintenance(unquote(maintenance_action.group(1)), str(payload.get("resolution", "")), username)
            trace_serial = re.fullmatch(r"/api/traceability/(?:serial/)?([^/]+)", path)
            if trace_serial and method == "GET":
                require_role(user, "traceability.read")
                return self.traceability.by_serial(unquote(trace_serial.group(1)))
            trace_order = re.fullmatch(r"/api/traceability/order/([^/]+)", path)
            if trace_order and method == "GET":
                require_role(user, "traceability.read")
                return self.traceability.by_order(unquote(trace_order.group(1)))
            trace_material = re.fullmatch(r"/api/traceability/material/([^/]+)", path)
            if trace_material and method == "GET":
                require_role(user, "traceability.read")
                return self.traceability.material_lot_history(unquote(trace_material.group(1)))
            if path == "/api/oee" and method == "GET":
                require_role(user, "oee.read")
                order_code = self._first(query, "order_code")
                if order_code:
                    record = next((row for row in self.service.list_resource("orders") if row["order_code"] == order_code), None)
                    if record is None:
                        from .validation import NotFound

                        raise NotFound("Work order was not found")
                    return self.oee.for_order(record["id"])
                return self.oee.summary()
            collection = re.fullmatch(r"/api/([a-z-]+)", path)
            if collection and method == "GET":
                resource = collection.group(1).replace("-", "_")
                if resource not in RESOURCE_PERMISSIONS:
                    from .validation import NotFound

                    raise NotFound("API collection was not found")
                require_role(user, RESOURCE_PERMISSIONS[resource])
                return self.service.list_resource(resource)
        from .validation import NotFound

        raise NotFound("Route was not found")

    def _authenticated_user(self, environ: dict[str, Any]) -> tuple[dict[str, Any], str]:
        """Resolve Authorization header and fail closed for unknown sessions."""
        token = validate_bearer(environ.get("HTTP_AUTHORIZATION"))
        return self.sessions.resolve(token), token

    @staticmethod
    def _same_origin(environ: dict[str, Any]) -> None:
        """Reject cross-site login posts; browser UI is served from this origin."""
        origin = environ.get("HTTP_ORIGIN")
        if not origin:
            return
        host = environ.get("HTTP_HOST", "127.0.0.1")
        scheme = environ.get("wsgi.url_scheme", "http")
        if origin not in {f"{scheme}://{host}", f"http://{host}", f"https://{host}"}:
            from .validation import Forbidden

            raise Forbidden("Cross-origin authentication is disabled")

    @staticmethod
    def _first(query: dict[str, list[str]], key: str) -> str | None:
        """Read one optional query argument without accepting repeated ambiguity."""
        values = query.get(key, [])
        if len(values) > 1:
            raise DomainError(f"Query parameter {key} may appear only once")
        return values[0] if values else None

    @staticmethod
    def _read_json(environ: dict[str, Any]) -> dict[str, Any]:
        """Bound JSON request allocation and reject arrays or primitive payloads."""
        content_type = str(environ.get("CONTENT_TYPE", "")).split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise DomainError("Content-Type must be application/json", 415, "unsupported_media_type")
        raw_length = environ.get("CONTENT_LENGTH", "0")
        try:
            length = int(raw_length or "0")
        except ValueError:
            raise DomainError("Content-Length is invalid") from None
        if length < 0 or length > MAX_BODY_BYTES:
            raise DomainError("Request body exceeds 64 KiB", 413, "payload_too_large")
        stream = environ.get("wsgi.input")
        raw = stream.read(length) if stream is not None and length else b"{}"
        if len(raw) != length:
            raise DomainError("Content-Length does not match the request body")
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise DomainError("JSON request body must be an object")
        return parsed

    @staticmethod
    def _json_response(start_response: Callable[..., Any], status: int, payload: Any) -> list[bytes]:
        """Serialize a response and apply browser, MIME and cache safety headers."""
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        phrase = {
            200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden",
            404: "Not Found", 409: "Conflict", 413: "Payload Too Large", 415: "Unsupported Media Type",
            500: "Internal Server Error",
        }.get(status, "Error")
        start_response(f"{status} {phrase}", [
            ("Content-Type", "application/json; charset=utf-8"), ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
        ])
        return [body]

    @staticmethod
    def _static(filename: str, start_response: Callable[..., Any], content_type: str) -> list[bytes]:
        """Serve only three named first-party assets from the fixed web directory."""
        path = (STATIC_ROOT / filename).resolve()
        if path.parent != STATIC_ROOT.resolve() or not path.is_file():
            raise FileNotFoundError(filename)
        body = path.read_bytes()
        start_response("200 OK", [
            ("Content-Type", content_type), ("Content-Length", str(len(body))),
            ("Cache-Control", "no-cache"), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", "default-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'"),
        ])
        return [body]

    def _telemetry_health(self) -> dict[str, Any]:
        """Return connector metadata without touching a physical device."""
        from .simulator import TelemetryConnector

        return TelemetryConnector.health()


def create_application(database_path: str | Path | None = None, seed: bool = True) -> ManufacturingApplication:
    """Build the WSGI application entry point used by tests and the local server."""
    return ManufacturingApplication(database_path, seed)

