"""Supplier registration, item qualification and performance evidence."""

from __future__ import annotations

import json
import secrets
from datetime import date
from typing import Any

from .database import Database, rows_dict
from .validation import Conflict, DomainError, NotFound, code, optional_text, parse_date, text, utc_now


SUPPLIER_STATES = {"NEW", "QUALIFIED", "REJECTED", "SUSPENDED"}
RISK_LEVELS = {"LOW", "MEDIUM", "HIGH"}


class SupplierService:
    """Manage supplier approvals independently from incoming lot disposition."""

    def __init__(self, database: Database):
        self.database = database

    def register(self, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Create a supplier in NEW state; registration never implies approval."""
        supplier_code = code(payload.get("supplier_code"), "supplier_code")
        name = text(payload.get("name"), "name", 120)
        risk_level = str(payload.get("risk_level", "MEDIUM")).upper()
        if risk_level not in RISK_LEVELS:
            raise DomainError("risk_level must be LOW, MEDIUM or HIGH")
        identity, stamp = secrets.token_hex(16), utc_now()
        with self.database.transaction() as connection:
            existing = connection.execute(
                "SELECT id FROM suppliers WHERE supplier_code=?", (supplier_code,),
            ).fetchone()
            if existing:
                raise Conflict("Supplier code already exists")
            connection.execute(
                "INSERT INTO suppliers(id,supplier_code,name,state,risk_level,created_at) "
                "VALUES(?,?,?,'NEW',?,?)",
                (identity, supplier_code, name, risk_level, stamp),
            )
            details = {
                "supplier_code": supplier_code, "name": name,
                "state": "NEW", "risk_level": risk_level,
            }
            self._transition(connection, identity, actor, None, "NEW", "Supplier registered")
            self._audit(connection, identity, actor, "supplier.registered", details)
        return {"id": identity, **details, "created_at": stamp}

    def assess(self, supplier_code: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Record an immutable item-scoped approval, rejection or renewal."""
        normalized_code = code(supplier_code, "supplier_code")
        decision = str(payload.get("decision", "")).upper()
        if decision not in {"APPROVED", "REJECTED"}:
            raise DomainError("decision must be APPROVED or REJECTED")
        valid_until = parse_date(payload.get("valid_until"), "valid_until")
        if valid_until < date.today().isoformat():
            raise DomainError("valid_until cannot be earlier than today")
        evidence = text(payload.get("evidence"), "evidence", 600)
        item_codes = self._item_codes(payload.get("item_codes", []), required=decision == "APPROVED")
        identity, stamp = secrets.token_hex(16), utc_now()
        with self.database.transaction() as connection:
            supplier = connection.execute(
                "SELECT id,state FROM suppliers WHERE supplier_code=?", (normalized_code,),
            ).fetchone()
            if supplier is None:
                raise NotFound("Supplier was not found")
            for item_code in item_codes:
                used = connection.execute(
                    "SELECT 1 FROM bom_items b JOIN engineering_revisions r "
                    "ON r.product_id=b.product_id AND r.revision=b.revision "
                    "WHERE b.item_code=? AND r.status='RELEASED' LIMIT 1",
                    (item_code,),
                ).fetchone()
                if used is None:
                    raise DomainError(f"{item_code} is not used by a released product revision")
            previous = str(supplier["state"])
            next_state = "QUALIFIED" if decision == "APPROVED" else "REJECTED"
            connection.execute(
                "INSERT INTO supplier_qualifications(id,supplier_id,decision,item_codes_json," 
                "valid_until,evidence,assessed_by,assessed_at) VALUES(?,?,?,?,?,?,?,?)",
                (identity, supplier["id"], decision, json.dumps(item_codes),
                 valid_until, evidence, actor, stamp),
            )
            connection.execute(
                "UPDATE suppliers SET state=? WHERE id=?", (next_state, supplier["id"]),
            )
            details = {
                "supplier_code": normalized_code, "decision": decision,
                "item_codes": item_codes, "valid_until": valid_until, "evidence": evidence,
            }
            self._transition(
                connection, str(supplier["id"]), actor, previous, next_state,
                f"Supplier assessment recorded: {decision}",
            )
            self._audit(connection, str(supplier["id"]), actor, "supplier.assessed", details)
        return {"id": identity, **details, "state": next_state, "assessed_by": actor, "assessed_at": stamp}

    def suspend(self, supplier_code: str, reason: str, actor: str) -> dict[str, Any]:
        """Block future receipts immediately while preserving qualification history."""
        normalized_code = code(supplier_code, "supplier_code")
        rationale = text(reason, "reason", 400)
        with self.database.transaction() as connection:
            supplier = connection.execute(
                "SELECT id,state FROM suppliers WHERE supplier_code=?", (normalized_code,),
            ).fetchone()
            if supplier is None:
                raise NotFound("Supplier was not found")
            previous = str(supplier["state"])
            if previous == "SUSPENDED":
                raise Conflict("Supplier is already suspended")
            connection.execute(
                "UPDATE suppliers SET state='SUSPENDED' WHERE id=?", (supplier["id"],),
            )
            stamp = utc_now()
            details = {"supplier_code": normalized_code, "reason": rationale}
            self._transition(connection, str(supplier["id"]), actor, previous, "SUSPENDED", rationale)
            self._audit(connection, str(supplier["id"]), actor, "supplier.suspended", details)
        return {**details, "state": "SUSPENDED", "changed_at": stamp}

    def list_suppliers(self) -> list[dict[str, Any]]:
        """List current supplier state, latest approval and item coverage."""
        query = (
            "SELECT s.id,s.supplier_code,s.name,s.state,s.risk_level,s.created_at,"
            "q.decision,q.item_codes_json,q.valid_until,q.evidence,q.assessed_by,q.assessed_at "
            "FROM suppliers s LEFT JOIN supplier_qualifications q ON q.id=("
            "SELECT latest.id FROM supplier_qualifications latest "
            "WHERE latest.supplier_id=s.id ORDER BY latest.assessed_at DESC,latest.rowid DESC LIMIT 1) "
            "ORDER BY CASE s.state WHEN 'QUALIFIED' THEN 0 WHEN 'NEW' THEN 1 ELSE 2 END,s.supplier_code"
        )
        with self.database.read() as connection:
            suppliers = rows_dict(connection.execute(query).fetchall())
            deliveries = rows_dict(connection.execute(
                "SELECT s.supplier_code,COUNT(m.id) AS receipt_count "
                "FROM suppliers s LEFT JOIN material_lots m ON m.supplier_id=s.id "
                "GROUP BY s.id ORDER BY s.supplier_code",
            ).fetchall())
        counts = {row["supplier_code"]: int(row["receipt_count"]) for row in deliveries}
        result = []
        for supplier in suppliers:
            codes = json.loads(supplier.pop("item_codes_json") or "[]")
            valid = bool(
                supplier["state"] == "QUALIFIED"
                and supplier.get("decision") == "APPROVED"
                and supplier.get("valid_until")
                and supplier["valid_until"] >= date.today().isoformat()
            )
            supplier["item_codes"] = codes
            supplier["approval_current"] = valid
            supplier["receipt_count"] = counts.get(supplier["supplier_code"], 0)
            result.append(supplier)
        return result

    def history(self, supplier_code: str) -> list[dict[str, Any]]:
        """Return all assessments in recorded order for an audit review."""
        normalized_code = code(supplier_code, "supplier_code")
        with self.database.read() as connection:
            supplier = connection.execute(
                "SELECT id FROM suppliers WHERE supplier_code=?", (normalized_code,),
            ).fetchone()
            if supplier is None:
                raise NotFound("Supplier was not found")
            records = rows_dict(connection.execute(
                "SELECT decision,item_codes_json,valid_until,evidence,assessed_by,assessed_at "
                "FROM supplier_qualifications WHERE supplier_id=? "
                "ORDER BY assessed_at, rowid", (supplier["id"],),
            ).fetchall())
        for record in records:
            record["item_codes"] = json.loads(record.pop("item_codes_json"))
        return records

    def scorecard(self, supplier_code: str) -> dict[str, Any]:
        """Calculate receipt disposition yield from immutable inspection records."""
        normalized_code = code(supplier_code, "supplier_code")
        with self.database.read() as connection:
            supplier = connection.execute(
                "SELECT id,name,state FROM suppliers WHERE supplier_code=?", (normalized_code,),
            ).fetchone()
            if supplier is None:
                raise NotFound("Supplier was not found")
            counts = connection.execute(
                "SELECT COUNT(DISTINCT m.id) AS receipts,"
                "COUNT(DISTINCT CASE WHEN q.outcome='PASS' THEN m.id END) AS passed,"
                "COUNT(DISTINCT CASE WHEN q.outcome='FAIL' THEN m.id END) AS failed,"
                "COUNT(DISTINCT CASE WHEN m.quality_status IN ('QUARANTINE','HOLD') THEN m.id END) AS open "
                "FROM material_lots m LEFT JOIN material_quality_records q ON q.id=("
                "SELECT newest.id FROM material_quality_records newest "
                "WHERE newest.material_lot_id=m.id ORDER BY newest.inspection_number DESC LIMIT 1) "
                "WHERE m.supplier_id=?", (supplier["id"],),
            ).fetchone()
        receipts, passed, failed, open_count = (int(counts[key]) for key in ("receipts", "passed", "failed", "open"))
        dispositions = passed + failed
        return {
            "supplier_code": normalized_code, "name": str(supplier["name"]),
            "state": str(supplier["state"]), "receipt_count": receipts,
            "passed_lots": passed, "failed_lots": failed, "open_lots": open_count,
            "pass_rate_percent": round(100 * passed / dispositions, 1) if dispositions else None,
        }

    @staticmethod
    def require_qualified_for_item(connection: Any, supplier_code: str, item_code: str) -> str:
        """Return the supplier ID only when current approval covers this BOM item."""
        supplier = connection.execute(
            "SELECT id,state FROM suppliers WHERE supplier_code=?", (supplier_code,),
        ).fetchone()
        if supplier is None:
            raise NotFound("Supplier was not found")
        if supplier["state"] != "QUALIFIED":
            raise Conflict("Supplier is not currently qualified to receive material")
        assessment = connection.execute(
            "SELECT decision,item_codes_json,valid_until FROM supplier_qualifications "
            "WHERE supplier_id=? ORDER BY assessed_at DESC,rowid DESC LIMIT 1",
            (supplier["id"],),
        ).fetchone()
        if assessment is None or assessment["decision"] != "APPROVED":
            raise Conflict("Supplier has no active approval")
        if str(assessment["valid_until"]) < date.today().isoformat():
            raise Conflict("Supplier qualification has expired")
        if item_code not in json.loads(assessment["item_codes_json"]):
            raise Conflict("Supplier approval does not cover this material item")
        return str(supplier["id"])

    @staticmethod
    def _item_codes(value: Any, *, required: bool) -> list[str]:
        """Normalize unique released BOM items with bounded assessment coverage."""
        if not isinstance(value, list) or len(value) > 100:
            raise DomainError("item_codes must be a list with at most 100 entries")
        normalized = sorted({code(entry, "item_code") for entry in value})
        if required and not normalized:
            raise DomainError("An approved supplier must cover at least one material item")
        if len(normalized) != len(value):
            raise DomainError("item_codes cannot contain duplicates")
        return normalized

    @staticmethod
    def _transition(connection: Any, identity: str, actor: str, before: str | None, after: str, reason: str) -> None:
        """Append the supplier lifecycle edge in the state journal."""
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (secrets.token_hex(16), "supplier", identity, before, after, actor, reason, utc_now()),
        )

    @staticmethod
    def _audit(connection: Any, identity: str, actor: str, action: str, details: dict[str, Any]) -> None:
        """Persist supplier decisions with actor and business evidence."""
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (secrets.token_hex(16), actor, action, "supplier", identity,
             json.dumps(details, sort_keys=True), utc_now()),
        )
