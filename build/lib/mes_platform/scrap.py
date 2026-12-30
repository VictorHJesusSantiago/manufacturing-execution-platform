"""Controlled disposal of damaged or obsolete raw-material stock."""
from __future__ import annotations

import json
import secrets
from typing import Any

from .database import Database, rows_dict
from .validation import Conflict, NotFound, choice, code, number, text, utc_now


class ScrapService:
    """Keep scrap decisions and stock mutations in the same audit transaction."""

    def __init__(self, database: Database):
        self.database = database
        with self.database.transaction() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS material_scrap_requests ("
                "id TEXT PRIMARY KEY, request_code TEXT NOT NULL UNIQUE, "
                "material_lot_id TEXT NOT NULL REFERENCES material_lots(id), "
                "quantity REAL NOT NULL CHECK(quantity > 0), category TEXT NOT NULL, "
                "reason TEXT NOT NULL, state TEXT NOT NULL, requested_by TEXT NOT NULL, "
                "requested_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT, "
                "decision_reason TEXT, movement_id TEXT REFERENCES inventory_movements(id))"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_scrap_lot ON material_scrap_requests(material_lot_id,requested_at)"
            )

    def request(self, lot_code: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Register proposed scrap; no stock is removed until a separate decision."""
        lot_code = code(lot_code, "lot_code")
        quantity = number(payload.get("quantity"), "quantity", 0.000001, 1_000_000_000)
        category = choice(payload.get("category"), "category", {"DAMAGE", "EXPIRED", "DEFECT", "OBSOLETE", "OTHER"})
        reason = text(payload.get("reason"), "reason", 400)
        identity, stamp = secrets.token_hex(16), utc_now()
        request_code = "SCR-" + stamp[:10].replace("-", "") + "-" + secrets.token_hex(4).upper()
        with self.database.transaction() as connection:
            lot = self._lot(connection, lot_code)
            if quantity > float(lot["quantity_available"]):
                raise Conflict("Requested scrap exceeds available lot balance")
            connection.execute(
                "INSERT INTO material_scrap_requests(id,request_code,material_lot_id,quantity,category,reason,state,requested_by,requested_at) "
                "VALUES(?,?,?,?,?,?,'PENDING',?,?)",
                (identity, request_code, lot["id"], quantity, category, reason, actor, stamp),
            )
            details = {"request_code": request_code, "lot_code": lot_code, "item_code": lot["item_code"],
                       "quantity": quantity, "unit": lot["unit"], "category": category, "reason": reason}
            self._transition(connection, identity, None, "PENDING", actor, "Scrap requested")
            self._audit(connection, identity, actor, "scrap.requested", details)
        return {"id": identity, **details, "state": "PENDING", "requested_by": actor, "requested_at": stamp}

    def decide(self, request_code: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Approve or reject a request with independent actor and documented evidence."""
        request_code = code(request_code, "request_code")
        decision = choice(payload.get("decision"), "decision", {"APPROVED", "REJECTED"})
        reason = text(payload.get("reason"), "reason", 400)
        stamp = utc_now()
        with self.database.transaction() as connection:
            request = connection.execute(
                "SELECT s.*,m.lot_code,m.item_code,m.unit,m.quantity_available,m.location "
                "FROM material_scrap_requests s JOIN material_lots m ON m.id=s.material_lot_id "
                "WHERE s.request_code=?", (request_code,),
            ).fetchone()
            if request is None:
                raise NotFound("Scrap request was not found")
            if request["state"] != "PENDING":
                raise Conflict("Scrap request is already decided")
            if request["requested_by"] == actor:
                raise Conflict("Scrap decision requires a different actor than the requester")
            movement_id = None
            before = float(request["quantity_available"])
            amount = float(request["quantity"])
            if decision == "APPROVED":
                active_count = connection.execute(
                    "SELECT 1 FROM inventory_cycle_counts WHERE material_lot_id=? AND state='OPEN'",
                    (request["material_lot_id"],),
                ).fetchone()
                if active_count:
                    raise Conflict("Close the active cycle count before scrapping this lot")
                if amount > before:
                    raise Conflict("Scrap quantity exceeds current lot balance")
                after = before - amount
                movement_id = secrets.token_hex(16)
                connection.execute("UPDATE material_lots SET quantity_available=? WHERE id=?", (after, request["material_lot_id"]))
                connection.execute(
                    "INSERT INTO inventory_movements(id,material_lot_id,movement_type,quantity,quantity_before,quantity_after,"
                    "from_location,to_location,reason,actor,occurred_at) VALUES(?,?,'SCRAP',?,?,?,?,?,?,?,?)",
                    (movement_id, request["material_lot_id"], amount, before, after, request["location"],
                     request["location"], f"{request_code}: {reason}", actor, stamp),
                )
            connection.execute(
                "UPDATE material_scrap_requests SET state=?,decided_by=?,decided_at=?,decision_reason=?,movement_id=? WHERE id=?",
                (decision, actor, stamp, reason, movement_id, request["id"]),
            )
            details = {"request_code": request_code, "lot_code": request["lot_code"], "item_code": request["item_code"],
                       "quantity": amount, "unit": request["unit"], "decision": decision, "decision_reason": reason,
                       "movement_id": movement_id}
            self._transition(connection, str(request["id"]), "PENDING", decision, actor, reason)
            self._audit(connection, str(request["id"]), actor, "scrap.decided", details)
        return {"id": request["id"], **details, "state": decision, "decided_by": actor, "decided_at": stamp}

    def list_requests(self, state: str | None = None) -> list[dict[str, Any]]:
        """Return auditable request history with supplier and lot context."""
        query = (
            "SELECT s.*,m.lot_code,m.item_code,m.unit,m.location,p.supplier_code "
            "FROM material_scrap_requests s JOIN material_lots m ON m.id=s.material_lot_id "
            "LEFT JOIN suppliers p ON p.id=m.supplier_id"
        )
        args: tuple[Any, ...] = ()
        if state is not None:
            state = choice(state, "state", {"PENDING", "APPROVED", "REJECTED"})
            query += " WHERE s.state=?"
            args = (state,)
        query += " ORDER BY s.requested_at DESC,s.rowid DESC LIMIT 500"
        with self.database.read() as connection:
            return rows_dict(connection.execute(query, args).fetchall())

    def summary(self) -> list[dict[str, Any]]:
        """Aggregate approved quantities per item, unit and scrap category."""
        query = (
            "SELECT m.item_code,m.unit,s.category,COUNT(*) AS request_count,"
            "SUM(s.quantity) AS scrapped_quantity FROM material_scrap_requests s "
            "JOIN material_lots m ON m.id=s.material_lot_id WHERE s.state='APPROVED' "
            "GROUP BY m.item_code,m.unit,s.category ORDER BY m.item_code,s.category"
        )
        with self.database.read() as connection:
            return rows_dict(connection.execute(query).fetchall())

    @staticmethod
    def _lot(connection: Any, lot_code: str) -> Any:
        lot = connection.execute("SELECT * FROM material_lots WHERE lot_code=?", (lot_code,)).fetchone()
        if lot is None:
            raise NotFound("Material lot was not found")
        return lot

    @staticmethod
    def _transition(connection: Any, identity: str, before: str | None, after: str, actor: str, reason: str) -> None:
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (secrets.token_hex(16), "material_scrap", identity, before, after, actor, reason, utc_now()),
        )

    @staticmethod
    def _audit(connection: Any, identity: str, actor: str, action: str, details: dict[str, Any]) -> None:
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (secrets.token_hex(16), actor, action, "material_scrap", identity,
             json.dumps(details, sort_keys=True), utc_now()),
        )
