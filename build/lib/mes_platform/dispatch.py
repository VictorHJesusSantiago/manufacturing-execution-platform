"""Finite-capacity dispatch planning for scheduled work-order operations."""

from __future__ import annotations

import json
import secrets
from datetime import date, datetime
from typing import Any

from .database import Database, rows_dict
from .validation import Conflict, DomainError, NotFound, code, integer, parse_date, utc_now


SKILL_BY_MACHINE = {
    "CNC": "CNC",
    "ASSEMBLY": "ASSEMBLY",
    "TEST_BENCH": "QUALITY_BENCH",
}
ACTIVE_ASSIGNMENT_STATES = {"PLANNED", "RELEASED"}


class DispatchService:
    """Plan route work inside shift capacity and prevent resource collisions."""

    def __init__(self, database: Database):
        self.database = database

    @staticmethod
    def _time(value: Any, field: str) -> str:
        """Normalize a local shift time and reject ambiguous timestamp values."""
        if not isinstance(value, str) or len(value) != 5:
            raise DomainError(f"{field} must use HH:MM local shift time")
        try:
            parsed = datetime.strptime(value, "%H:%M")
        except ValueError:
            raise DomainError(f"{field} must use HH:MM local shift time") from None
        if parsed.strftime("%H:%M") != value:
            raise DomainError(f"{field} must use zero-padded HH:MM")
        return value

    @staticmethod
    def _identity() -> str:
        """Create an opaque local assignment identifier."""
        return secrets.token_hex(16)

    @staticmethod
    def _load_assignment(connection: Any, assignment_id: str) -> Any:
        """Resolve an assignment using a fixed parameterized query."""
        row = connection.execute(
            "SELECT a.*,w.order_code,w.state AS order_state,w.planned_quantity,"
            "s.code AS station_code,sh.code AS shift_code,"
            "o.employee_code,o.display_name AS operator_name "
            "FROM dispatch_assignments a "
            "JOIN work_orders w ON w.id=a.order_id "
            "JOIN stations s ON s.id=a.station_id "
            "JOIN shifts sh ON sh.id=a.shift_id "
            "JOIN operators o ON o.id=a.operator_id WHERE a.id=?",
            (assignment_id,),
        ).fetchone()
        if row is None:
            raise NotFound("Dispatch assignment was not found")
        return row

    @staticmethod
    def _validate_order_step(connection: Any, order: Any, sequence: int, station: Any) -> Any:
        """Require a route sequence and station belonging to the order revision."""
        route = connection.execute(
            "SELECT r.*,s.machine_type FROM routing_steps r "
            "JOIN stations s ON s.code=r.station_code "
            "WHERE r.product_id=? AND r.revision=? AND r.sequence=?",
            (order["product_id"], order["revision"], sequence),
        ).fetchone()
        if route is None:
            raise Conflict("The requested route sequence is not part of this order revision")
        if route["station_code"] != station["code"]:
            raise Conflict("The dispatch station does not match the selected route operation")
        return route

    @staticmethod
    def _resolve_operator(
        connection: Any,
        operator_code: str,
        shift: Any,
        station: Any,
        work_date: str,
        machine_type: str,
    ) -> Any:
        """Check an active skill and a scheduled station assignment for the date."""
        operator = connection.execute(
            "SELECT * FROM operators WHERE employee_code=? AND active=1",
            (operator_code,),
        ).fetchone()
        if operator is None:
            raise NotFound("Active operator was not found")
        schedule = connection.execute(
            "SELECT 1 FROM operator_schedules WHERE operator_id=? AND shift_id=? "
            "AND station_code=? AND work_date=? AND status='ASSIGNED'",
            (operator["id"], shift["id"], station["code"], work_date),
        ).fetchone()
        if schedule is None:
            raise Conflict("The operator is not assigned to this station and shift on that date")
        required_skill = SKILL_BY_MACHINE.get(machine_type)
        skills = json.loads(operator["skills_json"])
        if required_skill and required_skill not in skills:
            raise Conflict(f"Operator {operator_code} lacks the {required_skill} skill")
        return operator

    @staticmethod
    def _check_shift_window(start: str, end: str, shift: Any) -> None:
        """Keep the full operation interval inside one non-overnight shift."""
        if shift["starts_at"] >= shift["ends_at"]:
            raise Conflict("Overnight shifts require an explicit next-day scheduling policy")
        if not (shift["starts_at"] <= start < end <= shift["ends_at"]):
            raise Conflict("The dispatch interval must fit inside the selected shift")

    @staticmethod
    def _check_capacity(
        connection: Any,
        shift_id: str,
        work_date: str,
        quantity: int,
        exclude_id: str | None = None,
    ) -> None:
        """Limit scheduled quantities to the configured units for one shift."""
        shift = connection.execute(
            "SELECT capacity_units FROM shifts WHERE id=?",
            (shift_id,),
        ).fetchone()
        if shift is None:
            raise NotFound("Shift was not found")
        sql = (
            "SELECT COALESCE(SUM(w.planned_quantity),0) "
            "FROM dispatch_assignments a JOIN work_orders w ON w.id=a.order_id "
            "WHERE a.shift_id=? AND a.work_date=? AND a.state IN ('PLANNED','RELEASED')"
        )
        params: list[Any] = [shift_id, work_date]
        if exclude_id:
            sql += " AND a.id<>?"
            params.append(exclude_id)
        planned = int(connection.execute(sql, params).fetchone()[0])
        if planned + quantity > int(shift["capacity_units"]):
            raise Conflict(
                f"Shift capacity exceeded: {planned} units are scheduled and "
                f"{quantity} more were requested"
            )

    @staticmethod
    def _check_resource_conflicts(
        connection: Any,
        station_id: str,
        operator_id: str,
        shift_id: str,
        work_date: str,
        start: str,
        end: str,
        exclude_id: str | None = None,
    ) -> None:
        """Reject overlapping use of a station or operator in the same shift."""
        sql = (
            "SELECT a.id,a.planned_start,a.planned_end,s.code AS station_code,"
            "o.employee_code FROM dispatch_assignments a "
            "JOIN stations s ON s.id=a.station_id "
            "JOIN operators o ON o.id=a.operator_id "
            "WHERE a.work_date=? AND a.shift_id=? "
            "AND a.state IN ('PLANNED','RELEASED') "
            "AND a.planned_start<? AND a.planned_end>?"
        )
        params: list[Any] = [work_date, shift_id, end, start]
        if exclude_id:
            sql += " AND a.id<>?"
            params.append(exclude_id)
        conflicts = connection.execute(sql, params).fetchall()
        for row in conflicts:
            if row["station_code"] == connection.execute(
                "SELECT code FROM stations WHERE id=?", (station_id,),
            ).fetchone()[0]:
                raise Conflict(
                    f"Station is already dispatched from {row['planned_start']} "
                    f"to {row['planned_end']}"
                )
            if row["employee_code"] == connection.execute(
                "SELECT employee_code FROM operators WHERE id=?", (operator_id,),
            ).fetchone()[0]:
                raise Conflict(
                    f"Operator is already dispatched from {row['planned_start']} "
                    f"to {row['planned_end']}"
                )

    def _validate_existing(self, connection: Any, assignment: Any) -> None:
        """Recheck mutable schedule facts immediately before publishing."""
        order = connection.execute(
            "SELECT * FROM work_orders WHERE id=?", (assignment["order_id"],),
        ).fetchone()
        station = connection.execute(
            "SELECT * FROM stations WHERE id=?", (assignment["station_id"],),
        ).fetchone()
        shift = connection.execute(
            "SELECT * FROM shifts WHERE id=?", (assignment["shift_id"],),
        ).fetchone()
        operator = self._resolve_operator(
            connection,
            assignment["employee_code"],
            shift,
            station,
            assignment["work_date"],
            station["machine_type"],
        )
        self._validate_order_step(
            connection, order, int(assignment["route_sequence"]), station,
        )
        self._check_shift_window(
            assignment["planned_start"], assignment["planned_end"], shift,
        )
        self._check_resource_conflicts(
            connection, assignment["station_id"], operator["id"],
            assignment["shift_id"], assignment["work_date"],
            assignment["planned_start"], assignment["planned_end"],
            assignment["id"],
        )
        self._check_capacity(
            connection, assignment["shift_id"], assignment["work_date"],
            int(order["planned_quantity"]), assignment["id"],
        )

    def create(self, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Persist one planned route operation after all resource checks pass."""
        order_code = code(payload.get("order_code"), "order_code")
        station_code = code(payload.get("station_code"), "station_code")
        operator_code = code(payload.get("operator_code"), "operator_code")
        shift_code = code(payload.get("shift_code"), "shift_code")
        work_date = parse_date(payload.get("work_date"), "work_date")
        route_sequence = integer(payload.get("route_sequence"), "route_sequence", 1, 1000)
        start = self._time(payload.get("planned_start"), "planned_start")
        end = self._time(payload.get("planned_end"), "planned_end")
        if end <= start:
            raise DomainError("planned_end must be later than planned_start")
        with self.database.transaction() as connection:
            order = connection.execute(
                "SELECT * FROM work_orders WHERE order_code=?", (order_code,),
            ).fetchone()
            if order is None:
                raise NotFound("Work order was not found")
            if order["state"] != "DRAFT":
                raise Conflict("Only draft work orders may receive a dispatch plan")
            duplicate = connection.execute(
                "SELECT id FROM dispatch_assignments WHERE order_id=? "
                "AND route_sequence=? AND work_date=?",
                (order["id"], route_sequence, work_date),
            ).fetchone()
            if duplicate is not None:
                raise Conflict("This order route operation already has a dispatch slot for that date")
            station = connection.execute(
                "SELECT * FROM stations WHERE code=?", (station_code,),
            ).fetchone()
            shift = connection.execute(
                "SELECT * FROM shifts WHERE code=? AND active=1", (shift_code,),
            ).fetchone()
            if station is None:
                raise NotFound("Station was not found")
            if shift is None:
                raise NotFound("Active shift was not found")
            route = self._validate_order_step(
                connection, order, route_sequence, station,
            )
            operator = self._resolve_operator(
                connection, operator_code, shift, station,
                work_date, route["machine_type"],
            )
            self._check_shift_window(start, end, shift)
            self._check_resource_conflicts(
                connection, station["id"], operator["id"], shift["id"],
                work_date, start, end,
            )
            self._check_capacity(
                connection, shift["id"], work_date, int(order["planned_quantity"]),
            )
            identity = self._identity()
            stamp = utc_now()
            connection.execute(
                "INSERT INTO dispatch_assignments("
                "id,order_id,route_sequence,work_date,shift_id,station_id,"
                "operator_id,planned_start,planned_end,state,created_by,created_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,'PLANNED',?,?)",
                (
                    identity, order["id"], route_sequence, work_date,
                    shift["id"], station["id"], operator["id"],
                    start, end, actor, stamp,
                ),
            )
            result = {
                "id": identity,
                "order_code": order_code,
                "route_sequence": route_sequence,
                "step_code": route["code"],
                "work_date": work_date,
                "shift_code": shift_code,
                "station_code": station_code,
                "operator_code": operator_code,
                "planned_start": start,
                "planned_end": end,
                "state": "PLANNED",
            }
            self._transition(connection, actor, identity, None, "PLANNED", "Dispatch slot planned")
            self._audit(connection, actor, identity, "dispatch.planned", result)
            return result

    def release(self, assignment_id: str, actor: str) -> dict[str, Any]:
        """Publish a planned slot after revalidating capacity and resources."""
        with self.database.transaction() as connection:
            assignment = self._load_assignment(connection, assignment_id)
            if assignment["state"] != "PLANNED":
                raise Conflict("Only planned dispatch assignments can be released")
            if assignment["order_state"] != "DRAFT":
                raise Conflict("The work order must remain in draft until dispatch release")
            self._validate_existing(connection, assignment)
            stamp = utc_now()
            connection.execute(
                "UPDATE dispatch_assignments SET state='RELEASED',released_at=? WHERE id=?",
                (stamp, assignment_id),
            )
            result = {
                "id": assignment_id,
                "order_code": assignment["order_code"],
                "state": "RELEASED",
                "released_at": stamp,
            }
            self._transition(
                connection, actor, assignment_id, "PLANNED", "RELEASED",
                "Schedule and resource checks passed",
            )
            self._audit(connection, actor, assignment_id, "dispatch.released", result)
            return result

    def cancel(self, assignment_id: str, actor: str, reason: str) -> dict[str, Any]:
        """Cancel a slot only while its linked order has not started production."""
        note = reason.strip()
        if not note or len(note) > 400:
            raise DomainError("reason must contain 1 to 400 characters")
        with self.database.transaction() as connection:
            assignment = self._load_assignment(connection, assignment_id)
            if assignment["state"] not in ACTIVE_ASSIGNMENT_STATES:
                raise Conflict("Only active dispatch assignments can be cancelled")
            if assignment["order_state"] != "DRAFT":
                raise Conflict("Dispatch cannot be cancelled after order release")
            stamp = utc_now()
            previous = str(assignment["state"])
            connection.execute(
                "UPDATE dispatch_assignments SET state='CANCELLED',cancelled_at=? WHERE id=?",
                (stamp, assignment_id),
            )
            result = {
                "id": assignment_id,
                "order_code": assignment["order_code"],
                "state": "CANCELLED",
                "cancelled_at": stamp,
                "reason": note,
            }
            self._transition(
                connection, actor, assignment_id, previous, "CANCELLED", note,
            )
            self._audit(connection, actor, assignment_id, "dispatch.cancelled", result)
            return result

    def list_assignments(self, work_date: str | None = None) -> list[dict[str, Any]]:
        """List persisted slots in chronological order with route and people context."""
        normalized_date = parse_date(work_date, "work_date") if work_date else None
        query = (
            "SELECT a.id,a.work_date,a.route_sequence,a.planned_start,a.planned_end,"
            "a.state,a.created_by,a.created_at,a.released_at,a.cancelled_at,"
            "w.order_code,w.product_id,w.revision,w.planned_quantity,"
            "r.code AS step_code,r.name AS step_name,s.code AS station_code,"
            "o.employee_code,o.display_name AS operator_name,sh.code AS shift_code "
            "FROM dispatch_assignments a "
            "JOIN work_orders w ON w.id=a.order_id "
            "JOIN routing_steps r ON r.product_id=w.product_id "
            "AND r.revision=w.revision AND r.sequence=a.route_sequence "
            "JOIN stations s ON s.id=a.station_id "
            "JOIN operators o ON o.id=a.operator_id "
            "JOIN shifts sh ON sh.id=a.shift_id"
        )
        parameters: tuple[Any, ...] = ()
        if normalized_date:
            query += " WHERE a.work_date=?"
            parameters = (normalized_date,)
        query += " ORDER BY a.work_date,a.shift_id,a.planned_start,a.route_sequence"
        with self.database.read() as connection:
            return rows_dict(connection.execute(query, parameters).fetchall())

    @staticmethod
    def _transition(
        connection: Any,
        actor: str,
        assignment_id: str,
        before: str | None,
        after: str,
        reason: str,
    ) -> None:
        """Persist every schedule lifecycle edge with its author and reason."""
        connection.execute(
            "INSERT INTO state_transitions("
            "id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at"
            ") VALUES(?,?,?,?,?,?,?,?)",
            (
                secrets.token_hex(16), "dispatch_assignment", assignment_id,
                before, after, actor, reason, utc_now(),
            ),
        )

    @staticmethod
    def _audit(
        connection: Any,
        actor: str,
        assignment_id: str,
        action: str,
        details: dict[str, Any],
    ) -> None:
        """Commit a useful event record alongside the schedule mutation."""
        connection.execute(
            "INSERT INTO audit_events("
            "id,actor,action,entity_type,entity_id,details_json,occurred_at"
            ") VALUES(?,?,?,?,?,?,?)",
            (
                secrets.token_hex(16), actor, action, "dispatch_assignment",
                assignment_id, json.dumps(details, sort_keys=True), utc_now(),
            ),
        )
