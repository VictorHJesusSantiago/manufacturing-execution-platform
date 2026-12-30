"""Deterministic local machine and maintenance connectors; never sends PLC commands."""

from __future__ import annotations

import hashlib
import random
import secrets
from dataclasses import dataclass
from typing import Any

from .validation import utc_now


@dataclass(frozen=True)
class SimulationResult:
    """One recorded, synthetic operation outcome returned by the machine model."""

    event_id: str
    started_at: str
    completed_at: str
    cycle_seconds: float
    good_quantity: int
    reject_quantity: int
    measurements: dict[str, tuple[float, str]]
    simulator_only: bool = True

    def as_dict(self) -> dict[str, Any]:
        """Convert tuple measurements into a JSON-safe event envelope."""
        return {
            "event_id": self.event_id,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "cycle_seconds": self.cycle_seconds,
            "good_quantity": self.good_quantity,
            "reject_quantity": self.reject_quantity,
            "measurements": {
                name: {"value": value, "unit": unit}
                for name, (value, unit) in self.measurements.items()
            },
            "simulator_only": self.simulator_only,
        }


class MachineSimulator:
    """Produce synthetic cycle events and telemetry for the selected station."""

    def __init__(self, seed: int = 73):
        self.seed = seed

    def _random_for(self, order_code: str, step_code: str) -> random.Random:
        """Derive stable simulation randomness so local demos can be repeated."""
        digest = hashlib.sha256(f"{self.seed}:{order_code}:{step_code}".encode()).digest()
        return random.Random(int.from_bytes(digest[:8], "big"))

    def simulate_operation(
        self,
        order_code: str,
        step_code: str,
        station: dict[str, Any],
        quantity: int,
        ideal_cycle_seconds: float,
    ) -> SimulationResult:
        """Simulate a cycle record without opening sockets or touching equipment."""
        generator = self._random_for(order_code, step_code)
        variation = generator.uniform(0.92, 1.18)
        cycle = round(ideal_cycle_seconds * variation, 2)
        rejects = 0 if generator.random() > 0.04 else 1
        good = max(0, quantity - rejects)
        temperature = round(generator.uniform(47.0, 68.0), 2)
        vibration = round(generator.uniform(0.8, 4.1), 2)
        current = round(generator.uniform(3.2, 7.6), 2)
        now = utc_now()
        return SimulationResult(
            event_id=secrets.token_hex(12),
            started_at=now,
            completed_at=now,
            cycle_seconds=cycle,
            good_quantity=good,
            reject_quantity=rejects,
            measurements={
                "temperature": (temperature, "C"),
                "vibration_rms": (vibration, "mm/s"),
                "motor_current": (current, "A"),
            },
        )

    @staticmethod
    def transition_envelope(
        station_code: str, order_code: str, from_state: str, to_state: str, cause: str
    ) -> dict[str, Any]:
        """Describe a simulated state transition for audit and maintenance bridges."""
        return {
            "station_code": station_code,
            "order_code": order_code,
            "from_state": from_state,
            "to_state": to_state,
            "cause": cause,
            "observed_at": utc_now(),
            "simulator_only": True,
        }


class TelemetryConnector:
    """Persist synthetic measurements with source and quality metadata."""

    def record_operation(
        self,
        connection: Any,
        station_id: str,
        order_id: str,
        measurements: dict[str, tuple[float, str]],
        observed_at: str,
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Append one row per metric and return records that maintenance can inspect."""
        records: list[dict[str, Any]] = []
        for metric, (value, unit) in measurements.items():
            identity = secrets.token_hex(16)
            connection.execute(
                "INSERT INTO telemetry(id,station_id,order_id,source,metric,value,unit,quality,observed_at,payload_json) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (identity, station_id, order_id, "LOCAL_SIMULATOR", metric, value, unit, "GOOD", observed_at,
                 __import__("json").dumps(payload, sort_keys=True)),
            )
            records.append({"id": identity, "metric": metric, "value": value, "unit": unit, "observed_at": observed_at})
        return records

    @staticmethod
    def health() -> dict[str, Any]:
        """Expose connector identity and its strict local-only operating boundary."""
        return {
            "name": "Local telemetry simulator",
            "state": "READY",
            "transport": "in-process SQLite event journal",
            "commands_sent_to_equipment": False,
            "supported_metrics": ["temperature", "vibration_rms", "motor_current"],
        }


class MaintenanceConnector:
    """Translate out-of-range simulator readings into local maintenance tickets."""

    DEFAULT_THRESHOLDS = {"temperature": 75.0, "vibration_rms": 5.0, "motor_current": 9.0}

    def __init__(self, thresholds: dict[str, float] | None = None):
        self.thresholds = dict(thresholds or self.DEFAULT_THRESHOLDS)

    def inspect_measurements(
        self, connection: Any, station_id: str, station_code: str,
        records: list[dict[str, Any]], actor: str,
    ) -> list[dict[str, Any]]:
        """Open one actionable ticket for each station that crosses a threshold."""
        breached = [
            item for item in records
            if item["metric"] in self.thresholds and item["value"] > self.thresholds[item["metric"]]
        ]
        if not breached:
            return []
        latest_open = connection.execute(
            "SELECT * FROM maintenance_tickets WHERE station_id=? AND state='OPEN' ORDER BY opened_at DESC LIMIT 1",
            (station_id,),
        ).fetchone()
        if latest_open is not None:
            return [{key: latest_open[key] for key in latest_open.keys()}]
        headline = ", ".join(f"{item['metric']}={item['value']} {item['unit']}" for item in breached)
        code = f"MT-{utc_now()[:10].replace('-', '')}-{secrets.token_hex(3).upper()}"
        ticket_id = secrets.token_hex(16)
        connection.execute(
            "INSERT INTO maintenance_tickets(id,ticket_code,station_id,source,severity,state,summary,opened_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (ticket_id, code, station_id, "SIMULATED_TELEMETRY", "HIGH", "OPEN",
             f"Simulated readings exceeded thresholds on {station_code}: {headline}", utc_now()),
        )
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?, 'maintenance_ticket', ?, NULL, 'OPEN', ?, ?, ?)",
            (secrets.token_hex(16), ticket_id, actor, "Simulated telemetry threshold exceeded", utc_now()),
        )
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (secrets.token_hex(16), actor, "maintenance.ticket_opened", "maintenance_ticket", ticket_id,
             __import__("json").dumps({"trigger": "simulated telemetry", "metrics": [item["metric"] for item in breached]}), utc_now()),
        )
        return [{
            "id": ticket_id, "ticket_code": code, "station_id": station_id,
            "severity": "HIGH", "state": "OPEN", "summary": f"Threshold exceeded: {headline}",
        }]

    def sync_ticket(
        self, connection: Any, ticket_id: str, actor: str, resolution: str
    ) -> dict[str, Any]:
        """Close a simulated ticket after a documented maintenance resolution."""
        from .validation import Conflict, NotFound, text

        ticket = connection.execute("SELECT * FROM maintenance_tickets WHERE id=?", (ticket_id,)).fetchone()
        if ticket is None:
            raise NotFound("Maintenance ticket not found")
        if ticket["state"] != "OPEN":
            raise Conflict("Only open maintenance tickets can be completed")
        note = text(resolution, "resolution", 400)
        stamp = utc_now()
        connection.execute(
            "UPDATE maintenance_tickets SET state='COMPLETED',closed_at=?,summary=summary || ? WHERE id=?",
            (stamp, f" Resolution: {note}", ticket_id),
        )
        connection.execute(
            "INSERT INTO state_transitions(id,entity_type,entity_id,from_state,to_state,actor,reason,occurred_at) "
            "VALUES(?, 'maintenance_ticket', ?, 'OPEN', 'COMPLETED', ?, ?, ?)",
            (secrets.token_hex(16), ticket_id, actor, "Maintenance resolution recorded", stamp),
        )
        return {"id": ticket_id, "ticket_code": ticket["ticket_code"], "state": "COMPLETED", "closed_at": stamp}


def simulator_policy() -> dict[str, Any]:
    """Return machine command policy for the system information endpoint."""
    return {
        "mode": "SIMULATION_ONLY",
        "plc_access": "disabled",
        "network_writes": "disabled",
        "commands_sent_to_equipment": False,
        "physical_outputs": "none",
        "audit_required": True,
        "default_bind_address": "127.0.0.1",
    }
