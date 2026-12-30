"""Individuals and moving-range analysis of recorded production inspections."""

from __future__ import annotations

from math import fsum
from typing import Any

from .database import Database, rows_dict
from .validation import Conflict, DomainError, NotFound, choice, code, integer, text


MOVING_RANGE_D2 = 1.128
MIN_CONTROL_SAMPLES = 3
RUN_LENGTH = 8
TREND_LENGTH = 6


def analyze_individuals(values: list[float], lower: float, upper: float) -> dict[str, Any]:
    """Calculate descriptive statistics and individuals/moving-range signals.

    The natural process spread is estimated from the mean of consecutive
    moving ranges divided by d2 for pairs. Capability is omitted when the
    estimate is zero or the sample is too small; it is not infinite.
    """
    if not values:
        return {
            "sample_count": 0, "mean": None, "minimum": None, "maximum": None,
            "mean_moving_range": None, "estimated_sigma": None,
            "control_lower": None, "control_upper": None,
            "cp": None, "cpk": None, "signals": [], "points": [],
        }
    count = len(values)
    mean = fsum(values) / count
    ranges = [abs(values[index] - values[index - 1]) for index in range(1, count)]
    mean_range = fsum(ranges) / len(ranges) if ranges else None
    enough = count >= MIN_CONTROL_SAMPLES and mean_range is not None
    sigma = mean_range / MOVING_RANGE_D2 if enough else None
    lower_control = mean - 3 * sigma if sigma is not None else None
    upper_control = mean + 3 * sigma if sigma is not None else None
    cp = (upper - lower) / (6 * sigma) if sigma and sigma > 0 else None
    cpk = min(upper - mean, mean - lower) / (3 * sigma) if sigma and sigma > 0 else None
    points: list[dict[str, Any]] = []
    for index, value in enumerate(values):
        points.append({
            "index": index + 1,
            "value": value,
            "moving_range": None if index == 0 else ranges[index - 1],
            "outside_specification": value < lower or value > upper,
            "outside_control": bool(
                sigma and lower_control is not None and upper_control is not None
                and (value < lower_control or value > upper_control)
            ),
        })
    signals = _signals(values, mean, sigma, lower_control, upper_control)
    return {
        "sample_count": count,
        "mean": mean,
        "minimum": min(values),
        "maximum": max(values),
        "mean_moving_range": mean_range,
        "estimated_sigma": sigma,
        "control_lower": lower_control,
        "control_upper": upper_control,
        "cp": cp,
        "cpk": cpk,
        "signals": signals,
        "points": points,
    }


def _signals(
    values: list[float], mean: float, sigma: float | None,
    lower_control: float | None, upper_control: float | None,
) -> list[dict[str, Any]]:
    """Report outlying points, same-side runs and monotonic trends by index."""
    signals: list[dict[str, Any]] = []
    if sigma is None or sigma == 0 or lower_control is None or upper_control is None:
        return signals
    for index, value in enumerate(values):
        if value < lower_control or value > upper_control:
            signals.append({"rule": "BEYOND_3_SIGMA", "start": index + 1, "end": index + 1})
    for index in range(RUN_LENGTH - 1, len(values)):
        window = values[index + 1 - RUN_LENGTH:index + 1]
        same_side = all(value > mean for value in window) or all(value < mean for value in window)
        if same_side:
            signals.append({"rule": "EIGHT_ON_ONE_SIDE", "start": index + 2 - RUN_LENGTH, "end": index + 1})
    for index in range(TREND_LENGTH - 1, len(values)):
        window = values[index + 1 - TREND_LENGTH:index + 1]
        ascending = all(first < second for first, second in zip(window, window[1:]))
        descending = all(first > second for first, second in zip(window, window[1:]))
        if ascending or descending:
            signals.append({"rule": "SIX_TREND", "start": index + 2 - TREND_LENGTH, "end": index + 1})
    return signals


class SpcService:
    """Compute a traceable, revision-specific control chart from SQLite results."""

    def __init__(self, database: Database):
        self.database = database

    def characteristics(self, product_code: str, revision: str) -> list[dict[str, Any]]:
        """List available characteristics and phases for one engineering revision."""
        normalized_product = code(product_code, "product_code")
        normalized_revision = code(revision, "revision")
        with self.database.read() as connection:
            self._require_revision(connection, normalized_product, normalized_revision)
            rows = connection.execute(
                "SELECT i.characteristic,i.phase,COUNT(*) AS sample_count,"
                "MIN(i.inspected_at) AS first_inspected_at,MAX(i.inspected_at) AS last_inspected_at "
                "FROM inspections i JOIN work_orders w ON w.id=i.order_id "
                "JOIN products p ON p.id=w.product_id WHERE p.code=? AND w.revision=? "
                "GROUP BY i.characteristic,i.phase ORDER BY i.characteristic,i.phase",
                (normalized_product, normalized_revision),
            ).fetchall()
        return rows_dict(rows)

    def chart(
        self, product_code: str, revision: str, characteristic: str,
        phase: str = "FINAL", limit: int = 200,
    ) -> dict[str, Any]:
        """Return a bounded I-MR chart for equivalent inspection specifications."""
        normalized_product = code(product_code, "product_code")
        normalized_revision = code(revision, "revision")
        normalized_name = text(characteristic, "characteristic", 120)
        normalized_phase = choice(phase, "phase", {"FINAL", "IN_PROCESS", "REINSPECTION"})
        sample_limit = integer(limit, "limit", 2, 1000)
        with self.database.read() as connection:
            self._require_revision(connection, normalized_product, normalized_revision)
            rows = connection.execute(
                "SELECT i.id,i.characteristic,i.phase,i.measured_value,i.lower_limit,i.upper_limit,"
                "i.outcome,i.inspected_at,w.order_code,l.lot_code,u.username AS inspector "
                "FROM inspections i JOIN work_orders w ON w.id=i.order_id "
                "JOIN products p ON p.id=w.product_id JOIN lots l ON l.id=i.lot_id "
                "JOIN users u ON u.id=i.inspector_id "
                "WHERE p.code=? AND w.revision=? AND i.characteristic=? AND i.phase=? "
                "ORDER BY i.inspected_at DESC,i.rowid DESC LIMIT ?",
                (normalized_product, normalized_revision, normalized_name, normalized_phase, sample_limit),
            ).fetchall()
        records = list(reversed(rows_dict(rows)))
        specifications = {(float(row["lower_limit"]), float(row["upper_limit"])) for row in records}
        if len(specifications) > 1:
            raise Conflict("Inspection limits changed within the selected sample; analyze consistent specifications separately")
        specification = next(iter(specifications), None)
        statistics = analyze_individuals(
            [float(row["measured_value"]) for row in records],
            specification[0] if specification else 0.0,
            specification[1] if specification else 0.0,
        )
        for point, source in zip(statistics["points"], records):
            point.update({
                "inspection_id": source["id"], "order_code": source["order_code"],
                "lot_code": source["lot_code"], "inspector": source["inspector"],
                "outcome": source["outcome"], "inspected_at": source["inspected_at"],
            })
        return {
            "product_code": normalized_product, "revision": normalized_revision,
            "characteristic": normalized_name, "phase": normalized_phase,
            "sample_limit": sample_limit,
            "specification_lower": specification[0] if specification else None,
            "specification_upper": specification[1] if specification else None,
            "method": "INDIVIDUALS_MOVING_RANGE_D2_1.128",
            "interpretation": "Exploratory limits use the selected sample; review measurement system and stability before using capability.",
            **statistics,
        }

    @staticmethod
    def _require_revision(connection: Any, product_code: str, revision: str) -> None:
        """Distinguish an empty existing revision from an unknown product revision."""
        record = connection.execute(
            "SELECT r.id FROM engineering_revisions r JOIN products p ON p.id=r.product_id "
            "WHERE p.code=? AND r.revision=?", (product_code, revision),
        ).fetchone()
        if record is None:
            raise NotFound("Product revision was not found")
