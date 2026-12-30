"""Availability, performance and quality calculations for scheduled production."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any

from .validation import utc_now


@dataclass(frozen=True)
class OeeResult:
    """Normalized OEE measures with transparent raw durations and quantities."""

    availability: float
    performance: float
    quality: float
    oee: float
    planned_seconds: float
    downtime_seconds: float
    run_seconds: float
    ideal_seconds: float
    produced_quantity: int
    good_quantity: int
    reject_quantity: int
    sample_count: int

    def as_dict(self) -> dict[str, Any]:
        """Round ratios for operators while retaining exact enough raw seconds."""
        result = asdict(self)
        for key in ("availability", "performance", "quality", "oee"):
            result[key] = round(float(result[key]), 4)
        for key in ("planned_seconds", "downtime_seconds", "run_seconds", "ideal_seconds"):
            result[key] = round(float(result[key]), 2)
        return result


def _seconds_between(start: str, end: str) -> float:
    """Parse RFC 3339 values and clamp future or malformed intervals to zero."""
    try:
        first = datetime.fromisoformat(start.replace("Z", "+00:00"))
        last = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return 0.0
    if first.tzinfo is None:
        first = first.replace(tzinfo=timezone.utc)
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return max(0.0, (last - first).total_seconds())


def calculate_oee(
    planned_seconds: float,
    downtime_seconds: float,
    run_seconds: float,
    ideal_seconds: float,
    produced_quantity: int,
    good_quantity: int,
    reject_quantity: int,
    sample_count: int,
) -> OeeResult:
    """Calculate the three OEE factors with zero-denominator and overrun guards."""
    planned = max(0.0, float(planned_seconds))
    downtime = min(planned, max(0.0, float(downtime_seconds)))
    run = max(0.0, float(run_seconds))
    ideal = max(0.0, float(ideal_seconds))
    produced = max(0, int(produced_quantity))
    good = max(0, min(produced, int(good_quantity)))
    rejects = max(0, int(reject_quantity))
    availability = (planned - downtime) / planned if planned else 0.0
    performance = min(1.0, ideal / run) if run else 0.0
    quality = good / produced if produced else 0.0
    return OeeResult(
        availability=availability,
        performance=performance,
        quality=quality,
        oee=availability * performance * quality,
        planned_seconds=planned,
        downtime_seconds=downtime,
        run_seconds=run,
        ideal_seconds=ideal,
        produced_quantity=produced,
        good_quantity=good,
        reject_quantity=rejects,
        sample_count=max(0, int(sample_count)),
    )


class OeeService:
    """Aggregate order and station execution records from the local journal."""

    def __init__(self, database: Any):
        self.database = database

    def for_order(self, order_id: str) -> dict[str, Any]:
        """Compute an order OEE response with each component traceable to rows."""
        with self.database.read() as connection:
            order = connection.execute("SELECT * FROM work_orders WHERE id=?", (order_id,)).fetchone()
            if order is None:
                from .validation import NotFound

                raise NotFound("Work order not found")
            now = order["completed_at"] or utc_now()
            planned = _seconds_between(order["released_at"] or order["created_at"], now)
            downtime = connection.execute(
                "SELECT COALESCE(SUM(minutes),0) FROM downtime_events WHERE order_id=?", (order_id,)
            ).fetchone()[0]
            operations = connection.execute(
                "SELECT o.*,r.ideal_cycle_seconds,r.sequence,r.code AS step_code,s.code AS station_code "
                "FROM operation_records o JOIN routing_steps r ON r.id=o.route_step_id "
                "JOIN stations s ON s.id=o.station_id WHERE o.order_id=? ORDER BY r.sequence",
                (order_id,),
            ).fetchall()
            ideal = sum(float(row["ideal_cycle_seconds"]) * int(order["planned_quantity"]) for row in operations)
            run = sum(float(row["cycle_seconds"]) * int(order["planned_quantity"]) for row in operations)
            final_step = operations[-1] if operations else None
            produced = int(final_step["good_quantity"] + final_step["reject_quantity"]) if final_step else 0
            good = min(int(order["planned_quantity"]), int(final_step["good_quantity"])) if final_step else 0
            rejects = int(final_step["reject_quantity"]) if final_step else 0
            result = calculate_oee(planned, float(downtime) * 60, run, ideal, produced, good, rejects, len(operations))
            return {"order_id": order_id, "order_code": order["order_code"], "state": order["state"],
                    **result.as_dict(), "stations": [dict(row) for row in operations]}

    def summary(self) -> dict[str, Any]:
        """Return counts and calculated OEE for recent active/completed orders."""
        with self.database.read() as connection:
            orders = connection.execute(
                "SELECT id,order_code,state FROM work_orders ORDER BY created_at DESC LIMIT 25"
            ).fetchall()
            open_ncs = connection.execute("SELECT COUNT(*) FROM nonconformities WHERE state!='CLOSED'").fetchone()[0]
            active_orders = connection.execute(
                "SELECT COUNT(*) FROM work_orders WHERE state IN ('RELEASED','IN_PROGRESS')"
            ).fetchone()[0]
            tickets = connection.execute("SELECT COUNT(*) FROM maintenance_tickets WHERE state='OPEN'").fetchone()[0]
            calibrations_due = connection.execute(
                "SELECT COUNT(*) FROM calibrations WHERE due_at <= date('now','+14 days')"
            ).fetchone()[0]
        oee_records = [self.for_order(row["id"]) for row in orders if row["state"] != "DRAFT"]
        average = sum(record["oee"] for record in oee_records) / len(oee_records) if oee_records else 0.0
        return {
            "active_orders": int(active_orders), "open_nonconformities": int(open_ncs),
            "open_maintenance_tickets": int(tickets), "calibrations_due_14_days": int(calibrations_due),
            "recent_order_count": len(oee_records), "average_oee": round(average, 4),
            "orders": oee_records,
        }

