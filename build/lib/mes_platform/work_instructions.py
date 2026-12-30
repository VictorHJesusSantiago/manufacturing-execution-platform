"""Controlled work-instruction review and operator acknowledgement workflow."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date
from typing import Any

from .database import Database, row_dict, rows_dict
from .validation import Conflict, DomainError, NotFound, utc_now


SKILL_BY_MACHINE = {
    "CNC": "CNC",
    "ASSEMBLY": "ASSEMBLY",
    "TEST_BENCH": "QUALITY_BENCH",
}


class WorkInstructionService:
    """Present the next controlled instruction and store attributable acceptance."""

    def __init__(self, database: Database):
        self.database = database

    @staticmethod
    def content_digest(instruction: Any) -> str:
        """Bind an acknowledgement to both procedural text and safety notes."""
        content = str(instruction["content"])
        safety = str(instruction["safety_notes"])
        canonical = json.dumps(
            {"content": content, "safety_notes": safety},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _require_order(connection: Any, order_id: str) -> Any:
        """Resolve an order without exposing dynamic SQL identifiers."""
        order = connection.execute(
            "SELECT * FROM work_orders WHERE id=?",
            (order_id,),
        ).fetchone()
        if order is None:
            raise NotFound("Work order was not found")
        return order

    @staticmethod
    def _next_step(connection: Any, order: Any) -> Any | None:
        """Find the first route operation that has not been completed."""
        completed = {
            row["route_step_id"]
            for row in connection.execute(
                "SELECT route_step_id FROM operation_records "
                "WHERE order_id=? AND status='COMPLETED'",
                (order["id"],),
            ).fetchall()
        }
        steps = connection.execute(
            "SELECT r.*,s.machine_type,s.name AS station_name,s.state AS station_state "
            "FROM routing_steps r JOIN stations s ON s.code=r.station_code "
            "WHERE r.product_id=? AND r.revision=? ORDER BY r.sequence",
            (order["product_id"], order["revision"]),
        ).fetchall()
        return next((step for step in steps if step["id"] not in completed), None)

    @staticmethod
    def _scheduled_operator(connection: Any, order: Any, step: Any) -> Any:
        """Resolve a currently scheduled operator who has the required skill."""
        candidates = connection.execute(
            "SELECT o.* FROM operator_schedules os "
            "JOIN operators o ON o.id=os.operator_id "
            "WHERE os.shift_id=? AND os.station_code=? AND os.work_date=? "
            "AND os.status='ASSIGNED' AND o.active=1 "
            "ORDER BY CASE WHEN o.id=? THEN 0 ELSE 1 END,o.employee_code",
            (
                order["shift_id"],
                step["station_code"],
                date.today().isoformat(),
                order["operator_id"],
            ),
        ).fetchall()
        required_skill = SKILL_BY_MACHINE.get(str(step["machine_type"]))
        for candidate in candidates:
            try:
                skills = json.loads(candidate["skills_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            if required_skill is None or required_skill in skills:
                return candidate
        raise Conflict(
            f"No qualified operator is scheduled at {step['station_code']} "
            "for this shift"
        )

    @staticmethod
    def _latest_acknowledgement(connection: Any, order_id: str, step_id: str) -> Any | None:
        """Read the newest acknowledgement without discarding earlier evidence."""
        return connection.execute(
            "SELECT * FROM work_instruction_acknowledgements "
            "WHERE order_id=? AND route_step_id=? "
            "ORDER BY rowid DESC LIMIT 1",
            (order_id, step_id),
        ).fetchone()

    def next_for_order(self, order_id: str) -> dict[str, Any]:
        """Return the next step's controlled text and whether acceptance is current."""
        with self.database.read() as connection:
            order = self._require_order(connection, order_id)
            if order["state"] not in {"RELEASED", "IN_PROGRESS"}:
                raise Conflict("Work instructions are available after order release")
            if order["material_status"] != "COMPLETE":
                raise Conflict("Issue the released BOM before opening operation instructions")
            step = self._next_step(connection, order)
            if step is None:
                return {
                    "required": False,
                    "complete": True,
                    "order_code": order["order_code"],
                }
            if not step["instruction_id"]:
                return {
                    "required": False,
                    "complete": False,
                    "step_code": step["code"],
                    "station_code": step["station_code"],
                    "message": "This route step has no linked work instruction.",
                }
            instruction = connection.execute(
                "SELECT * FROM work_instructions WHERE id=?",
                (step["instruction_id"],),
            ).fetchone()
            if instruction is None:
                raise Conflict("The route references a missing work instruction")
            if not instruction["approved"]:
                raise Conflict("The current route instruction is not approved")
            operator = self._scheduled_operator(connection, order, step)
            digest = self.content_digest(instruction)
            previous = self._latest_acknowledgement(connection, order_id, step["id"])
            current = bool(
                previous
                and previous["instruction_id"] == instruction["id"]
                and previous["instruction_revision"] == instruction["revision"]
                and previous["content_digest"] == digest
                and previous["operator_id"] == operator["id"]
            )
            return {
                "required": True,
                "complete": False,
                "acknowledged": current,
                "step_id": step["id"],
                "step_code": step["code"],
                "step_name": step["name"],
                "station_code": step["station_code"],
                "instruction_id": instruction["id"],
                "instruction_code": instruction["code"],
                "title": instruction["title"],
                "revision": instruction["revision"],
                "content": instruction["content"],
                "safety_notes": instruction["safety_notes"],
                "operator_code": operator["employee_code"],
                "content_digest": digest,
                "acknowledged_at": previous["acknowledged_at"] if current else None,
            }

    def acknowledge(
        self,
        order_id: str,
        payload: dict[str, Any],
        actor: str,
    ) -> dict[str, Any]:
        """Persist acceptance for the exact next instruction, revision and operator."""
        if payload.get("acknowledge") is not True:
            raise DomainError("Explicit instruction acknowledgement is required")
        with self.database.transaction() as connection:
            order = self._require_order(connection, order_id)
            if order["state"] not in {"RELEASED", "IN_PROGRESS"}:
                raise Conflict("Only a released work order can acknowledge instructions")
            if order["material_status"] != "COMPLETE":
                raise Conflict("Issue the released BOM before acknowledging instructions")
            open_nc = connection.execute(
                "SELECT COUNT(*) FROM nonconformities "
                "WHERE order_id=? AND state!='CLOSED'",
                (order_id,),
            ).fetchone()[0]
            if open_nc:
                raise Conflict("Resolve open nonconformities before continuing instruction review")
            step = self._next_step(connection, order)
            if step is None:
                raise Conflict("All routing steps are already complete")
            if not step["instruction_id"]:
                raise Conflict("The next routing step does not require an instruction")
            instruction = connection.execute(
                "SELECT * FROM work_instructions WHERE id=?",
                (step["instruction_id"],),
            ).fetchone()
            if instruction is None or not instruction["approved"]:
                raise Conflict("The current route instruction must be approved")
            if str(payload.get("instruction_id", "")) != instruction["id"]:
                raise Conflict("The submitted instruction is not linked to the next route step")
            if str(payload.get("revision", "")) != instruction["revision"]:
                raise Conflict("The submitted instruction revision is no longer current")
            operator = self._scheduled_operator(connection, order, step)
            if str(payload.get("operator_code", "")) != operator["employee_code"]:
                raise Conflict("Acknowledgement must match the qualified scheduled operator")
            digest = self.content_digest(instruction)
            latest = self._latest_acknowledgement(connection, order_id, step["id"])
            if (
                latest
                and latest["instruction_id"] == instruction["id"]
                and latest["instruction_revision"] == instruction["revision"]
                and latest["content_digest"] == digest
                and latest["operator_id"] == operator["id"]
            ):
                return {
                    "id": latest["id"],
                    "order_id": order_id,
                    "step_code": step["code"],
                    "instruction_code": instruction["code"],
                    "revision": instruction["revision"],
                    "operator_code": operator["employee_code"],
                    "acknowledged_at": latest["acknowledged_at"],
                    "idempotent_replay": True,
                }
            identity = secrets.token_hex(16)
            stamp = utc_now()
            connection.execute(
                "INSERT INTO work_instruction_acknowledgements("
                "id,order_id,route_step_id,instruction_id,operator_id,"
                "instruction_revision,content_digest,acknowledged_by,acknowledged_at"
                ") VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    identity,
                    order_id,
                    step["id"],
                    instruction["id"],
                    operator["id"],
                    instruction["revision"],
                    digest,
                    actor,
                    stamp,
                ),
            )
            result = {
                "id": identity,
                "order_id": order_id,
                "step_code": step["code"],
                "instruction_code": instruction["code"],
                "revision": instruction["revision"],
                "operator_code": operator["employee_code"],
                "acknowledged_at": stamp,
                "idempotent_replay": False,
            }
            self._audit(connection, actor, result, digest)
            return result

    def history(self, order_id: str) -> list[dict[str, Any]]:
        """List immutable instruction acknowledgements for one order."""
        with self.database.read() as connection:
            self._require_order(connection, order_id)
            return rows_dict(connection.execute(
                "SELECT a.id,a.instruction_revision,a.content_digest,a.acknowledged_by,"
                "a.acknowledged_at,r.code AS step_code,r.name AS step_name,"
                "w.code AS instruction_code,w.title,o.employee_code AS operator_code "
                "FROM work_instruction_acknowledgements a "
                "JOIN routing_steps r ON r.id=a.route_step_id "
                "JOIN work_instructions w ON w.id=a.instruction_id "
                "JOIN operators o ON o.id=a.operator_id "
                "WHERE a.order_id=? ORDER BY a.acknowledged_at,a.id",
                (order_id,),
            ).fetchall())

    def _audit(
        self,
        connection: Any,
        actor: str,
        result: dict[str, Any],
        digest: str,
    ) -> None:
        """Write an audit event in the same transaction as the acceptance row."""
        details = {
            "step_code": result["step_code"],
            "instruction_code": result["instruction_code"],
            "revision": result["revision"],
            "operator_code": result["operator_code"],
            "content_digest": digest,
        }
        connection.execute(
            "INSERT INTO audit_events("
            "id,actor,action,entity_type,entity_id,details_json,occurred_at"
            ") VALUES(?,?,?,?,?,?,?)",
            (
                secrets.token_hex(16),
                actor,
                "work_instruction.acknowledged",
                "work_instruction_acknowledgement",
                result["id"],
                json.dumps(details, sort_keys=True, separators=(",", ":")),
                result["acknowledged_at"],
            ),
        )
