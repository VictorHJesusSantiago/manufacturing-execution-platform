"""Synthetic, repeatable starter catalog for an offline manufacturing cell."""

from __future__ import annotations

import json
import secrets
from datetime import timedelta, date
from typing import Any

from .database import Database
from .security import hash_password
from .validation import utc_now


DEMO_ACCOUNTS = {
    "admin": ("ADMIN", "admin-demo-2026"),
    "planner": ("PLANNER", "planner-demo-2026"),
    "operator": ("OPERATOR", "operator-demo-2026"),
    "quality": ("QUALITY", "quality-demo-2026"),
    "engineer": ("ENGINEER", "engineer-demo-2026"),
    "maintenance": ("MAINTENANCE", "maintenance-demo-2026"),
    "auditor": ("AUDITOR", "auditor-demo-2026"),
}


def seed_database(database: Database) -> dict[str, Any]:
    """Insert the sample factory exactly once and preserve existing operations."""
    with database.transaction() as connection:
        existing = connection.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if existing:
            return {"seeded": False, "reason": "catalog already contains data", "products": existing}
        stamp = utc_now()
        for username, (role, password) in DEMO_ACCOUNTS.items():
            salt, verifier = hash_password(password)
            user_id = secrets.token_hex(16)
            display = username.replace("_", " ").title()
            connection.execute(
                "INSERT INTO users(id,username,display_name,role,password_salt,password_hash,created_at) VALUES(?,?,?,?,?,?,?)",
                (user_id, username, display, role, salt, verifier, stamp),
            )
        product_id = "prod-flow-100"
        connection.execute(
            "INSERT INTO products(id,code,name,description,current_revision,unit,created_at) VALUES(?,?,?,?,?,?,?)",
            (product_id, "FLOW-100", "Flow Sensor Assembly",
             "Synthetic stainless flow sensor used to demonstrate end-to-end traceability.", "A", "EA", stamp),
        )
        connection.execute(
            "INSERT INTO engineering_revisions(id,product_id,revision,status,effective_at,created_at) VALUES(?,?,?,?,?,?)",
            ("rev-flow-a", product_id, "A", "RELEASED", stamp, stamp),
        )
        bom_rows = [
            ("bom-flow-body", "BODY-SS316", "Machined sensor body", 1.0, "EA", 0.02),
            ("bom-flow-seal", "SEAL-12MM", "Fluoroelastomer seal", 1.0, "EA", 0.01),
            ("bom-flow-board", "PCB-FLOW-2", "Flow signal board", 1.0, "EA", 0.00),
        ]
        for item_id, item_code, name, quantity, unit, scrap in bom_rows:
            connection.execute(
                "INSERT INTO bom_items(id,product_id,revision,item_code,item_name,quantity,unit,scrap_rate) VALUES(?,?,?,?,?,?,?,?)",
                (item_id, product_id, "A", item_code, name, quantity, unit, scrap),
            )
        supplier_rows = [
            ("supplier-body", "SUP-BODY-01", "Synthetic stainless supplier", "LOW", ["BODY-SS316"]),
            ("supplier-seal", "SUP-SEAL-01", "Synthetic elastomer supplier", "MEDIUM", ["SEAL-12MM"]),
            ("supplier-board", "SUP-BOARD-01", "Synthetic electronics supplier", "MEDIUM", ["PCB-FLOW-2"]),
        ]
        supplier_ids: dict[str, str] = {}
        qualification_expiry = (date.today() + timedelta(days=365)).isoformat()
        for supplier_id, supplier_code, supplier_name, risk, item_codes in supplier_rows:
            supplier_ids[supplier_code] = supplier_id
            connection.execute(
                "INSERT INTO suppliers(id,supplier_code,name,state,risk_level,created_at) "
                "VALUES(?,?,?,'QUALIFIED',?,?)",
                (supplier_id, supplier_code, supplier_name, risk, stamp),
            )
            connection.execute(
                "INSERT INTO supplier_qualifications(id,supplier_id,decision,item_codes_json,valid_until,evidence,assessed_by,assessed_at) "
                "VALUES(?,?,'APPROVED',?,?,?,'system',?)",
                (secrets.token_hex(16), supplier_id, json.dumps(item_codes), qualification_expiry,
                 "Synthetic starter supplier qualification", stamp),
            )
        instructions = [
            ("wi-machine", "WI-CNC-01", "Machine the sensor body", "Load the approved fixture; confirm the guard and tool offset.", "Keep hands clear of the spindle; simulated station only."),
            ("wi-assemble", "WI-ASM-04", "Assemble the sensor", "Fit the seal, connect the board and record the torque verification.", "Use cut-resistant gloves when handling the body."),
            ("wi-test", "WI-QA-02", "Verify flow response", "Connect the bench simulator and record the reference point.", "Do not connect this demo station to a live process."),
        ]
        for instruction_id, instruction_code, title, content, safety in instructions:
            connection.execute(
                "INSERT INTO work_instructions(id,code,title,revision,content,safety_notes,approved,created_at) VALUES(?,?,?,?,?,?,1,?)",
                (instruction_id, instruction_code, title, "A", content, safety, stamp),
            )
        station_rows = [
            ("station-cnc", "ST-CNC-01", "CNC machining cell", "Machining", "CNC", 60.0),
            ("station-assembly", "ST-ASSY-01", "Sensor assembly bench", "Assembly", "ASSEMBLY", 90.0),
            ("station-test", "ST-TEST-01", "Flow verification bench", "Quality lab", "TEST_BENCH", 45.0),
        ]
        station_ids: dict[str, str] = {}
        for station_id, code, name, area, machine_type, cycle in station_rows:
            station_ids[code] = station_id
            config = {"simulator_only": True, "thresholds": {"temperature": 75, "vibration_rms": 5, "motor_current": 9}}
            connection.execute(
                "INSERT INTO stations(id,code,name,area,machine_type,state,ideal_cycle_seconds,last_heartbeat,config_json) VALUES(?,?,?,?,?,'READY',?,?,?)",
                (station_id, code, name, area, machine_type, cycle, stamp, json.dumps(config, sort_keys=True)),
            )
        routes = [
            ("route-flow-10", 10, "OP-10", "Precision machining", "ST-CNC-01", 60.0, "wi-machine", 0),
            ("route-flow-20", 20, "OP-20", "Subassembly", "ST-ASSY-01", 90.0, "wi-assemble", 1),
            ("route-flow-30", 30, "OP-30", "Functional test", "ST-TEST-01", 45.0, "wi-test", 1),
        ]
        for step_id, sequence, code, name, station_code, cycle, instruction_id, inspect in routes:
            connection.execute(
                "INSERT INTO routing_steps(id,product_id,revision,sequence,code,name,station_code,ideal_cycle_seconds,instruction_id,inspection_required) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (step_id, product_id, "A", sequence, code, name, station_code, cycle, instruction_id, inspect),
            )
        connection.execute(
            "INSERT INTO shifts(id,code,name,starts_at,ends_at,timezone,capacity_units) VALUES(?,?,?,?,?,?,?)",
            ("shift-day", "SHIFT-A", "Day shift", "06:00", "14:00", "America/Sao_Paulo", 240),
        )
        operators = [
            ("operator-014", "OP-014", "Camila Rocha", ["CNC", "ASSEMBLY"]),
            ("operator-021", "OP-021", "Rafael Nunes", ["ASSEMBLY", "QUALITY_BENCH"]),
            ("operator-037", "OP-037", "Joana Lima", ["QUALITY_BENCH", "INSPECTION"]),
        ]
        operator_by_code: dict[str, str] = {}
        for operator_id, code, name, skills in operators:
            operator_by_code[code] = operator_id
            connection.execute(
                "INSERT INTO operators(id,employee_code,display_name,skills_json) VALUES(?,?,?,?)",
                (operator_id, code, name, json.dumps(skills)),
            )
        assignments = {
            "OP-014": ["ST-CNC-01", "ST-ASSY-01"],
            "OP-021": ["ST-ASSY-01", "ST-TEST-01"],
            "OP-037": ["ST-TEST-01"],
        }
        for employee_code, station_codes in assignments.items():
            for station_code in station_codes:
                connection.execute(
                    "INSERT INTO operator_schedules(id,operator_id,shift_id,station_code,work_date,status) VALUES(?,?,?,?,?,'ASSIGNED')",
                    (secrets.token_hex(16), operator_by_code[employee_code], "shift-day", station_code, date.today().isoformat()),
                )
        material_rows = [
            ("mat-body-lot", "RM-BODY-2601", "BODY-SS316", "Machined sensor body", 500.0, "EA", "SUP-SS-114", "SUP-BODY-01"),
            ("mat-seal-lot", "RM-SEAL-2604", "SEAL-12MM", "Fluoroelastomer seal", 600.0, "EA", "SUP-EL-020", "SUP-SEAL-01"),
            ("mat-board-lot", "RM-PCB-2602", "PCB-FLOW-2", "Flow signal board", 400.0, "EA", "SUP-EL-103", "SUP-BOARD-01"),
        ]
        for lot_id, lot_code, item_code, item_name, quantity, unit, supplier_lot, supplier_code in material_rows:
            connection.execute(
                "INSERT INTO material_lots(id,lot_code,item_code,item_name,quantity_received,quantity_available,unit,supplier_lot,received_at,quality_status,location,supplier_id) VALUES(?,?,?,?,?,?,?,?,?,'RELEASED','RM-A-01',?)",
                (lot_id, lot_code, item_code, item_name, quantity, quantity, unit, supplier_lot, stamp, supplier_ids[supplier_code]),
            )
        due = (datetime_from_iso(stamp) + timedelta(days=42)).date().isoformat()
        connection.execute(
            "INSERT INTO calibrations(id,instrument_code,instrument_name,station_code,calibrated_at,due_at,status,certificate_ref,owner) VALUES(?,?,?,?,?,?,?,?,?)",
            ("cal-gauge-007", "GAUGE-007", "Digital bore gauge", "ST-CNC-01", stamp[:10], due, "CURRENT", "CERT-SYN-007", "Metrology"),
        )
        connection.execute(
            "INSERT INTO audit_events(id,actor,action,entity_type,entity_id,details_json,occurred_at) VALUES(?,?,?,?,?,?,?)",
            (secrets.token_hex(16), "system", "catalog.seeded", "product", product_id,
             json.dumps({"synthetic": True, "account_count": len(DEMO_ACCOUNTS)}), stamp),
        )
        return {"seeded": True, "product_code": "FLOW-100", "demo_accounts": sorted(DEMO_ACCOUNTS)}


def datetime_from_iso(value: str):
    """Parse the application's UTC stamp for relative calibration dates."""
    from datetime import datetime

    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def demo_credentials() -> list[dict[str, str]]:
    """List synthetic local-only account names and roles, never return passwords."""
    return [
        {"username": name, "role": role}
        for name, (role, _password) in DEMO_ACCOUNTS.items()
    ]

