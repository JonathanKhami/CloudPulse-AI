"""Read a bounded USD billing export. Nothing here writes files or contacts AWS."""

import csv
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from math import sin

MAX_BYTES = 1024 * 1024
MAX_ROWS = 50_000
MAX_SERVICES = 100
MAX_RESOURCES = 500
MAX_DAYS = 731
DETAIL = ("date", "service", "resource", "cost_usd", "cpu_pct", "memory_pct")
SUMMARY = ("date", "service", "cost_usd")
_USD = re.compile(r"\s*\(\s*(?:\$|USD)\s*\)$", re.I)
_AMOUNT = re.compile(
    r"[+-]?(?:[0-9]{1,16}(?:\.[0-9]{0,18})?|\.[0-9]{1,18})(?:[Ee][+-]?[0-9]{1,2})?"
)
_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ZERO = Decimal(0)


class CostError(ValueError):
    """A safe explanation for the user, without displaying untrusted cells."""


@dataclass(frozen=True, slots=True)
class Charge:
    day: date
    service: str
    cost: Decimal
    resource: str | None = None
    cpu: float | None = None
    memory: float | None = None


def _date(raw: str, line: int) -> date:
    if _ISO.fullmatch(raw):
        try:
            value = date.fromisoformat(raw)
            if 2000 <= value.year <= 9998:
                return value
        except ValueError:
            pass
    raise CostError(f"Row {line} needs a calendar date in YYYY-MM-DD format.")


def _name(raw: str, line: int) -> str:
    # Names are used as CSV column headers. Reject spreadsheet formulas and control bytes.
    if not (raw and raw[0].isalnum() and raw.isascii() and raw.isprintable() and len(raw) <= 120):
        raise CostError(
            f"Row {line} needs a service or resource name starting with a letter or digit."
        )
    return raw


def _amount(raw: str, line: int) -> Decimal:
    if _AMOUNT.fullmatch(raw):
        amount = Decimal(raw)
        if amount.as_tuple().exponent >= -18 and abs(amount) < 10**12:
            return amount
    raise CostError(f"Row {line} needs a USD amount with up to 18 fractional digits.")


def _usage(raw: str, line: int) -> float:
    value = Decimal(raw) if _AMOUNT.fullmatch(raw) else None
    if value is None or not 0 <= value <= 100:
        raise CostError(f"Row {line} needs CPU and memory percentages from 0 to 100.")
    return float(value)


def _normal(row: list[str], line: int) -> Charge:
    day, service = _date(row[0], line), _name(row[1], line)
    if len(row) == 3:
        return Charge(day, service, _amount(row[2], line))
    resource, cost, cpu, memory = row[2:]
    if not any((resource, cpu, memory)):
        return Charge(day, service, _amount(cost, line))
    if not all((resource, cpu, memory)):
        raise CostError(
            f"Row {line} needs a resource, CPU and memory together, or all three blank."
        )
    return Charge(
        day,
        service,
        _amount(cost, line),
        _name(resource, line),
        _usage(cpu, line),
        _usage(memory, line),
    )


def _rows(text: str) -> Iterator[tuple[int, list[str]]]:
    stream = csv.reader(StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        for cells in stream:
            if len(cells) > MAX_SERVICES + 2:
                raise CostError(f"Use at most {MAX_SERVICES} service columns.")
            if any(len(cell) > 160 for cell in cells):
                raise CostError(f"Row {stream.line_num} contains a field over 160 characters.")
            if cells and any(cell.strip() for cell in cells):
                yield stream.line_num, [cell.strip() for cell in cells]
    except csv.Error:
        raise CostError("Invalid CSV. Check the quotes, column lengths and commas.") from None


def _reconcile(expected: Decimal, actual: Decimal, line: int, notices: list[str]) -> None:
    # Native exports sometimes round the total separately from the individual cells.
    if abs(expected - actual) > Decimal("0.000001"):
        raise CostError(f"Row {line} has a total that does not match the service charges.")
    note = "Totals differ by at most $0.000001 due to rounding. Reports use the service amounts."
    if expected != actual and note not in notices:
        notices.append(note)


def parse_csv(text: str) -> tuple[list[Charge], list[str]]:
    """Accept native Cost Explorer by-service rows or normalized resource-day records."""
    rows = _rows(text)
    _, header = next(rows, (0, []))
    if not header:
        raise CostError("Choose a CSV with column names and at least one day of costs.")
    normalized = tuple(cell.lower() for cell in header) in (DETAIL, SUMMARY)
    has_total = False
    columns: list[str] = []
    if not normalized:
        first = _USD.sub("", header[0]).lower()
        if first not in {"service", "cost", "costs", "date", "time"} or len(header) < 2:
            raise CostError(
                "Use a daily AWS Cost Explorer CSV grouped by Service or the example CSV format."
            )
        has_total = _USD.sub("", header[-1]).lower() in {"total", "total cost", "total costs"}
        labels = header[1:-1] if has_total else header[1:]
        if not labels or any(not _USD.search(cell) for cell in labels):
            raise CostError("Use AWS service columns ending in ($) or (USD).")
        columns = [_name(_USD.sub("", cell).strip(), 1) for cell in labels]
        if len(set(columns)) != len(columns) or len(columns) > MAX_SERVICES:
            raise CostError(f"Use up to {MAX_SERVICES} distinct AWS service columns.")

    notices: list[str] = []
    charges: list[Charge] = []
    services: set[str] = set()
    resources: set[tuple[str, str]] = set()
    seen: dict[tuple[date, str], set[str | None]] = {}
    totals: tuple[int, list[Decimal]] | None = None
    combined = [_ZERO for _ in columns]
    for line, row in rows:
        if len(row) != len(header):
            raise CostError(f"Row {line} has a different column count from the header.")
        if normalized:
            batch = [_normal(row, line)]
        else:
            values = [_amount(cell or "0", line) for cell in row[1:]]
            if has_total:
                if not row[-1]:
                    raise CostError(f"Row {line} needs a total cost.")
                total = values.pop()
                _reconcile(total, sum(values, _ZERO), line, notices)
            if row[0].lower() in {"service total", "service totals", "total", "total costs"}:
                if totals:
                    raise CostError("The CSV has multiple service total rows.")
                totals = (line, values)
                continue
            day = _date(row[0], line)
            batch = []
            for i, (service, value) in enumerate(zip(columns, values, strict=True)):
                batch.append(Charge(day, service, value))
                combined[i] += value

        for charge in batch:
            if charge.service.lower() in {"total", "total cost", "total costs"}:
                raise CostError(f"Row {line} uses a reserved total label as a service name.")
            group = seen.setdefault((charge.day, charge.service), set())
            if charge.resource in group or None in group or (charge.resource is None and group):
                raise CostError(f"Row {line} duplicates or overlaps an earlier daily charge.")
            group.add(charge.resource)
            services.add(charge.service)
            if charge.resource:
                resources.add((charge.service, charge.resource))
            charges.append(charge)
        if (
            len(charges) > MAX_ROWS
            or len(services) > MAX_SERVICES
            or len(resources) > MAX_RESOURCES
        ):
            raise CostError("Limit the export to 50,000 charges, 100 services and 500 resources.")

    if not charges:
        raise CostError("The CSV contains no daily charges.")
    if (max(c.day for c in charges) - min(c.day for c in charges)).days >= MAX_DAYS:
        raise CostError(f"Select at most {MAX_DAYS} calendar days per file.")
    if totals:
        for expected, actual in zip(totals[1], combined, strict=True):
            _reconcile(expected, actual, totals[0], notices)
    return charges, notices


def example() -> list[Charge]:
    """Four months of fictitious daily charges and compute utilization in UTC."""
    records = []
    for i in range(120):
        day = date(2026, 1, 1) + timedelta(days=i)
        load = 0.66 if day.weekday() >= 5 else 1.0
        growth = 1 + i / 450
        event = 1.6 if i in {25, 68, 69, 101} else 1.0
        demand = load * growth * event * (1 + 0.07 * sin(i * 0.8))

        def usd(amount: float) -> Decimal:
            return Decimal(f"{amount:.2f}")

        records.extend(
            [
                Charge(
                    day,
                    "Amazon EC2",
                    usd(12 + 11 * demand),
                    "api-prod-01",
                    round(42 * demand, 1),
                    round(58 + 4 * sin(i), 1),
                ),
                Charge(
                    day,
                    "Amazon EC2",
                    usd(8 + 0.9 * load),
                    "worker-stage-02",
                    round(6 * demand, 1),
                    round(18 + 4 * sin(i), 1),
                ),
                Charge(
                    day,
                    "Amazon EC2",
                    usd(5.5 + 0.5 * load),
                    "batch-dev-01",
                    round(10 * demand, 1),
                    round(26 + 4 * sin(i), 1),
                ),
                Charge(
                    day,
                    "Amazon RDS",
                    usd(12 + 5 * demand),
                    "orders-primary",
                    round(28 * demand, 1),
                    round(62 + 7 * sin(i), 1),
                ),
                Charge(
                    day,
                    "Amazon RDS",
                    usd(6 + growth),
                    "reports-stage",
                    round(7 * demand, 1),
                    round(22 + 2 * sin(i), 1),
                ),
                Charge(day, "Amazon S3", usd(7.6 * growth + 0.5 * demand)),
                Charge(day, "AWS Lambda", usd(2.8 * demand)),
                Charge(day, "Amazon CloudFront", usd(5.5 * demand)),
            ]
        )
    return records


def template() -> str:
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(DETAIL)
    for row in example():
        writer.writerow((row.day, row.service, row.resource, row.cost, row.cpu, row.memory))
    return out.getvalue()
