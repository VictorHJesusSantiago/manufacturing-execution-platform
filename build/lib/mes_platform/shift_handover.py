"""Shift handover snapshots, open action items and independent acceptance."""

from __future__ import annotations

import json
import secrets
from typing import Any

from .database import Database, rows_dict
from .validation import Conflict, DomainError, NotFound, code, parse_date, text, utc_now


class ShiftHandoverService:
    """Persist a controlled account of conditions passed to the next shift."""

    def __init__(self, database: Database):
        self.database = database
        self._initialize()

    def _initialize(self) -> None:
        """Install the two additive tables on both new and existing workbenches."""
        with self.database.transaction() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS shift_handovers ("
                "id TEXT PRIMARY KEY, handover_code TEXT NOT NULL UNIQUE, "
                "shift_id TEXT NOT NULL REFERENCES shifts(id), work_date TEXT NOT NULL, "
                "state TEXT NOT NULL, summary TEXT NOT NULL, snapshot_json TEXT NOT NULL, "
                "created_by TEXT NOT NULL, created_at TEXT NOT NULL, published_at TEXT, "
                "acknowledged_by TEXT, acknowledged_at TEXT, acceptance_note TEXT)"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS handover_items ("
                "id TEXT PRIMARY KEY, handover_id TEXT NOT NULL REFERENCES shift_handovers(id), "
                "category TEXT NOT NULL, description TEXT NOT NULL, owner TEXT NOT NULL, "
                "state TEXT NOT NULL, created_at TEXT NOT NULL, resolved_by TEXT, "
                "resolved_at TEXT, resolution TEXT)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_handover_shift_date "
                "ON shift_handovers(shift_id,work_date,state)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_handover_items "
                "ON handover_items(handover_id,state,created_at)"
            )

    def create(self, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Start a draft with a point-in-time operational snapshot."""
        shift_code = code(payload.get("shift_code"), "shift_code")
        work_date = parse_date(payload.get("work_date"), "work_date")
        summary = text(payload.get("summary"), "summary", 1000)
        actor = text(actor, "actor", 80)
        identity = secrets.token_hex(16)
        handover_code = "HO-" + secrets.token_hex(6).upper()
        stamp = utc_now()
        with self.database.transaction() as connection:
            shift = connection.execute(
                "SELECT id,code,name,active FROM shifts WHERE code=?", (shift_code,),
            ).fetchone()
            if shift is None:
                raise NotFound("Shift was not found")
            if not shift["active"]:
                raise Conflict("Inactive shifts cannot start a handover")
            snapshot = self._snapshot(connection, str(shift["id"]))
            connection.execute(
                "INSERT INTO shift_handovers(id,handover_code,shift_id,work_date,state,summary,"
                "snapshot_json,created_by,created_at) VALUES(?,?,?,?,'DRAFT',?,?,?,?)",
                (identity, handover_code, shift["id"], work_date, summary,
                 json.dumps(snapshot, sort_keys=True), actor, stamp),
            )
            details = {"handover_code": handover_code, "shift_code": shift_code,
                       "work_date": work_date, "summary": summary}
            self._transition(connection, identity, actor, None, "DRAFT", "Handover opened")
            self._audit(connection, identity, actor, "handover.created", details)
        return self.get(handover_code)

    def add_item(self, handover_code: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Add a named owner and category while the handover is a draft."""
        normalized = code(handover_code, "handover_code")
        category = text(payload.get("category"), "category", 30).upper()
        if category not in {"PRODUCTION", "QUALITY", "MAINTENANCE", "SAFETY", "MATERIAL"}:
            raise DomainError("category is not a supported handover item category")
        description = text(payload.get("description"), "description", 600)
        owner = text(payload.get("owner"), "owner", 100)
        actor = text(actor, "actor", 80)
        item_id, stamp = secrets.token_hex(16), utc_now()
        with self.database.transaction() as connection:
            handover = self._handover(connection, normalized)
            if handover["state"] != "DRAFT":
                raise Conflict("Items can only be added to draft handovers")
            connection.execute(
                "INSERT INTO handover_items(id,handover_id,category,description,owner,state,created_at) "
                "VALUES(?,?,?,?,?,'OPEN',?)",
                (item_id, handover["id"], category, description, owner, stamp),
            )
            details = {"handover_code": normalized, "item_id": item_id,
                       "category": category, "description": description, "owner": owner}
            self._transition(connection, item_id, actor, None, "OPEN", "Handover item opened", "handover_item")
            self._audit(connection, str(handover["id"]), actor, "handover.item_added", details)
        return {"id": item_id, **details, "state": "OPEN", "created_at": stamp}

    def publish(self, handover_code: str, actor: str) -> dict[str, Any]:
        """Freeze the draft and submit its pending items to the next shift."""
        normalized = code(handover_code, "handover_code")
        actor = text(actor, "actor", 80)
        stamp = utc_now()
        with self.database.transaction() as connection:
            handover = self._handover(connection, normalized)
            if handover["state"] != "DRAFT":
                raise Conflict("Only a draft handover can be published")
            if handover["created_by"] != actor:
                raise Conflict("The handover author must publish the draft")
            connection.execute(
                "UPDATE shift_handovers SET state='PUBLISHED',published_at=? WHERE id=?",
                (stamp, handover["id"]),
            )
            self._transition(connection, str(handover["id"]), actor, "DRAFT", "PUBLISHED", "Ready for next shift")
            self._audit(connection, str(handover["id"]), actor, "handover.published", {"handover_code": normalized})
        return self.get(normalized)

    def acknowledge(self, handover_code: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Record a second person's explicit acceptance without closing outstanding work."""
        normalized = code(handover_code, "handover_code")
        actor = text(actor, "actor", 80)
        note = text(payload.get("note"), "note", 600)
        if payload.get("accepted") is not True:
            raise DomainError("accepted must be true to acknowledge the handover")
        stamp = utc_now()
        with self.database.transaction() as connection:
            handover = self._handover(connection, normalized)
            if handover["state"] != "PUBLISHED":
                raise Conflict("Only a published handover can be acknowledged")
            if handover["created_by"] == actor:
                raise Conflict("The next shift must acknowledge with a different user")
            connection.execute(
                "UPDATE shift_handovers SET state='ACKNOWLEDGED',acknowledged_by=?,"
                "acknowledged_at=?,acceptance_note=? WHERE id=?",
                (actor, stamp, note, handover["id"]),
            )
            self._transition(connection, str(handover["id"]), actor, "PUBLISHED", "ACKNOWLEDGED", note)
            self._audit(connection, str(handover["id"]), actor, "handover.acknowledged",
                        {"handover_code": normalized, "note": note})
        return self.get(normalized)

    def resolve_item(self, handover_code: str, item_id: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Close one action item with evidence after publication or acceptance."""
        normalized = code(handover_code, "handover_code")
        item_id = text(item_id, "item_id", 64)
        actor = text(actor, "actor", 80)
        resolution = text(payload.get("resolution"), "resolution", 600)
        stamp = utc_now()
        with self.database.transaction() as connection:
            handover = self._handover(connection, normalized)
            if handover["state"] not in {"PUBLISHED", "ACKNOWLEDGED"}:
                raise Conflict("Publish the handover before resolving actions")
            item = connection.execute(
                "SELECT id,state FROM handover_items WHERE id=? AND handover_id=?",
                (item_id, handover["id"]),
            ).fetchone()
            if item is None:
                raise NotFound("Handover action item was not found")
            if item["state"] != "OPEN":
                raise Conflict("Handover action item is already resolved")
            connection.execute(
                "UPDATE handover_items SET state='RESOLVED',resolved_by=?,resolved_at=?,resolution=? WHERE id=?",
                (actor, stamp, resolution, item_id),
            )
            self._transition(connection, item_id, actor, "OPEN", "RESOLVED", resolution, "handover_item")
            self._audit(connection, str(handover["id"]), actor, "handover.item_resolved",
                        {"item_id": item_id, "resolution": resolution})
        return self.get(normalized)

    def get(self, handover_code: str) -> dict[str, Any]:
        """Return the frozen snapshot, decisions and all action items."""
        normalized = code(handover_code, "handover_code")
        with self.database.read() as connection:
            row = self._handover(connection, normalized)
            result = dict(row)
            result["snapshot"] = json.loads(result.pop("snapshot_json"))
            result["items"] = rows_dict(connection.execute(
                "SELECT * FROM handover_items WHERE handover_id=? ORDER BY created_at,rowid", (row["id"],),
            ).fetchall())
            result["open_item_count"] = sum(item["state"] == "OPEN" for item in result["items"])
        return result

    def list_handovers(self, state: str | None = None) -> list[dict[str, Any]]:
        """List summaries with pending-action counts in reverse creation order."""
        if state is not None:
            state = text(state, "state", 30).upper()
            if state not in {"DRAFT", "PUBLISHED", "ACKNOWLEDGED"}:
                raise DomainError("Unsupported handover state")
        query = (
            "SELECT h.id,h.handover_code,s.code AS shift_code,h.work_date,h.state,h.summary,"
            "h.created_by,h.created_at,h.published_at,h.acknowledged_by,h.acknowledged_at,"
            "(SELECT COUNT(*) FROM handover_items i WHERE i.handover_id=h.id AND i.state='OPEN') AS open_item_count "
            "FROM shift_handovers h JOIN shifts s ON s.id=h.shift_id"
        )
        parameters: tuple[Any, ...] = ()
        if state:
            query += " WHERE h.state=?"
            parameters = (state,)
        query += " ORDER BY h.created_at DESC,h.rowid DESC LIMIT 500"
        with self.database.read() as connection:
            return rows_dict(connection.execute(query, parameters).fetchall())

    @staticmethod
    def _handover(connection: Any, handover_code: str) -> Any:
        row = connection.execute(
            "SELECT h.*,s.code AS shift_code FROM shift_handovers h JOIN shifts s ON s.id=h.shift_id "
            "WHERE h.handover_code=?", (handover_code,),
        ).fetchone()
        if row is None:
            raise NotFound("Handover was not found")
        return row

    @staticmethod
    def _snapshot(connection: Any, shift_id: str) -> dict[str, Any]:
        """Capture open orders, active quality containment and station status."""
        orders = rows_dict(connection.execute(
            "SELECT order_code,state,planned_quantity,produced_quantity FROM work_orders "
            "WHERE shift_id=? AND state IN ('RELEASED','IN_PROGRESS') ORDER BY order_code", (shift_id,),
        ).fetchall())
        stations = rows_dict(connection.execute(
            "SELECT code,name,state FROM stations ORDER BY code",
        ).fetchall())
        nonconformities = rows_dict(connection.execute(
            "SELECT n.nc_code,n.state,n.severity,w.order_code FROM nonconformities n "
            "JOIN work_orders w ON w.id=n.order_id WHERE n.state!='CLOSED' "
            "ORDER BY n.opened_at,n.nc_code",
        ).fetchall())
        tickets = rows_dict(connection.execute(
            "SELECT t.ticket_code,t.severity,t.state,s.code AS station_code FROM maintenance_tickets t "
            "JOIN stations s ON s.id=t.station_id WHERE t.state!='CLOSED' ORDER BY t.opened_at,t.ticket_code",
        ).fetchall())
        return {"orders": orders, "stations": stations, "nonconformities": nonconformities, "maintenance": tickets}

    @staticmethod
    def _transition(connection: Any, identity: str, actor: str, before: str | None, after: str,
                    reason: str, entity_type: str = "shift_handover") -> None:
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (secrets.token_hex(16), entity_type, identity, before, after, actor, reason, utc_now()),
        )

    @staticmethod
    def _audit(connection: Any, identity: str, actor: str, action: str, details: dict[str, Any]) -> None:
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) "
            "VALUES(?,?,?,'shift_handover',?,?,?)",
            (secrets.token_hex(16), actor, action, identity, json.dumps(details, sort_keys=True), utc_now()),
        )
