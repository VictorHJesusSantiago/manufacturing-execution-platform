"""MES/QMS/PLM application workflows with transactional genealogy and audit history."""

from __future__ import annotations

import json
import secrets
from datetime import date, timedelta
from typing import Any

from .database import Database, row_dict, rows_dict
from .oee import OeeService
from .simulator import MachineSimulator, MaintenanceConnector, TelemetryConnector
from .work_instructions import WorkInstructionService
from .validation import (
    Conflict, DomainError, NotFound, choice, code, integer, number, optional_text,
    parse_date, text, utc_now, validate_measurement, validate_work_order_payload,
)


class ManufacturingService:
    """Own business transitions and transaction boundaries for manufacturing."""

    def __init__(self, database: Database, seed: int = 73):
        self.database = database
        self.machine = MachineSimulator(seed)
        self.telemetry = TelemetryConnector()
        self.maintenance = MaintenanceConnector()
        self.oee = OeeService(database)
        self.instructions = WorkInstructionService(database)

    @staticmethod
    def _identity() -> str:
        """Create unguessable record identifiers independent from display codes."""
        return secrets.token_hex(16)

    @staticmethod
    def _json(value: Any) -> str:
        """Serialize audit snapshots with stable ordering and compact separators."""
        return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)

    def _audit(
        self, connection: Any, actor: str, action: str, entity_type: str,
        entity_id: str, details: dict[str, Any] | None = None,
        before: dict[str, Any] | None = None, after: dict[str, Any] | None = None,
    ) -> None:
        """Append an immutable audit row inside the caller's business transaction."""
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,before_json,after_json,details_json,occurred_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (self._identity(), actor, action, entity_type, entity_id,
             self._json(before) if before is not None else None,
             self._json(after) if after is not None else None,
             self._json(details or {}), utc_now()),
        )

    def _transition(
        self, connection: Any, actor: str, entity_type: str, entity_id: str,
        from_state: str | None, to_state: str, reason: str,
    ) -> None:
        """Record every domain state transition with actor, reason and timestamp."""
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (self._identity(), entity_type, entity_id, from_state, to_state, actor, reason, utc_now()),
        )

    def _require_row(self, connection: Any, table: str, key: str, value: str, label: str) -> Any:
        """Load a row using only fixed internal table and column names."""
        allowed = {"products", "stations", "operators", "shifts", "work_orders", "lots",
                   "nonconformities", "capa_actions", "maintenance_tickets", "engineering_changes"}
        if table not in allowed:
            raise RuntimeError("Unsupported internal lookup table")
        row = connection.execute(f"SELECT * FROM {table} WHERE {key}=?", (value,)).fetchone()
        if row is None:
            raise NotFound(f"{label} was not found")
        return row

    def create_order(self, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Create a draft production order and its linked quality-controlled lot."""
        normalized = validate_work_order_payload(payload)
        with self.database.transaction() as connection:
            product = self._require_row(connection, "products", "code", normalized["product_code"], "Product")
            station = self._require_row(connection, "stations", "code", normalized["station_code"], "Station")
            operator = self._require_row(connection, "operators", "employee_code", normalized["operator_code"], "Operator")
            shift = self._require_row(connection, "shifts", "code", normalized["shift_code"], "Shift")
            if not product["active"] or not operator["active"] or not shift["active"]:
                raise Conflict("Product, operator and shift must be active")
            if station["state"] not in {"READY", "IDLE"}:
                raise Conflict("The selected station is not available for a new order")
            first_step = connection.execute(
                "SELECT station_code FROM routing_steps WHERE product_id=? AND revision=? ORDER BY sequence LIMIT 1",
                (product["id"], product["current_revision"]),
            ).fetchone()
            if first_step is None or first_step["station_code"] != station["code"]:
                raise Conflict("Starting station must match the first operation in the released routing")
            skills = json.loads(operator["skills_json"])
            required_skill = {"CNC": "CNC", "ASSEMBLY": "ASSEMBLY", "TEST_BENCH": "QUALITY_BENCH"}.get(station["machine_type"])
            if required_skill and required_skill not in skills:
                raise Conflict(f"Operator {operator['employee_code']} is not qualified for {station['machine_type']}")
            assignment = connection.execute(
                "SELECT id FROM operator_schedules WHERE operator_id=? AND shift_id=? AND station_code=? "
                "AND work_date=? AND status='ASSIGNED'",
                (operator["id"], shift["id"], station["code"], date.today().isoformat()),
            ).fetchone()
            if assignment is None:
                raise Conflict("The selected operator is not scheduled at this station for the selected shift today")
            code_value = f"MO-{date.today().year}-{secrets.token_hex(3).upper()}"
            order_id, lot_id = self._identity(), self._identity()
            stamp = utc_now()
            connection.execute(
                "INSERT INTO work_orders(id,order_code,product_id,revision,planned_quantity,state,shift_id,station_id,operator_id,priority,created_at,created_by) "
                "VALUES(?,?,?,?,?,'DRAFT',?,?,?,?,?,?)",
                (order_id, code_value, product["id"], product["current_revision"], normalized["quantity"],
                 shift["id"], station["id"], operator["id"], normalized["priority"], stamp, actor),
            )
            lot_code = f"LOT-{code_value.removeprefix('MO-')}"
            connection.execute(
                "INSERT INTO lots(id,lot_code,order_id,state,quantity,created_at) VALUES(?,?,?,'DRAFT',?,?)",
                (lot_id, lot_code, order_id, normalized["quantity"], stamp),
            )
            order = {"id": order_id, "order_code": code_value, "product_code": product["code"],
                     "revision": product["current_revision"], "planned_quantity": normalized["quantity"],
                     "state": "DRAFT", "lot_code": lot_code, "shift_code": shift["code"],
                     "station_code": station["code"], "operator_code": operator["employee_code"]}
            self._transition(connection, actor, "work_order", order_id, None, "DRAFT", "Order created")
            self._transition(connection, actor, "lot", lot_id, None, "DRAFT", "Lot created with order")
            self._audit(connection, actor, "order.created", "work_order", order_id, after=order)
            return order

    def release_order(self, order_id: str, actor: str) -> dict[str, Any]:
        """Release a draft only after engineering, material, schedule and station checks."""
        with self.database.transaction() as connection:
            order = self._require_row(connection, "work_orders", "id", order_id, "Work order")
            if order["state"] != "DRAFT":
                raise Conflict("Only a draft work order can be released")
            pending_dispatch = connection.execute(
                "SELECT id FROM dispatch_assignments WHERE order_id=? AND state='PLANNED' LIMIT 1",
                (order_id,),
            ).fetchone()
            if pending_dispatch is not None:
                raise Conflict("Release or cancel every planned dispatch slot before releasing the order")
            product = self._require_row(connection, "products", "id", order["product_id"], "Product")
            revision = connection.execute(
                "SELECT * FROM engineering_revisions WHERE product_id=? AND revision=? AND status='RELEASED'",
                (product["id"], order["revision"]),
            ).fetchone()
            if revision is None:
                raise Conflict("The order's engineering revision is not released")
            steps = connection.execute(
                "SELECT * FROM routing_steps WHERE product_id=? AND revision=? ORDER BY sequence",
                (product["id"], order["revision"]),
            ).fetchall()
            if not steps:
                raise Conflict("The product has no released routing")
            requirements = connection.execute(
                "SELECT item_code,item_name,SUM(quantity*(1+scrap_rate))*? AS required,unit "
                "FROM bom_items WHERE product_id=? AND revision=? GROUP BY item_code,item_name,unit",
                (order["planned_quantity"], product["id"], order["revision"]),
            ).fetchall()
            shortage: list[str] = []
            for item in requirements:
                available = connection.execute(
                    "SELECT COALESCE(SUM(quantity_available),0) FROM material_lots "
                    "WHERE item_code=? AND quality_status='RELEASED' AND (expiry_at IS NULL OR expiry_at>=date('now')) "
                    "AND NOT EXISTS (SELECT 1 FROM inventory_cycle_counts c "
                    "WHERE c.material_lot_id=material_lots.id AND c.state='OPEN')",
                    (item["item_code"],),
                ).fetchone()[0]
                if float(available) + 1e-8 < float(item["required"]):
                    shortage.append(f"{item['item_code']} needs {item['required']:g} {item['unit']}, has {available:g}")
            if shortage:
                raise Conflict("Insufficient released material: " + "; ".join(shortage))
            station = self._require_row(connection, "stations", "id", order["station_id"], "Station")
            if station["state"] not in {"READY", "IDLE"}:
                raise Conflict("Station must be ready before order release")
            stamp = utc_now()
            connection.execute("UPDATE work_orders SET state='RELEASED',released_at=? WHERE id=?", (stamp, order_id))
            lot = self._require_row(connection, "lots", "order_id", order_id, "Lot")
            connection.execute("UPDATE lots SET state='IN_PROCESS' WHERE id=?", (lot["id"],))
            self._transition(connection, actor, "work_order", order_id, "DRAFT", "RELEASED", "Release checks passed")
            self._transition(connection, actor, "lot", lot["id"], "DRAFT", "IN_PROCESS", "Production order released")
            released = {"id": order_id, "order_code": order["order_code"], "state": "RELEASED",
                        "released_at": stamp, "required_material_lines": len(requirements)}
            self._audit(connection, actor, "order.released", "work_order", order_id,
                        details={"revision": order["revision"], "material_lines": len(requirements)}, after=released)
            return released

    def consume_materials(self, order_id: str, actor: str) -> dict[str, Any]:
        """Issue FIFO released inventory lots against the order's effective BOM."""
        with self.database.transaction() as connection:
            order = self._require_row(connection, "work_orders", "id", order_id, "Work order")
            if order["state"] not in {"RELEASED", "IN_PROGRESS"}:
                raise Conflict("Materials can be consumed only for a released order")
            if order["material_status"] == "COMPLETE":
                raise Conflict("BOM material has already been fully consumed")
            bom = connection.execute(
                "SELECT * FROM bom_items WHERE product_id=? AND revision=? ORDER BY item_code",
                (order["product_id"], order["revision"]),
            ).fetchall()
            results: list[dict[str, Any]] = []
            for item in bom:
                required = float(item["quantity"]) * int(order["planned_quantity"]) * (1 + float(item["scrap_rate"]))
                lots = connection.execute(
                    "SELECT * FROM material_lots WHERE item_code=? AND quality_status='RELEASED' "
                    "AND (expiry_at IS NULL OR expiry_at>=date('now')) AND quantity_available>0 "
                    "AND NOT EXISTS (SELECT 1 FROM inventory_cycle_counts c "
                    "WHERE c.material_lot_id=material_lots.id AND c.state='OPEN') "
                    "ORDER BY received_at,lot_code", (item["item_code"],),
                ).fetchall()
                remaining = required
                for material in lots:
                    take = min(remaining, float(material["quantity_available"]))
                    if take <= 0:
                        continue
                    connection.execute(
                        "UPDATE material_lots SET quantity_available=quantity_available-? WHERE id=?",
                        (take, material["id"]),
                    )
                    movement_at = utc_now()
                    connection.execute(
                        "INSERT INTO inventory_movements(id,material_lot_id,order_id,movement_type,quantity,"
                        "quantity_before,quantity_after,from_location,to_location,reason,actor,occurred_at) "
                        "VALUES(?,?,?,'ORDER_ISSUE',?,?,?,?,?,?,?,?)",
                        (self._identity(), material["id"], order_id, take, material["quantity_available"],
                         float(material["quantity_available"]) - take, material["location"],
                         material["location"], f"Material issued to {order['order_code']}", actor, movement_at),
                    )
                    consumption_id = self._identity()
                    connection.execute(
                        "INSERT INTO consumptions(id,order_id,material_lot_id,item_code,quantity,unit,operator_id,consumed_at) VALUES(?,?,?,?,?,?,?,?)",
                        (consumption_id, order_id, material["id"], item["item_code"], take, item["unit"], order["operator_id"], utc_now()),
                    )
                    results.append({"item_code": item["item_code"], "material_lot": material["lot_code"], "quantity": take, "unit": item["unit"]})
                    remaining -= take
                    if remaining <= 1e-8:
                        break
                if remaining > 1e-8:
                    raise Conflict(f"Insufficient released inventory for {item['item_code']}; transaction was rolled back")
            connection.execute("UPDATE work_orders SET material_status='COMPLETE' WHERE id=?", (order_id,))
            self._audit(connection, actor, "materials.consumed", "work_order", order_id,
                        details={"issue_count": len(results), "quantity_by_item": self._sum_issues(results)})
            return {"order_code": order["order_code"], "state": "COMPLETE", "issues": results}

    @staticmethod
    def _sum_issues(issues: list[dict[str, Any]]) -> dict[str, float]:
        """Aggregate split FIFO issues for concise audit and UI summaries."""
        totals: dict[str, float] = {}
        for issue in issues:
            totals[issue["item_code"]] = totals.get(issue["item_code"], 0.0) + float(issue["quantity"])
        return {key: round(value, 4) for key, value in totals.items()}

    def simulate_next_operation(self, order_id: str, actor: str) -> dict[str, Any]:
        """Record one routing step using the local simulator and telemetry journal."""
        with self.database.transaction() as connection:
            order = self._require_row(connection, "work_orders", "id", order_id, "Work order")
            if order["state"] not in {"RELEASED", "IN_PROGRESS"}:
                raise Conflict("Machine simulation requires a released order")
            if order["material_status"] != "COMPLETE":
                raise Conflict("Consume the released BOM before starting machine operations")
            if connection.execute("SELECT COUNT(*) FROM nonconformities WHERE order_id=? AND state!='CLOSED'", (order_id,)).fetchone()[0]:
                raise Conflict("Resolve and reinspect open nonconformities before continuing production")
            product_steps = connection.execute(
                "SELECT r.*,s.id AS station_id,s.code AS station_code,s.state AS station_state,s.name AS station_name,s.machine_type AS machine_type "
                "FROM routing_steps r JOIN stations s ON s.code=r.station_code "
                "WHERE r.product_id=? AND r.revision=? ORDER BY r.sequence",
                (order["product_id"], order["revision"]),
            ).fetchall()
            completed = connection.execute(
                "SELECT route_step_id FROM operation_records WHERE order_id=? AND status='COMPLETED'", (order_id,)
            ).fetchall()
            done_ids = {row["route_step_id"] for row in completed}
            step = next((row for row in product_steps if row["id"] not in done_ids), None)
            if step is None:
                raise Conflict("All operations on this routing are already complete")
            station = {key: step[key] for key in step.keys()}
            if station["station_state"] not in {"READY", "IDLE"}:
                raise Conflict(f"Station {station['station_code']} is not ready")
            candidates = connection.execute(
                "SELECT o.* FROM operator_schedules os JOIN operators o ON o.id=os.operator_id "
                "WHERE os.shift_id=? AND os.station_code=? AND os.work_date=? AND os.status='ASSIGNED' AND o.active=1 "
                "ORDER BY CASE WHEN o.id=? THEN 0 ELSE 1 END,o.employee_code",
                (order["shift_id"], step["station_code"], date.today().isoformat(), order["operator_id"]),
            ).fetchall()
            skill_for_type = {"CNC": "CNC", "ASSEMBLY": "ASSEMBLY", "TEST_BENCH": "QUALITY_BENCH"}.get(station["machine_type"])
            op_user = next((candidate for candidate in candidates
                            if skill_for_type in json.loads(candidate["skills_json"])), None)
            if op_user is None:
                raise Conflict(f"No qualified operator is scheduled at {step['station_code']} on this shift")
            if step["instruction_id"]:
                acknowledged = connection.execute(
                    "SELECT * FROM work_instruction_acknowledgements "
                    "WHERE order_id=? AND route_step_id=? ORDER BY rowid DESC LIMIT 1",
                    (order_id, step["id"]),
                ).fetchone()
                if acknowledged is None:
                    raise Conflict("Read and acknowledge the current work instruction before simulating this operation")
                instruction = connection.execute(
                    "SELECT revision,content,safety_notes,approved FROM work_instructions WHERE id=?",
                    (step["instruction_id"],),
                ).fetchone()
                if instruction is None or not instruction["approved"]:
                    raise Conflict("The routing work instruction is not approved")
                if acknowledged["instruction_id"] != step["instruction_id"]:
                    raise Conflict("The acknowledged work instruction does not match this route step")
                if acknowledged["instruction_revision"] != instruction["revision"]:
                    raise Conflict("The acknowledged work instruction revision is no longer current")
                if acknowledged["content_digest"] != self.instructions.content_digest(instruction):
                    raise Conflict("The work instruction changed after acknowledgement; acknowledge the current revision")
                if acknowledged["operator_id"] != op_user["id"]:
                    raise Conflict("The scheduled operator differs from the instruction acknowledgement")
            generator = self.machine.simulate_operation(
                order["order_code"], step["code"], station, int(order["planned_quantity"]),
                float(step["ideal_cycle_seconds"]),
            )
            before_state = station["station_state"]
            start = self.machine.transition_envelope(station["station_code"], order["order_code"], before_state, "RUNNING", f"start {step['code']}")
            self._machine_transition(connection, station["station_id"], order_id, actor, start)
            operation_id = self._identity()
            connection.execute(
                "INSERT INTO operation_records(id,order_id,route_step_id,station_id,operator_id,status,started_at,completed_at,cycle_seconds,good_quantity,reject_quantity,simulator_event_id) VALUES(?,?,?,?,?,'COMPLETED',?,?,?,?,?,?)",
                (operation_id, order_id, step["id"], station["station_id"], op_user["id"],
                 generator.started_at, generator.completed_at, generator.cycle_seconds,
                 generator.good_quantity, generator.reject_quantity, generator.event_id),
            )
            self._transition(connection, actor, "operation", operation_id, None, "COMPLETED", "Machine step simulated and recorded")
            telemetry_rows = self.telemetry.record_operation(
                connection, station["station_id"], order_id, generator.measurements,
                generator.completed_at, {"simulator_event_id": generator.event_id, "step": step["code"]},
            )
            tickets = self.maintenance.inspect_measurements(
                connection, station["station_id"], station["station_code"], telemetry_rows, actor,
            )
            finish = self.machine.transition_envelope(station["station_code"], order["order_code"], "RUNNING", "READY", f"complete {step['code']}")
            self._machine_transition(connection, station["station_id"], order_id, actor, finish)
            next_state = "IN_PROGRESS"
            if order["state"] == "RELEASED":
                connection.execute("UPDATE work_orders SET state=? WHERE id=?", (next_state, order_id))
                self._transition(connection, actor, "work_order", order_id, "RELEASED", next_state, "First operation simulated")
            connection.execute(
                "UPDATE work_orders SET produced_quantity=? WHERE id=?",
                (min(int(order["planned_quantity"]), generator.good_quantity), order_id),
            )
            result = {
                "operation_id": operation_id, "step_code": step["code"], "operation": step["name"],
                "station_code": station["station_code"], "operator": op_user["display_name"],
                "state": "COMPLETED", "good_quantity": generator.good_quantity,
                "reject_quantity": generator.reject_quantity, "cycle_seconds": generator.cycle_seconds,
                "simulator_event_id": generator.event_id, "simulator_only": True,
                "telemetry": telemetry_rows, "maintenance_tickets": tickets,
            }
            self._audit(connection, actor, "operation.simulated", "operation", operation_id,
                        details={"order_id": order_id, "station_code": station["station_code"], "simulator_event_id": generator.event_id},
                        after=result)
            return result

    def _machine_transition(self, connection: Any, station_id: str, order_id: str, actor: str, event: dict[str, Any]) -> None:
        """Persist simulator transition, update displayed station state and audit it."""
        transition_id = self._identity()
        connection.execute(
            "INSERT INTO machine_transitions(id,station_id,order_id,from_state,to_state,cause,actor,transitioned_at,simulator_only) VALUES(?,?,?,?,?,?,?,?,1)",
            (transition_id, station_id, order_id, event["from_state"], event["to_state"], event["cause"], actor, event["observed_at"]),
        )
        connection.execute("UPDATE stations SET state=?,last_heartbeat=? WHERE id=?",
                           (event["to_state"], event["observed_at"], station_id))
        self._audit(connection, actor, "machine.state_transition", "station", station_id,
                    details={**event, "transition_id": transition_id})

    def record_downtime(self, order_id: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Record a categorized stop and link an optional simulated maintenance ticket."""
        category = choice(payload.get("category"), "category", {"BREAKDOWN", "CHANGEOVER", "MATERIAL", "QUALITY", "PLANNED", "OTHER"})
        reason = text(payload.get("reason"), "reason", 400)
        minutes = number(payload.get("minutes"), "minutes", 0.01, 24 * 60)
        with self.database.transaction() as connection:
            order = self._require_row(connection, "work_orders", "id", order_id, "Work order")
            if order["state"] not in {"RELEASED", "IN_PROGRESS"}:
                raise Conflict("Downtime can be recorded only for a released order")
            ticket_id = payload.get("maintenance_ticket_id")
            if ticket_id:
                self._require_row(connection, "maintenance_tickets", "id", str(ticket_id), "Maintenance ticket")
            identity = self._identity()
            stamp = utc_now()
            connection.execute(
                "INSERT INTO downtime_events(id,order_id,station_id,category,reason,minutes,maintenance_ticket_id,recorded_at,recorded_by) VALUES(?,?,?,?,?,?,?,?,?)",
                (identity, order_id, order["station_id"], category, reason, minutes, ticket_id, stamp, actor),
            )
            result = {"id": identity, "order_code": order["order_code"], "category": category,
                      "reason": reason, "minutes": minutes, "recorded_at": stamp}
            self._audit(connection, actor, "downtime.recorded", "downtime", identity, after=result)
            return result

    def record_inspection(self, order_id: str, payload: dict[str, Any], inspector_id: str, actor: str) -> dict[str, Any]:
        """Store a measured characteristic; a failure automatically holds its lot and opens an NC."""
        phase = choice(payload.get("phase"), "phase", {"IN_PROCESS", "FINAL", "REINSPECTION"})
        measured, lower, upper, characteristic = validate_measurement(
            payload.get("measured_value"), payload.get("lower_limit"), payload.get("upper_limit"), payload.get("characteristic")
        )
        notes = optional_text(payload.get("notes", ""), "notes", 400)
        with self.database.transaction() as connection:
            order = self._require_row(connection, "work_orders", "id", order_id, "Work order")
            if order["state"] not in {"RELEASED", "IN_PROGRESS"}:
                raise Conflict("Inspection requires an active production order")
            unresolved = int(connection.execute(
                "SELECT COUNT(*) FROM nonconformities WHERE order_id=? AND state IN ('OPEN','ACTION_REQUIRED')",
                (order_id,),
            ).fetchone()[0])
            verified = int(connection.execute(
                "SELECT COUNT(*) FROM nonconformities WHERE order_id=? AND state='ACTION_VERIFIED'",
                (order_id,),
            ).fetchone()[0])
            if unresolved:
                raise Conflict("Complete containment and CAPA verification before another final inspection")
            if phase == "REINSPECTION" and not verified:
                raise Conflict("Reinspection requires a verified corrective action")
            if phase == "IN_PROCESS" and verified:
                raise Conflict("Verified nonconformities must be checked with a reinspection")
            lot = self._require_row(connection, "lots", "order_id", order_id, "Lot")
            if phase == "FINAL":
                expected = connection.execute(
                    "SELECT COUNT(*) FROM routing_steps WHERE product_id=? AND revision=?",
                    (order["product_id"], order["revision"]),
                ).fetchone()[0]
                completed = connection.execute(
                    "SELECT COUNT(DISTINCT route_step_id) FROM operation_records WHERE order_id=? AND status='COMPLETED'",
                    (order_id,),
                ).fetchone()[0]
                if completed != expected:
                    raise Conflict("Complete every routing operation before final inspection")
            outcome = "PASS" if lower <= measured <= upper else "FAIL"
            identity, stamp = self._identity(), utc_now()
            connection.execute(
                "INSERT INTO inspections(id,order_id,lot_id,phase,characteristic,measured_value,lower_limit,upper_limit,outcome,inspector_id,notes,inspected_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (identity, order_id, lot["id"], phase, characteristic, measured, lower, upper, outcome, inspector_id, notes, stamp),
            )
            nc: dict[str, Any] | None = None
            if outcome == "FAIL":
                nc_id = self._identity()
                nc_code = f"NC-{date.today().year}-{secrets.token_hex(3).upper()}"
                defect = f"{characteristic} measured {measured:g}, limits {lower:g} to {upper:g}"
                connection.execute(
                    "INSERT INTO nonconformities(id,nc_code,order_id,lot_id,inspection_id,severity,state,defect,containment,opened_at) VALUES(?,?,?,?,?,'MAJOR','OPEN',?,?,?)",
                    (nc_id, nc_code, order_id, lot["id"], identity, defect,
                     "Lot automatically held; segregate all units from this order pending review.", stamp),
                )
                connection.execute("UPDATE inspections SET nc_id=? WHERE id=?", (nc_id, identity))
                if lot["state"] != "HOLD":
                    connection.execute("UPDATE lots SET state='HOLD',hold_reason=? WHERE id=?", (defect, lot["id"]))
                    self._transition(connection, actor, "lot", lot["id"], lot["state"], "HOLD", "Inspection failed")
                self._transition(connection, actor, "nonconformity", nc_id, None, "OPEN", "Inspection outside specification")
                nc = {"id": nc_id, "nc_code": nc_code, "severity": "MAJOR", "state": "OPEN", "defect": defect}
                self._audit(connection, actor, "quality.nonconformity_opened", "nonconformity", nc_id,
                            details={"inspection_id": identity, "order_id": order_id, "containment": "automatic lot hold"})
            else:
                verified = connection.execute(
                    "SELECT n.id,n.state,n.lot_id FROM nonconformities n WHERE n.order_id=? AND n.state='ACTION_VERIFIED'",
                    (order_id,),
                ).fetchall()
                if phase in {"REINSPECTION", "FINAL"} and verified:
                    for item in verified:
                        connection.execute("UPDATE nonconformities SET state='CLOSED',closed_at=? WHERE id=?", (stamp, item["id"]))
                        self._transition(connection, actor, "nonconformity", item["id"], "ACTION_VERIFIED", "CLOSED", "Reinspection passed")
                    current = connection.execute("SELECT state FROM lots WHERE id=?", (lot["id"],)).fetchone()["state"]
                    if current == "HOLD":
                        connection.execute("UPDATE lots SET state='QUALITY_REVIEW',hold_reason=NULL WHERE id=?", (lot["id"],))
                        self._transition(connection, actor, "lot", lot["id"], "HOLD", "QUALITY_REVIEW", "Verified corrective action passed reinspection")
            result = {"id": identity, "order_code": order["order_code"], "lot_code": lot["lot_code"],
                      "phase": phase, "characteristic": characteristic, "measured_value": measured,
                      "lower_limit": lower, "upper_limit": upper, "outcome": outcome,
                      "inspected_at": stamp, "nonconformity": nc}
            self._audit(connection, actor, "quality.inspection_recorded", "inspection", identity, after=result)
            return result

    def create_capa(self, nc_id: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Register a corrective/preventive action plan for an open nonconformity."""
        owner = text(payload.get("owner"), "owner", 100)
        root_cause = text(payload.get("root_cause"), "root_cause", 600)
        corrective = text(payload.get("corrective_action"), "corrective_action", 600)
        preventive = text(payload.get("preventive_action"), "preventive_action", 600)
        due = parse_date(payload.get("due_at"), "due_at")
        if due < date.today().isoformat():
            raise DomainError("due_at cannot be in the past")
        with self.database.transaction() as connection:
            nc = self._require_row(connection, "nonconformities", "id", nc_id, "Nonconformity")
            if nc["state"] not in {"OPEN", "ACTION_REQUIRED"}:
                raise Conflict("A corrective action can be added only to an open nonconformity")
            exists = connection.execute("SELECT COUNT(*) FROM capa_actions WHERE nc_id=?", (nc_id,)).fetchone()[0]
            if exists:
                raise Conflict("This nonconformity already has a corrective action plan")
            identity, stamp = self._identity(), utc_now()
            connection.execute(
                "INSERT INTO capa_actions(id,nc_id,owner,root_cause,corrective_action,preventive_action,due_at,state,created_at) VALUES(?,?,?,?,?,?,?,'OPEN',?)",
                (identity, nc_id, owner, root_cause, corrective, preventive, due, stamp),
            )
            self._transition(connection, actor, "capa_action", identity, None, "OPEN", "Corrective action plan registered")
            connection.execute("UPDATE nonconformities SET state='ACTION_REQUIRED' WHERE id=?", (nc_id,))
            self._transition(connection, actor, "nonconformity", nc_id, nc["state"], "ACTION_REQUIRED", "CAPA plan created")
            result = {"id": identity, "nc_id": nc_id, "owner": owner, "root_cause": root_cause,
                      "corrective_action": corrective, "preventive_action": preventive,
                      "due_at": due, "state": "OPEN", "created_at": stamp}
            self._audit(connection, actor, "quality.capa_created", "capa_action", identity, after=result)
            return result

    def verify_capa(self, capa_id: str, evidence: str, actor: str) -> dict[str, Any]:
        """Verify implemented action evidence before allowing a reinspection."""
        note = text(evidence, "verification_evidence", 600)
        with self.database.transaction() as connection:
            capa = self._require_row(connection, "capa_actions", "id", capa_id, "CAPA action")
            if capa["state"] != "OPEN":
                raise Conflict("Only open corrective actions can be verified")
            stamp = utc_now()
            connection.execute(
                "UPDATE capa_actions SET state='VERIFIED',verified_at=?,verification_evidence=? WHERE id=?",
                (stamp, note, capa_id),
            )
            self._transition(connection, actor, "capa_action", capa_id, "OPEN", "VERIFIED", "Corrective action evidence reviewed")
            nc = self._require_row(connection, "nonconformities", "id", capa["nc_id"], "Nonconformity")
            connection.execute("UPDATE nonconformities SET state='ACTION_VERIFIED' WHERE id=?", (nc["id"],))
            self._transition(connection, actor, "nonconformity", nc["id"], nc["state"], "ACTION_VERIFIED", "CAPA evidence reviewed")
            result = {"id": capa_id, "nc_id": nc["id"], "state": "VERIFIED", "verified_at": stamp,
                      "verification_evidence": note}
            self._audit(connection, actor, "quality.capa_verified", "capa_action", capa_id, after=result)
            return result

    def release_lot(self, order_id: str, actor: str) -> dict[str, Any]:
        """Release finished goods only after execution, material and quality gates pass."""
        with self.database.transaction() as connection:
            order = self._require_row(connection, "work_orders", "id", order_id, "Work order")
            if order["state"] not in {"IN_PROGRESS", "RELEASED"}:
                raise Conflict("Only an active work order can be completed")
            if order["material_status"] != "COMPLETE":
                raise Conflict("The bill of materials has not been fully consumed")
            expected = connection.execute(
                "SELECT COUNT(*) FROM routing_steps WHERE product_id=? AND revision=?",
                (order["product_id"], order["revision"]),
            ).fetchone()[0]
            complete = connection.execute(
                "SELECT COUNT(DISTINCT route_step_id) FROM operation_records WHERE order_id=? AND status='COMPLETED'",
                (order_id,),
            ).fetchone()[0]
            if expected == 0 or complete != expected:
                raise Conflict("Every routing operation must be completed before lot release")
            if connection.execute("SELECT COUNT(*) FROM nonconformities WHERE order_id=? AND state!='CLOSED'", (order_id,)).fetchone()[0]:
                raise Conflict("Open nonconformities block lot release")
            latest = connection.execute(
                "SELECT * FROM inspections WHERE order_id=? AND phase IN ('FINAL','REINSPECTION') ORDER BY inspected_at DESC LIMIT 1",
                (order_id,),
            ).fetchone()
            if latest is None or latest["outcome"] != "PASS":
                raise Conflict("A passing final inspection or reinspection is required")
            lot = self._require_row(connection, "lots", "order_id", order_id, "Lot")
            if lot["state"] not in {"IN_PROCESS", "QUALITY_REVIEW"}:
                raise Conflict(f"Lot state {lot['state']} cannot be released")
            quantity = int(order["produced_quantity"] or order["planned_quantity"])
            quantity = max(1, min(quantity, int(order["planned_quantity"])))
            stamp = utc_now()
            connection.execute("UPDATE lots SET state='RELEASED',released_at=?,quantity=? WHERE id=?", (stamp, quantity, lot["id"]))
            connection.execute("UPDATE work_orders SET state='COMPLETED',completed_at=?,produced_quantity=? WHERE id=?",
                               (stamp, quantity, order_id))
            self._transition(connection, actor, "lot", lot["id"], lot["state"], "RELEASED", "All release gates passed")
            self._transition(connection, actor, "work_order", order_id, order["state"], "COMPLETED", "Finished lot released")
            serials: list[str] = []
            for sequence in range(1, quantity + 1):
                serial_number = f"{order['order_code'].replace('MO-', 'SN-')}-{sequence:04d}"
                connection.execute(
                    "INSERT INTO serials(id,serial_number,product_id,order_id,lot_id,sequence,created_at) VALUES(?,?,?,?,?,?,?)",
                    (self._identity(), serial_number, order["product_id"], order_id, lot["id"], sequence, stamp),
                )
                serials.append(serial_number)
            result = {"order_code": order["order_code"], "lot_code": lot["lot_code"], "state": "RELEASED",
                      "released_at": stamp, "quantity": quantity, "serial_numbers": serials}
            self._audit(connection, actor, "quality.lot_released", "lot", lot["id"], after=result)
            return result

    def run_demo(self, actor: str) -> dict[str, Any]:
        """Execute a real synthetic order through release, hold, CAPA and release gates."""
        created = self.create_order({
            "product_code": "FLOW-100", "quantity": 4, "station_code": "ST-CNC-01",
            "operator_code": "OP-014", "shift_code": "SHIFT-A", "priority": "HIGH",
        }, actor)
        order_id = created["id"]
        released = self.release_order(order_id, actor)
        material_issue = self.consume_materials(order_id, actor)
        operations: list[dict[str, Any]] = []
        while True:
            try:
                pending_instruction = self.instructions.next_for_order(order_id)
                if pending_instruction["required"]:
                    self.instructions.acknowledge(order_id, {
                        "instruction_id": pending_instruction["instruction_id"],
                        "revision": pending_instruction["revision"],
                        "operator_code": pending_instruction["operator_code"],
                        "acknowledge": True,
                    }, actor)
                operations.append(self.simulate_next_operation(order_id, actor))
            except Conflict as error:
                if "already complete" in str(error):
                    break
                raise
        inspection_user = self._user_id_for_actor(actor)
        failed = self.record_inspection(order_id, {
            "phase": "FINAL", "characteristic": "Flow coefficient", "measured_value": 2.84,
            "lower_limit": 2.90, "upper_limit": 3.10,
            "notes": "Initial synthetic check intentionally fails to demonstrate containment.",
        }, inspection_user, actor)
        nonconformity = failed["nonconformity"]
        if not nonconformity:
            raise RuntimeError("The demonstration sample must create a nonconformity")
        capa = self.create_capa(nonconformity["id"], {
            "owner": "Quality engineering", "root_cause": "Fixture clamp drifted from the verified reference.",
            "corrective_action": "Recalibrate the fixture and re-seat the sensor before retest.",
            "preventive_action": "Add the clamp check to the start-of-shift work instruction.",
            "due_at": (date.today() + timedelta(days=7)).isoformat(),
        }, actor)
        verified = self.verify_capa(capa["id"], "Fixture reference checked; clamp secured; first-piece verification recorded.", actor)
        reinspection = self.record_inspection(order_id, {
            "phase": "REINSPECTION", "characteristic": "Flow coefficient", "measured_value": 3.00,
            "lower_limit": 2.90, "upper_limit": 3.10,
            "notes": "Synthetic reinspection passes after verified corrective action.",
        }, inspection_user, actor)
        lot_release = self.release_lot(order_id, actor)
        return {
            "order": {**created, **released, "state": "COMPLETED"},
            "materials": material_issue, "operations": operations,
            "failed_inspection": failed, "nonconformity": nonconformity,
            "corrective_action": capa, "verification": verified,
            "reinspection": reinspection, "lot_release": lot_release,
            "traceability_url": f"/api/traceability/{lot_release['serial_numbers'][0]}",
        }

    def _user_id_for_actor(self, actor: str) -> str:
        """Resolve the authenticated username to the inspection foreign key."""
        with self.database.read() as connection:
            row = connection.execute("SELECT id FROM users WHERE username=?", (actor,)).fetchone()
        if row is None:
            raise NotFound("Authenticated user was not found")
        return str(row["id"])

    def create_engineering_change(self, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Propose the next product revision and preserve the active revision."""
        product_code = code(payload.get("product_code"), "product_code")
        title = text(payload.get("title"), "title", 180)
        reason = text(payload.get("reason"), "reason", 700)
        with self.database.transaction() as connection:
            product = self._require_row(connection, "products", "code", product_code, "Product")
            from_revision = product["current_revision"]
            to_revision = self._next_revision(from_revision)
            identity, change_code, stamp = self._identity(), f"ECO-{date.today().year}-{secrets.token_hex(3).upper()}", utc_now()
            connection.execute(
                "INSERT INTO engineering_changes(id,change_code,product_id,from_revision,to_revision,title,reason,state,requested_by,created_at) VALUES(?,?,?,?,?,?,?,'DRAFT',?,?)",
                (identity, change_code, product["id"], from_revision, to_revision, title, reason, actor, stamp),
            )
            self._transition(connection, actor, "engineering_change", identity, None, "DRAFT", "Engineering change proposed")
            result = {"id": identity, "change_code": change_code, "product_code": product_code,
                      "from_revision": from_revision, "to_revision": to_revision, "title": title,
                      "reason": reason, "state": "DRAFT", "requested_by": actor}
            self._audit(connection, actor, "engineering.change_created", "engineering_change", identity, after=result)
            return result

    @staticmethod
    def _next_revision(revision: str) -> str:
        """Advance a single-letter revision and extend after Z without reuse."""
        if len(revision) == 1 and revision.isalpha() and revision.upper() != "Z":
            return chr(ord(revision.upper()) + 1)
        if len(revision) == 1 and revision.upper() == "Z":
            return "AA"
        prefix, _, suffix = revision.rpartition(".")
        if suffix.isdigit():
            return f"{prefix}.{int(suffix) + 1}" if prefix else str(int(suffix) + 1)
        raise Conflict(f"Revision format {revision!r} cannot be advanced automatically")

    def approve_engineering_change(self, change_id: str, actor: str) -> dict[str, Any]:
        """Approve a draft ECO using a separate actor from its requester."""
        with self.database.transaction() as connection:
            change = self._require_row(connection, "engineering_changes", "id", change_id, "Engineering change")
            if change["state"] != "DRAFT":
                raise Conflict("Only a draft engineering change can be approved")
            if change["requested_by"] == actor:
                raise Conflict("A second authorized person must approve the requested change")
            stamp = utc_now()
            connection.execute("UPDATE engineering_changes SET state='APPROVED',approved_by=? WHERE id=?", (actor, change_id))
            self._transition(connection, actor, "engineering_change", change_id, "DRAFT", "APPROVED", "Independent review approved")
            result = {"id": change_id, "change_code": change["change_code"], "state": "APPROVED", "approved_by": actor, "approved_at": stamp}
            self._audit(connection, actor, "engineering.change_approved", "engineering_change", change_id, after=result)
            return result

    def release_engineering_change(self, change_id: str, actor: str) -> dict[str, Any]:
        """Publish an approved revision with copied BOM and routing snapshots."""
        with self.database.transaction() as connection:
            change = self._require_row(connection, "engineering_changes", "id", change_id, "Engineering change")
            if change["state"] != "APPROVED":
                raise Conflict("Engineering changes must be approved before release")
            existing = connection.execute("SELECT COUNT(*) FROM work_orders WHERE product_id=? AND state IN ('RELEASED','IN_PROGRESS')",
                                          (change["product_id"],)).fetchone()[0]
            if existing:
                raise Conflict("Active orders must finish on their original engineering revision before release")
            stamp, revision_id = utc_now(), self._identity()
            connection.execute(
                "INSERT INTO engineering_revisions(id,product_id,revision,status,effective_at,change_id,created_at) VALUES(?,?,?,'RELEASED',?,?,?)",
                (revision_id, change["product_id"], change["to_revision"], stamp, change_id, stamp),
            )
            for row in connection.execute(
                "SELECT * FROM bom_items WHERE product_id=? AND revision=?", (change["product_id"], change["from_revision"])
            ).fetchall():
                connection.execute(
                    "INSERT INTO bom_items(id,product_id,revision,item_code,item_name,quantity,unit,scrap_rate) VALUES(?,?,?,?,?,?,?,?)",
                    (self._identity(), row["product_id"], change["to_revision"], row["item_code"], row["item_name"], row["quantity"], row["unit"], row["scrap_rate"]),
                )
            for row in connection.execute(
                "SELECT * FROM routing_steps WHERE product_id=? AND revision=?", (change["product_id"], change["from_revision"])
            ).fetchall():
                connection.execute(
                    "INSERT INTO routing_steps(id,product_id,revision,sequence,code,name,station_code,ideal_cycle_seconds,instruction_id,inspection_required) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (self._identity(), row["product_id"], change["to_revision"], row["sequence"], row["code"], row["name"], row["station_code"], row["ideal_cycle_seconds"], row["instruction_id"], row["inspection_required"]),
                )
            connection.execute("UPDATE products SET current_revision=? WHERE id=?", (change["to_revision"], change["product_id"]))
            connection.execute("UPDATE engineering_changes SET state='RELEASED',released_at=? WHERE id=?", (stamp, change_id))
            self._transition(connection, actor, "engineering_change", change_id, "APPROVED", "RELEASED", "New engineering revision released")
            self._transition(connection, actor, "engineering_revision", revision_id, None, "RELEASED", "Controlled PLM revision published")
            result = {"id": change_id, "change_code": change["change_code"], "revision": change["to_revision"], "state": "RELEASED", "released_at": stamp}
            self._audit(connection, actor, "engineering.revision_released", "engineering_change", change_id, after=result)
            return result

    def complete_calibration(self, calibration_id: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        """Close a calibration work item with new certificate and due date."""
        certificate = code(payload.get("certificate_ref"), "certificate_ref", 80)
        calibrated = parse_date(payload.get("calibrated_at", utc_now()), "calibrated_at")
        due = parse_date(payload.get("due_at"), "due_at")
        if due <= calibrated:
            raise DomainError("due_at must follow calibrated_at")
        with self.database.transaction() as connection:
            item = connection.execute("SELECT * FROM calibrations WHERE id=?", (calibration_id,)).fetchone()
            if item is None:
                raise NotFound("Calibration record was not found")
            if due < date.today().isoformat():
                raise DomainError("The new calibration due date cannot be in the past")
            connection.execute(
                "UPDATE calibrations SET calibrated_at=?,due_at=?,status='CURRENT',certificate_ref=? WHERE id=?",
                (calibrated, due, certificate, calibration_id),
            )
            if item["status"] != "CURRENT":
                self._transition(connection, actor, "calibration", calibration_id, item["status"], "CURRENT", "Calibration certificate recorded")
            result = {"id": calibration_id, "instrument_code": item["instrument_code"],
                      "calibrated_at": calibrated, "due_at": due, "status": "CURRENT", "certificate_ref": certificate}
            self._audit(connection, actor, "calibration.completed", "calibration", calibration_id, after=result)
            return result

    def complete_maintenance(self, ticket_id: str, resolution: str, actor: str) -> dict[str, Any]:
        """Complete a simulated maintenance ticket and record the service note."""
        note = text(resolution, "resolution", 400)
        with self.database.transaction() as connection:
            current = self._require_row(connection, "maintenance_tickets", "id", ticket_id, "Maintenance ticket")
            result = self.maintenance.sync_ticket(connection, ticket_id, actor, note)
            self._transition(connection, actor, "maintenance_ticket", ticket_id, current["state"], "COMPLETED", "Maintenance resolution recorded")
            self._audit(connection, actor, "maintenance.ticket_completed", "maintenance_ticket", ticket_id, after=result)
            return result

    def list_resource(self, resource: str) -> list[dict[str, Any]]:
        """Read domain lists from an explicit allowlist of stable API collections."""
        queries = {
            "products": "SELECT code,name,description,current_revision,unit,active FROM products ORDER BY code",
            "stations": "SELECT code,name,area,machine_type,state,ideal_cycle_seconds,last_heartbeat FROM stations ORDER BY code",
            "operators": "SELECT employee_code,display_name,skills_json,active FROM operators ORDER BY employee_code",
            "shifts": "SELECT code,name,starts_at,ends_at,timezone,capacity_units,active FROM shifts ORDER BY code",
            "materials": "SELECT m.lot_code,m.item_code,m.item_name,m.quantity_received,m.quantity_available,m.unit,m.supplier_lot,m.quality_status,m.location,s.supplier_code FROM material_lots m LEFT JOIN suppliers s ON s.id=m.supplier_id ORDER BY m.lot_code",
            "instructions": "SELECT code,title,revision,content,safety_notes,approved FROM work_instructions ORDER BY code",
            "orders": "SELECT w.*,p.code AS product_code,p.name AS product_name,sh.code AS shift_code,s.code AS station_code,o.employee_code,o.display_name AS operator_name,l.lot_code,l.state AS lot_state FROM work_orders w JOIN products p ON p.id=w.product_id JOIN shifts sh ON sh.id=w.shift_id JOIN stations s ON s.id=w.station_id JOIN operators o ON o.id=w.operator_id JOIN lots l ON l.order_id=w.id ORDER BY w.created_at DESC",
            "lots": "SELECT l.*,w.order_code,p.code AS product_code FROM lots l JOIN work_orders w ON w.id=l.order_id JOIN products p ON p.id=w.product_id ORDER BY l.created_at DESC",
            "inspections": "SELECT i.*,w.order_code,l.lot_code,u.username AS inspector FROM inspections i JOIN work_orders w ON w.id=i.order_id JOIN lots l ON l.id=i.lot_id JOIN users u ON u.id=i.inspector_id ORDER BY i.inspected_at DESC",
            "nonconformities": "SELECT n.*,w.order_code,l.lot_code FROM nonconformities n JOIN work_orders w ON w.id=n.order_id JOIN lots l ON l.id=n.lot_id ORDER BY n.opened_at DESC",
            "capa": "SELECT c.*,n.nc_code FROM capa_actions c JOIN nonconformities n ON n.id=c.nc_id ORDER BY c.created_at DESC",
            "calibrations": "SELECT * FROM calibrations ORDER BY due_at,instrument_code",
            "maintenance": "SELECT m.*,s.code AS station_code FROM maintenance_tickets m JOIN stations s ON s.id=m.station_id ORDER BY m.opened_at DESC",
            "engineering": "SELECT e.*,p.code AS product_code FROM engineering_changes e JOIN products p ON p.id=e.product_id ORDER BY e.created_at DESC",
            "telemetry": "SELECT t.*,s.code AS station_code,w.order_code FROM telemetry t JOIN stations s ON s.id=t.station_id LEFT JOIN work_orders w ON w.id=t.order_id ORDER BY t.observed_at DESC LIMIT 100",
            "downtime": "SELECT d.*,w.order_code,s.code AS station_code FROM downtime_events d JOIN work_orders w ON w.id=d.order_id JOIN stations s ON s.id=d.station_id ORDER BY d.recorded_at DESC",
            "audit": "SELECT actor,action,entity_type,entity_id,details_json,occurred_at FROM audit_events ORDER BY occurred_at DESC LIMIT 250",
            "state_transitions": "SELECT * FROM state_transitions ORDER BY occurred_at DESC LIMIT 250",
            "machine_transitions": "SELECT m.*,s.code AS station_code,w.order_code FROM machine_transitions m JOIN stations s ON s.id=m.station_id LEFT JOIN work_orders w ON w.id=m.order_id ORDER BY m.transitioned_at DESC LIMIT 250",
            "schedules": "SELECT os.*,o.employee_code,o.display_name AS operator_name,sh.code AS shift_code FROM operator_schedules os JOIN operators o ON o.id=os.operator_id JOIN shifts sh ON sh.id=os.shift_id ORDER BY os.work_date DESC",
            "bom": "SELECT b.*,p.code AS product_code FROM bom_items b JOIN products p ON p.id=b.product_id ORDER BY p.code,b.revision,b.item_code",
            "routing": "SELECT r.*,p.code AS product_code,s.name AS station_name,wi.title AS instruction_title FROM routing_steps r JOIN products p ON p.id=r.product_id JOIN stations s ON s.code=r.station_code LEFT JOIN work_instructions wi ON wi.id=r.instruction_id ORDER BY p.code,r.revision,r.sequence",
            "serials": "SELECT sn.serial_number,p.code AS product_code,w.order_code,l.lot_code,l.state AS lot_state,sn.created_at FROM serials sn JOIN products p ON p.id=sn.product_id JOIN work_orders w ON w.id=sn.order_id JOIN lots l ON l.id=sn.lot_id ORDER BY sn.created_at DESC",
        }
        query = queries.get(resource)
        if query is None:
            raise NotFound(f"Collection {resource!r} is not available")
        with self.database.read() as connection:
            result = rows_dict(connection.execute(query).fetchall())
        for row in result:
            for key, value in list(row.items()):
                if key.endswith("_json") and isinstance(value, str):
                    try:
                        row[key.removesuffix("_json")] = json.loads(value)
                    except json.JSONDecodeError:
                        row[key.removesuffix("_json")] = []
        return result

    def order_detail(self, order_code: str) -> dict[str, Any]:
        """Return one order, its BOM issues, routing, operations and hold status."""
        with self.database.read() as connection:
            order = connection.execute(
                "SELECT w.*,p.code AS product_code,p.name AS product_name,l.id AS lot_id,l.lot_code,l.state AS lot_state,l.hold_reason "
                "FROM work_orders w JOIN products p ON p.id=w.product_id JOIN lots l ON l.order_id=w.id WHERE w.order_code=?",
                (order_code,),
            ).fetchone()
            if order is None:
                raise NotFound(f"Work order {order_code} was not found")
            order_id = order["id"]
            issues = connection.execute(
                "SELECT c.*,m.lot_code,m.supplier_lot FROM consumptions c JOIN material_lots m ON m.id=c.material_lot_id WHERE c.order_id=? ORDER BY c.consumed_at",
                (order_id,),
            ).fetchall()
            operations = connection.execute(
                "SELECT o.*,r.sequence,r.code AS step_code,r.name AS step_name,s.code AS station_code FROM operation_records o JOIN routing_steps r ON r.id=o.route_step_id JOIN stations s ON s.id=o.station_id WHERE o.order_id=? ORDER BY r.sequence",
                (order_id,),
            ).fetchall()
            state = connection.execute("SELECT * FROM state_transitions WHERE entity_id IN (?,?) ORDER BY occurred_at", (order_id, order["lot_id"])).fetchall()
            inspections = connection.execute("SELECT * FROM inspections WHERE order_id=? ORDER BY inspected_at", (order_id,)).fetchall()
        return {"order": row_dict(order), "material_issues": rows_dict(issues),
                "operations": rows_dict(operations), "inspections": rows_dict(inspections),
                "state_transitions": rows_dict(state), "oee": self.oee.for_order(order_id)}

    def resource_counts(self) -> dict[str, int]:
        """Expose concise database diagnostics for the web dashboard and CLI."""
        return self.database.counts()

