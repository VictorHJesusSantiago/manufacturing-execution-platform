"""Forward and backward product genealogy assembled from explicit foreign keys."""

from __future__ import annotations

from typing import Any

from .database import rows_dict
from .validation import NotFound


class TraceabilityService:
    """Resolve a finished serial to its materials, order, equipment and quality."""

    def __init__(self, database: Any):
        self.database = database

    def by_serial(self, serial_number: str) -> dict[str, Any]:
        """Return a complete forward genealogy packet for one finished serial."""
        with self.database.read() as connection:
            serial = connection.execute(
                "SELECT sn.*,p.code AS product_code,p.name AS product_name,p.current_revision," 
                "w.order_code,w.state AS order_state,w.revision,w.planned_quantity,w.shift_id," 
                "sh.code AS shift_code,l.lot_code,l.state AS lot_state "
                "FROM serials sn JOIN products p ON p.id=sn.product_id "
                "JOIN work_orders w ON w.id=sn.order_id JOIN shifts sh ON sh.id=w.shift_id "
                "JOIN lots l ON l.id=sn.lot_id WHERE sn.serial_number=?",
                (serial_number,),
            ).fetchone()
            if serial is None:
                raise NotFound(f"Serial {serial_number} was not found")
            order_id = serial["order_id"]
            materials = connection.execute(
                "SELECT c.item_code,c.quantity,c.unit,c.consumed_at,m.lot_code,m.supplier_lot,m.quality_status,"
                "s.supplier_code,s.name AS supplier_name "
                "FROM consumptions c JOIN material_lots m ON m.id=c.material_lot_id "
                "LEFT JOIN suppliers s ON s.id=m.supplier_id "
                "WHERE c.order_id=? ORDER BY c.consumed_at,c.item_code", (order_id,),
            ).fetchall()
            inventory_events = connection.execute(
                "SELECT v.movement_type,v.quantity,v.quantity_before,v.quantity_after,"
                "v.from_location,v.to_location,v.reason,v.actor,v.occurred_at,m.lot_code,"
                "m.item_code,m.unit FROM inventory_movements v "
                "JOIN material_lots m ON m.id=v.material_lot_id "
                "WHERE v.order_id=? ORDER BY v.occurred_at,v.rowid", (order_id,),
            ).fetchall()
            operations = connection.execute(
                "SELECT r.sequence,r.code AS operation_code,r.name AS operation_name,o.status," 
                "o.started_at,o.completed_at,o.cycle_seconds,o.good_quantity,o.reject_quantity," 
                "s.code AS station_code,s.name AS station_name,op.employee_code,op.display_name AS operator_name "
                "FROM operation_records o JOIN routing_steps r ON r.id=o.route_step_id "
                "JOIN stations s ON s.id=o.station_id JOIN operators op ON op.id=o.operator_id "
                "WHERE o.order_id=? ORDER BY r.sequence", (order_id,),
            ).fetchall()
            inspections = connection.execute(
                "SELECT phase,characteristic,measured_value,lower_limit,upper_limit,outcome,notes,inspected_at "
                "FROM inspections WHERE order_id=? ORDER BY inspected_at", (order_id,),
            ).fetchall()
            telemetry = connection.execute(
                "SELECT s.code AS station_code,t.metric,t.value,t.unit,t.source,t.quality,t.observed_at "
                "FROM telemetry t JOIN stations s ON s.id=t.station_id WHERE t.order_id=? "
                "ORDER BY t.observed_at,t.metric", (order_id,),
            ).fetchall()
            changes = connection.execute(
                "SELECT change_code,from_revision,to_revision,title,state,released_at "
                "FROM engineering_changes WHERE product_id=? AND state='RELEASED' ORDER BY released_at",
                (serial["product_id"],),
            ).fetchall()
            nonconformities = connection.execute(
                "SELECT n.nc_code,n.severity,n.state,n.defect,n.opened_at,n.closed_at," 
                "c.root_cause,c.corrective_action,c.preventive_action,c.state AS capa_state "
                "FROM nonconformities n LEFT JOIN capa_actions c ON c.nc_id=n.id "
                "WHERE n.order_id=? ORDER BY n.opened_at", (order_id,),
            ).fetchall()
            transitions = connection.execute(
                "SELECT entity_type,entity_id,from_state,to_state,actor,reason,occurred_at "
                "FROM state_transitions WHERE entity_id IN (?,?) ORDER BY occurred_at",
                (order_id, serial["lot_id"]),
            ).fetchall()
            machine_events = connection.execute(
                "SELECT s.code AS station_code,m.from_state,m.to_state,m.cause,m.actor,m.transitioned_at,m.simulator_only "
                "FROM machine_transitions m JOIN stations s ON s.id=m.station_id "
                "WHERE m.order_id=? ORDER BY m.transitioned_at", (order_id,),
            ).fetchall()
            return {
                "serial": dict(serial), "materials": rows_dict(materials),
                "inventory_movements": rows_dict(inventory_events),
                "operations": rows_dict(operations), "inspections": rows_dict(inspections),
                "telemetry": rows_dict(telemetry), "engineering_changes": rows_dict(changes),
                "nonconformities": rows_dict(nonconformities),
                "state_transitions": rows_dict(transitions), "machine_transitions": rows_dict(machine_events),
            }

    def by_order(self, order_code: str) -> dict[str, Any]:
        """List all finished serial packets for an order with summarized genealogy."""
        with self.database.read() as connection:
            order = connection.execute("SELECT id,order_code FROM work_orders WHERE order_code=?", (order_code,)).fetchone()
            if order is None:
                raise NotFound(f"Work order {order_code} was not found")
            rows = connection.execute(
                "SELECT serial_number FROM serials WHERE order_id=? ORDER BY sequence", (order["id"],)
            ).fetchall()
        return {
            "order_code": order_code,
            "finished_units": len(rows),
            "serials": [self.by_serial(row["serial_number"]) for row in rows],
        }

    def material_lot_history(self, lot_code: str) -> dict[str, Any]:
        """Trace one incoming material lot forward into all consuming orders."""
        with self.database.read() as connection:
            lot = connection.execute(
                "SELECT m.*,s.supplier_code,s.name AS supplier_name FROM material_lots m "
                "LEFT JOIN suppliers s ON s.id=m.supplier_id WHERE m.lot_code=?", (lot_code,),
            ).fetchone()
            if lot is None:
                raise NotFound(f"Material lot {lot_code} was not found")
            orders = connection.execute(
                "SELECT w.order_code,w.state,c.quantity,c.unit,c.consumed_at,p.code AS product_code," 
                "l.lot_code AS finished_lot FROM consumptions c JOIN work_orders w ON w.id=c.order_id "
                "JOIN products p ON p.id=w.product_id LEFT JOIN lots l ON l.order_id=w.id "
                "WHERE c.material_lot_id=? ORDER BY c.consumed_at", (lot["id"],),
            ).fetchall()
            movements = connection.execute(
                "SELECT movement_type,quantity,quantity_before,quantity_after,from_location,"
                "to_location,reason,actor,occurred_at,order_id FROM inventory_movements "
                "WHERE material_lot_id=? ORDER BY occurred_at,rowid", (lot["id"],),
            ).fetchall()
            cycle_counts = connection.execute(
                "SELECT count_code,expected_quantity,counted_quantity,expected_location,state,"
                "opened_by,opened_at,reconciled_by,reconciled_at,reason "
                "FROM inventory_cycle_counts WHERE material_lot_id=? ORDER BY opened_at,rowid",
                (lot["id"],),
            ).fetchall()
        return {
            "material_lot": dict(lot), "consuming_orders": rows_dict(orders),
            "inventory_movements": rows_dict(movements), "cycle_counts": rows_dict(cycle_counts),
        }

