"""Incoming material receipt, quarantine and inspection disposition workflow."""

from __future__ import annotations

import json
import secrets
from datetime import date
from typing import Any

from .database import Database, rows_dict
from .suppliers import SupplierService
from .validation import Conflict, DomainError, NotFound, code, number, optional_text, parse_date, text, utc_now, validate_measurement


MATERIAL_STATES = {"QUARANTINE", "HOLD", "RELEASED"}


class MaterialQualityService:
    """Own incoming-lot evidence and prevent uninspected inventory consumption."""

    def __init__(self, database: Database):
        self.database = database

    def receive(self, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Register a receipt as quarantined until an authorized inspection passes."""
        lot_code = code(payload.get("lot_code"), "lot_code")
        item_code = code(payload.get("item_code"), "item_code")
        supplier_code = code(payload.get("supplier_code"), "supplier_code")
        supplier_lot = text(payload.get("supplier_lot"), "supplier_lot", 100)
        quantity = number(payload.get("quantity"), "quantity", 0.000001, 1_000_000_000)
        location = text(payload.get("location"), "location", 80)
        expiry_value = payload.get("expiry_at")
        expiry_at = parse_date(expiry_value, "expiry_at") if expiry_value else None
        today = date.today().isoformat()
        if expiry_at and expiry_at < today:
            raise DomainError("expiry_at cannot be earlier than the receipt date")
        identity = secrets.token_hex(16)
        stamp = utc_now()
        with self.database.transaction() as connection:
            definitions = connection.execute(
                "SELECT DISTINCT b.item_name,b.unit FROM bom_items b "
                "JOIN engineering_revisions r ON r.product_id=b.product_id "
                "AND r.revision=b.revision AND r.status='RELEASED' "
                "WHERE b.item_code=? ORDER BY b.item_name,b.unit",
                (item_code,),
            ).fetchall()
            if not definitions:
                raise NotFound("Material is not used by a released product revision")
            if len(definitions) != 1:
                raise Conflict("Released revisions define this item with inconsistent names or units")
            supplier_id = SupplierService.require_qualified_for_item(
                connection, supplier_code, item_code,
            )
            existing = connection.execute(
                "SELECT id FROM material_lots WHERE lot_code=?", (lot_code,),
            ).fetchone()
            if existing:
                raise Conflict("Material lot code already exists")
            item_name, unit = str(definitions[0]["item_name"]), str(definitions[0]["unit"])
            connection.execute(
                "INSERT INTO material_lots(id,lot_code,item_code,item_name,quantity_received,"
                "quantity_available,unit,supplier_lot,received_at,expiry_at,quality_status,location,supplier_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?, 'QUARANTINE',?,?)",
                (identity, lot_code, item_code, item_name, quantity, quantity, unit,
                 supplier_lot, stamp, expiry_at, location, supplier_id),
            )
            details = {
                "lot_code": lot_code, "item_code": item_code, "item_name": item_name,
                "supplier_code": supplier_code,
                "supplier_lot": supplier_lot, "quantity": quantity, "unit": unit,
                "expiry_at": expiry_at, "location": location, "quality_status": "QUARANTINE",
            }
            self._transition(connection, actor, identity, None, "QUARANTINE", "Receipt awaits incoming inspection")
            self._audit(connection, actor, identity, "material.received", details)
            return {"id": identity, **details, "received_at": stamp}

    def inspect(self, lot_code: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Record a measurement and atomically release or retain its material lot."""
        normalized_lot = code(lot_code, "lot_code")
        measured, lower, upper, characteristic = validate_measurement(
            payload.get("measured_value"), payload.get("lower_limit"),
            payload.get("upper_limit"), payload.get("characteristic"),
        )
        notes = optional_text(payload.get("notes"), "notes", 400)
        passes = lower <= measured <= upper
        if not passes and not notes:
            raise DomainError("A failed incoming inspection requires containment notes")
        with self.database.transaction() as connection:
            material = connection.execute(
                "SELECT * FROM material_lots WHERE lot_code=?", (normalized_lot,),
            ).fetchone()
            if material is None:
                raise NotFound("Material lot was not found")
            previous = str(material["quality_status"])
            if previous not in {"QUARANTINE", "HOLD"}:
                raise Conflict("Only quarantined or held material can receive another inspection")
            if previous == "HOLD" and not notes:
                raise DomainError("A held lot reinspection requires corrective evidence in notes")
            count = int(connection.execute(
                "SELECT COUNT(*) FROM material_quality_records WHERE material_lot_id=?",
                (material["id"],),
            ).fetchone()[0])
            inspection_number = count + 1
            outcome = "PASS" if passes else "FAIL"
            next_state = "RELEASED" if passes else "HOLD"
            identity, stamp = secrets.token_hex(16), utc_now()
            connection.execute(
                "INSERT INTO material_quality_records(id,material_lot_id,inspection_number,"
                "characteristic,measured_value,lower_limit,upper_limit,outcome,notes,inspector,inspected_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (identity, material["id"], inspection_number, characteristic, measured,
                 lower, upper, outcome, notes, actor, stamp),
            )
            connection.execute(
                "UPDATE material_lots SET quality_status=? WHERE id=?",
                (next_state, material["id"]),
            )
            result = {
                "id": identity, "lot_code": normalized_lot, "item_code": material["item_code"],
                "inspection_number": inspection_number, "characteristic": characteristic,
                "measured_value": measured, "lower_limit": lower, "upper_limit": upper,
                "outcome": outcome, "quality_status": next_state, "notes": notes,
                "inspector": actor, "inspected_at": stamp,
            }
            reason = "Incoming inspection passed" if passes else "Incoming inspection failed; lot remains held"
            self._transition(connection, actor, material["id"], previous, next_state, reason)
            self._audit(connection, actor, material["id"], "material.inspected", result)
            return result

    def list_lots(self, quality_status: str | None = None) -> list[dict[str, Any]]:
        """Return inventory genealogy and the newest disposition measurement."""
        if quality_status is not None:
            quality_status = text(quality_status, "quality_status", 30).upper()
            if quality_status not in MATERIAL_STATES:
                raise DomainError("quality_status is not a supported material disposition")
        statement = (
            "SELECT m.id,m.lot_code,m.item_code,m.item_name,m.quantity_received,"
            "m.quantity_available,m.unit,m.supplier_lot,m.received_at,m.expiry_at,"
            "m.quality_status,m.location,s.supplier_code,q.inspection_number,q.characteristic,"
            "q.measured_value,q.lower_limit,q.upper_limit,q.outcome,q.notes,q.inspector,q.inspected_at "
            "FROM material_lots m LEFT JOIN suppliers s ON s.id=m.supplier_id "
            "LEFT JOIN material_quality_records q ON q.id=("
            "SELECT latest.id FROM material_quality_records latest "
            "WHERE latest.material_lot_id=m.id ORDER BY latest.inspection_number DESC LIMIT 1)"
        )
        arguments: tuple[Any, ...] = ()
        if quality_status:
            statement += " WHERE m.quality_status=?"
            arguments = (quality_status,)
        statement += " ORDER BY m.received_at DESC,m.lot_code"
        with self.database.read() as connection:
            records = rows_dict(connection.execute(statement, arguments).fetchall())
        return [self._normalize_record(record) for record in records]

    def history(self, lot_code: str) -> list[dict[str, Any]]:
        """Return immutable incoming-inspection evidence in recorded order."""
        normalized_lot = code(lot_code, "lot_code")
        with self.database.read() as connection:
            material = connection.execute(
                "SELECT id FROM material_lots WHERE lot_code=?", (normalized_lot,),
            ).fetchone()
            if material is None:
                raise NotFound("Material lot was not found")
            history = rows_dict(connection.execute(
                "SELECT inspection_number,characteristic,measured_value,lower_limit,"
                "upper_limit,outcome,notes,inspector,inspected_at "
                "FROM material_quality_records WHERE material_lot_id=? "
                "ORDER BY inspection_number",
                (material["id"],),
            ).fetchall())
        return [self._normalize_record(record) for record in history]

    @staticmethod
    def _normalize_record(record: dict[str, Any]) -> dict[str, Any]:
        """Convert SQLite rows into stable JSON-friendly values."""
        normalized = dict(record)
        if normalized.get("inspection_number") is not None:
            normalized["inspection_number"] = int(normalized["inspection_number"])
        for field in ("quantity_received", "quantity_available", "measured_value", "lower_limit", "upper_limit"):
            if normalized.get(field) is not None:
                normalized[field] = float(normalized[field])
        return normalized

    @staticmethod
    def _transition(
        connection: Any, actor: str, identity: str,
        before: str | None, after: str, reason: str,
    ) -> None:
        """Write a state edge with actor and disposition rationale."""
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (secrets.token_hex(16), "material_lot", identity, before, after, actor, reason, utc_now()),
        )

    @staticmethod
    def _audit(connection: Any, actor: str, identity: str, action: str, details: dict[str, Any]) -> None:
        """Persist a concise audit payload in the same SQLite transaction."""
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (secrets.token_hex(16), actor, action, "material_lot", identity,
             json.dumps(details, sort_keys=True), utc_now()),
        )
