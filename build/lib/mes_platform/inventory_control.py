"""Tracked lot relocation and variance-controlled inventory cycle counts."""

from __future__ import annotations

import json
import secrets
from typing import Any

from .database import Database, rows_dict
from .validation import Conflict, DomainError, NotFound, code, number, text, utc_now


MAX_STOCK = 1_000_000_000


class InventoryControlService:
    """Own location changes and physical-count adjustments for material lots."""

    def __init__(self, database: Database):
        self.database = database

    def move_lot(self, lot_code: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Move all available lot stock to one destination with a journal entry."""
        normalized_lot = code(lot_code, "lot_code")
        destination = text(payload.get("to_location"), "to_location", 80)
        reason = text(payload.get("reason"), "reason", 400)
        identity, stamp = secrets.token_hex(16), utc_now()
        with self.database.transaction() as connection:
            lot = self._lot(connection, normalized_lot)
            self._assert_no_open_count(connection, str(lot["id"]))
            source = str(lot["location"])
            if source == destination:
                raise Conflict("Material lot is already at the destination location")
            quantity = float(lot["quantity_available"])
            if quantity <= 0:
                raise Conflict("Material lot has no available balance to move")
            connection.execute(
                "UPDATE material_lots SET location=? WHERE id=?", (destination, lot["id"]),
            )
            connection.execute(
                "INSERT INTO inventory_movements(id,material_lot_id,movement_type,quantity,"
                "quantity_before,quantity_after,from_location,to_location,reason,actor,occurred_at) "
                "VALUES(?,?,'LOCATION_MOVE',?,?,?,?,?,?,?,?)",
                (identity, lot["id"], quantity, quantity, quantity, source, destination, reason, actor, stamp),
            )
            details = {
                "lot_code": normalized_lot, "item_code": lot["item_code"],
                "quantity": quantity, "unit": lot["unit"],
                "from_location": source, "to_location": destination, "reason": reason,
            }
            self._audit(connection, actor, "inventory.location_moved", str(lot["id"]), details)
        return {"id": identity, **details, "occurred_at": stamp}

    def open_cycle_count(self, lot_code: str, actor: str) -> dict[str, Any]:
        """Capture a physical-count snapshot while reserving one open count per lot."""
        normalized_lot = code(lot_code, "lot_code")
        identity = secrets.token_hex(16)
        stamp = utc_now()
        count_code = "CC-" + stamp[:10].replace("-", "") + "-" + secrets.token_hex(3).upper()
        with self.database.transaction() as connection:
            lot = self._lot(connection, normalized_lot)
            self._assert_no_open_count(connection, str(lot["id"]))
            expected = float(lot["quantity_available"])
            location = str(lot["location"])
            connection.execute(
                "INSERT INTO inventory_cycle_counts(id,count_code,material_lot_id,expected_quantity,"
                "counted_quantity,expected_location,state,opened_by,opened_at) "
                "VALUES(?,?,?, ?,NULL,?,'OPEN',?,?)",
                (identity, count_code, lot["id"], expected, location, actor, stamp),
            )
            details = {
                "count_code": count_code, "lot_code": normalized_lot,
                "item_code": lot["item_code"], "expected_quantity": expected,
                "unit": lot["unit"], "expected_location": location, "state": "OPEN",
            }
            self._transition(connection, identity, actor, None, "OPEN", "Physical count opened")
            self._audit(connection, actor, "inventory.count_opened", identity, details, "inventory_cycle_count")
        return {"id": identity, **details, "opened_by": actor, "opened_at": stamp}

    def reconcile_cycle_count(
        self, count_code: str, payload: dict[str, Any], actor: str,
    ) -> dict[str, Any]:
        """Apply the observed quantity only if its inventory snapshot is still current."""
        normalized_count = code(count_code, "count_code")
        counted = number(payload.get("counted_quantity"), "counted_quantity", 0, MAX_STOCK)
        reason = text(payload.get("reason"), "reason", 400)
        identity, stamp = secrets.token_hex(16), utc_now()
        with self.database.transaction() as connection:
            count = connection.execute(
                "SELECT c.*,m.lot_code,m.item_code,m.unit,m.quantity_available,m.location "
                "FROM inventory_cycle_counts c JOIN material_lots m ON m.id=c.material_lot_id "
                "WHERE c.count_code=?", (normalized_count,),
            ).fetchone()
            if count is None:
                raise NotFound("Cycle count was not found")
            if count["state"] != "OPEN":
                raise Conflict("Cycle count is already closed")
            if float(count["quantity_available"]) != float(count["expected_quantity"]):
                raise Conflict("Inventory balance changed after the count snapshot")
            if str(count["location"]) != str(count["expected_location"]):
                raise Conflict("Inventory location changed after the count snapshot")
            expected = float(count["expected_quantity"])
            variance = counted - expected
            connection.execute(
                "UPDATE material_lots SET quantity_available=? WHERE id=?",
                (counted, count["material_lot_id"]),
            )
            connection.execute(
                "UPDATE inventory_cycle_counts SET counted_quantity=?,state='RECONCILED',"
                "reconciled_by=?,reconciled_at=?,reason=? WHERE id=? AND state='OPEN'",
                (counted, actor, stamp, reason, count["id"]),
            )
            movement_id = None
            if variance:
                movement_id = identity
                connection.execute(
                    "INSERT INTO inventory_movements(id,material_lot_id,movement_type,quantity,"
                    "quantity_before,quantity_after,from_location,to_location,reason,actor,occurred_at) "
                    "VALUES(?,?,'COUNT_ADJUSTMENT',?,?,?,?,?,?,?,?)",
                    (movement_id, count["material_lot_id"], abs(variance), expected, counted,
                     count["location"], count["location"], reason, actor, stamp),
                )
            details = {
                "count_code": normalized_count, "lot_code": count["lot_code"],
                "item_code": count["item_code"], "expected_quantity": expected,
                "counted_quantity": counted, "variance": variance,
                "unit": count["unit"], "location": count["location"],
                "movement_id": movement_id, "reason": reason,
            }
            self._transition(connection, str(count["id"]), actor, "OPEN", "RECONCILED", reason)
            self._audit(connection, actor, "inventory.count_reconciled", str(count["id"]), details, "inventory_cycle_count")
        return {"id": normalized_count, **details, "state": "RECONCILED", "reconciled_by": actor,
                "reconciled_at": stamp}

    def list_inventory(self) -> list[dict[str, Any]]:
        """Show material balance, disposition, location and current count status."""
        query = (
            "SELECT m.lot_code,m.item_code,m.item_name,m.quantity_received,m.quantity_available,"
            "m.unit,m.quality_status,m.location,m.received_at,m.expiry_at,s.supplier_code,"
            "c.count_code,c.expected_quantity,c.state AS count_state,c.opened_at AS count_opened_at "
            "FROM material_lots m LEFT JOIN suppliers s ON s.id=m.supplier_id "
            "LEFT JOIN inventory_cycle_counts c ON c.id=(SELECT newest.id FROM inventory_cycle_counts newest "
            "WHERE newest.material_lot_id=m.id ORDER BY newest.opened_at DESC,newest.rowid DESC LIMIT 1) "
            "ORDER BY m.location,m.lot_code"
        )
        with self.database.read() as connection:
            return rows_dict(connection.execute(query).fetchall())

    def cancel_cycle_count(self, count_code: str, reason: str, actor: str) -> dict[str, Any]:
        """Cancel an open or stale snapshot so that a new count can be started."""
        normalized = code(count_code, "count_code")
        rationale = text(reason, "reason", 400)
        stamp = utc_now()
        with self.database.transaction() as connection:
            count = connection.execute(
                "SELECT c.id,c.state,m.lot_code FROM inventory_cycle_counts c "
                "JOIN material_lots m ON m.id=c.material_lot_id WHERE c.count_code=?",
                (normalized,),
            ).fetchone()
            if count is None:
                raise NotFound("Cycle count was not found")
            if count["state"] != "OPEN":
                raise Conflict("Cycle count is already closed")
            connection.execute(
                "UPDATE inventory_cycle_counts SET state='CANCELLED',reason=?,"
                "reconciled_by=?,reconciled_at=? WHERE id=?",
                (rationale, actor, stamp, count["id"]),
            )
            details = {"count_code": normalized, "lot_code": count["lot_code"], "reason": rationale}
            self._transition(connection, str(count["id"]), actor, "OPEN", "CANCELLED", rationale)
            self._audit(connection, actor, "inventory.count_cancelled", str(count["id"]), details, "inventory_cycle_count")
        return {**details, "state": "CANCELLED", "cancelled_by": actor, "cancelled_at": stamp}

    def list_movements(self, lot_code: str | None = None) -> list[dict[str, Any]]:
        """Return movement evidence newest-first with item and lot genealogy."""
        statement = (
            "SELECT v.id,v.movement_type,v.quantity,v.quantity_before,v.quantity_after,"
            "v.from_location,v.to_location,v.reason,v.actor,v.occurred_at,m.lot_code,"
            "m.item_code,m.unit,s.supplier_code,w.order_code "
            "FROM inventory_movements v JOIN material_lots m ON m.id=v.material_lot_id "
            "LEFT JOIN suppliers s ON s.id=m.supplier_id "
            "LEFT JOIN work_orders w ON w.id=v.order_id"
        )
        values: tuple[Any, ...] = ()
        if lot_code is not None:
            normalized = code(lot_code, "lot_code")
            statement += " WHERE m.lot_code=?"
            values = (normalized,)
        statement += " ORDER BY v.occurred_at DESC,v.rowid DESC LIMIT 500"
        with self.database.read() as connection:
            return rows_dict(connection.execute(statement, values).fetchall())

    def list_cycle_counts(self, state: str | None = None) -> list[dict[str, Any]]:
        """List physical count snapshots with expected and observed quantities."""
        normalized_state = None
        if state is not None:
            normalized_state = text(state, "state", 20).upper()
            if normalized_state not in {"OPEN", "RECONCILED", "CANCELLED"}:
                raise DomainError("state must be OPEN, RECONCILED or CANCELLED")
        statement = (
            "SELECT c.count_code,c.expected_quantity,c.counted_quantity,c.expected_location,"
            "c.state,c.opened_by,c.opened_at,c.reconciled_by,c.reconciled_at,c.reason,"
            "m.lot_code,m.item_code,m.unit FROM inventory_cycle_counts c "
            "JOIN material_lots m ON m.id=c.material_lot_id"
        )
        parameters: tuple[Any, ...] = ()
        if normalized_state:
            statement += " WHERE c.state=?"
            parameters = (normalized_state,)
        statement += " ORDER BY c.opened_at DESC,c.rowid DESC LIMIT 500"
        with self.database.read() as connection:
            return rows_dict(connection.execute(statement, parameters).fetchall())

    @staticmethod
    def _lot(connection: Any, lot_code: str) -> Any:
        """Resolve one lot using its stable internal key and current balance."""
        row = connection.execute(
            "SELECT id,lot_code,item_code,unit,quantity_available,location,quality_status "
            "FROM material_lots WHERE lot_code=?", (lot_code,),
        ).fetchone()
        if row is None:
            raise NotFound("Material lot was not found")
        return row

    @staticmethod
    def _assert_no_open_count(connection: Any, lot_id: str) -> None:
        """Prevent location or balance mutations during a physical count."""
        open_count = connection.execute(
            "SELECT count_code FROM inventory_cycle_counts WHERE material_lot_id=? AND state='OPEN'",
            (lot_id,),
        ).fetchone()
        if open_count:
            raise Conflict("Close the active cycle count before changing this lot")

    @staticmethod
    def _transition(connection: Any, identity: str, actor: str, before: str | None, after: str, reason: str) -> None:
        """Append lifecycle evidence for cycle-count state changes."""
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (secrets.token_hex(16), "inventory_cycle_count", identity, before, after, actor, reason, utc_now()),
        )

    @staticmethod
    def _audit(
        connection: Any, actor: str, action: str, identity: str,
        details: dict[str, Any], entity_type: str = "material_lot",
    ) -> None:
        """Persist each stock mutation and snapshot closure with business context."""
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (secrets.token_hex(16), actor, action, entity_type, identity,
             json.dumps(details, sort_keys=True), utc_now()),
        )
