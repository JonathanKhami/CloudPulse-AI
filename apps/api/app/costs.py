"""Aggregate a single billing snapshot, screen resources and test a seasonal baseline."""

import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from io import StringIO
from math import ceil
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from app.cost_import import Charge, CostError, example, parse_csv

Source = Literal["example", "upload"]
# JSON floats lose precision for sub-cent AWS charges. CSV also uses fixed-point decimals.
Money = Annotated[
    Decimal, PlainSerializer(lambda n: format(n, "f"), return_type=str, when_used="json")
]
ZERO = Decimal(0)
CENT = Decimal("0.01")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source: Source
    csv: str | None = Field(default=None, repr=False)
    start: date | None = None
    end: date | None = None
    service: str | None = Field(default=None, min_length=1, max_length=120)
    period: Literal["daily", "monthly"] = "daily"


class Point(BaseModel):
    date: str
    cost: Money


class Bucket(Point):
    by_service: dict[str, Money]


class Share(BaseModel):
    service: str
    cost: Money


class Resource(Share):
    resource: str
    days: int
    cpu_p95: float
    memory_p95: float
    underused: bool
    savings: Money


class Comparison(BaseModel):
    date: str
    predicted: Money
    actual: Money


class Forecast(BaseModel):
    days: Literal[7] = 7
    cost: Money
    predictions: list[Point]
    backtest: list[Comparison]
    mae: Money


class Report(BaseModel):
    source: Source
    start: date
    end: date
    minimum: date
    maximum: date
    services: list[str]
    service: str | None
    currency: Literal["USD"] = "USD"
    total: Money
    daily: list[Bucket]
    monthly: list[Bucket]
    breakdown: list[Share]
    resources: list[Resource]
    savings: Money
    forecast: Forecast | None
    notices: list[str]


def _buckets(charges: list[Charge], *, month: bool) -> list[Bucket]:
    groups: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for charge in charges:
        key = charge.day.isoformat()
        groups[key[:7] if month else key][charge.service] += charge.cost
    return [
        Bucket(date=key, cost=sum(values.values(), ZERO), by_service=values)
        for key, values in sorted(groups.items())
    ]


def _resources(charges: list[Charge], span: int) -> list[Resource]:
    groups: dict[tuple[str, str], list[Charge]] = defaultdict(list)
    for row in charges:
        if row.resource is not None:
            groups[(row.service, row.resource)].append(row)

    result = []
    for (service, name), rows in groups.items():
        # One observation per resource per calendar day is enforced at import.
        rank = ceil(0.95 * len(rows)) - 1
        cpu = sorted(row.cpu for row in rows if row.cpu is not None)[rank]
        memory = sorted(row.memory for row in rows if row.memory is not None)[rank]
        cost = sum((row.cost for row in rows), ZERO)
        underused = (
            len(rows) == span
            and span >= 14
            and cpu < 20
            and memory < 40
            and cost > 0
            and all(row.cost >= 0 for row in rows)
        )
        savings = (cost * Decimal("0.30")).quantize(CENT, rounding=ROUND_HALF_UP)
        result.append(
            Resource(
                service=service,
                resource=name,
                cost=cost,
                days=len(rows),
                cpu_p95=cpu,
                memory_p95=memory,
                underused=underused,
                savings=savings if underused else ZERO,
            )
        )
    return sorted(result, key=lambda r: (-r.savings, -r.cost, r.service, r.resource))


def _forecast(daily: list[Bucket], end: date, services: set[str]) -> Forecast | None:
    # No imputation. Need a continuous four-week baseline and an unseen week.
    recent = daily[-35:]
    if len(recent) < 35 or any(
        b.date != (end - timedelta(days=34 - i)).isoformat() or b.by_service.keys() != services
        for i, b in enumerate(recent)
    ):
        return None

    def week(history: list[Bucket]) -> list[Point]:
        anchor = date.fromisoformat(history[-1].date)
        return [
            Point(
                date=(anchor + timedelta(days=i + 1)).isoformat(),
                cost=sum((b.cost for b in history[i::7]), ZERO) / 4,
            )
            for i in range(7)
        ]

    # The last seven actuals are never inputs to the predictions used for validation.
    backtest = [
        Comparison(date=p.date, predicted=p.cost, actual=a.cost)
        for p, a in zip(week(recent[:28]), recent[28:], strict=True)
    ]
    future = week(recent[7:])
    error = sum((abs(item.actual - item.predicted) for item in backtest), ZERO) / 7
    return Forecast(
        cost=sum((p.cost for p in future), ZERO),
        predictions=future,
        backtest=backtest,
        mae=error.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP),
    )


def report(selection: Selection) -> Report:
    # 12 integer + 18 fractional digits, plus up to 50,000 terms and forecast division.
    with localcontext() as ctx:
        ctx.prec = 42
        return _build(selection)


def _build(selection: Selection) -> Report:
    if selection.source == "example":
        if selection.csv is not None:
            raise CostError("Choose the upload source to analyze a CSV.")
        charges, notices = example(), []
    else:
        if not selection.csv:
            raise CostError("Select a CSV to analyze.")
        charges, notices = parse_csv(selection.csv)

    minimum, maximum = min(row.day for row in charges), max(row.day for row in charges)
    start, end = selection.start or minimum, selection.end or maximum
    if not minimum <= start <= end <= maximum:
        raise CostError("Choose an ordered range within the available billing dates.")
    services = sorted({row.service for row in charges})
    if selection.service is not None and selection.service not in services:
        raise CostError("Choose a service listed in the source file.")
    selected = {selection.service} if selection.service else set(services)
    rows = [row for row in charges if start <= row.day <= end and row.service in selected]
    span = (end - start).days + 1
    daily = _buckets(rows, month=False)
    monthly = _buckets(rows, month=True)
    amounts = defaultdict(Decimal)
    for row in rows:
        amounts[row.service] += row.cost
    breakdown = [
        Share(service=name, cost=value)
        for name, value in sorted(amounts.items(), key=lambda pair: (-pair[1], pair[0]))
    ]
    resources = _resources(rows, span)
    forecast = _forecast(daily, end, selected)
    if not rows:
        notices.append("No charges were reported for this service in the selected dates.")
    elif len(daily) < span or any(b.by_service.keys() != selected for b in daily):
        notices.append(
            "Some daily service costs are missing. Totals include only recorded charges."
        )
    if not resources:
        notices.append("Resource screening requires daily CPU and memory readings by resource.")
    elif span < 14 or any(r.days < span for r in resources):
        notices.append("Savings estimates need at least 14 days and complete resource history.")
    if forecast is None:
        notices.append("The forecast needs 35 complete days ending on the selected end date.")
    return Report(
        source=selection.source,
        start=start,
        end=end,
        minimum=minimum,
        maximum=maximum,
        services=services,
        service=selection.service,
        total=sum(amounts.values(), ZERO),
        daily=daily,
        monthly=monthly,
        breakdown=breakdown,
        resources=resources,
        savings=sum((r.savings for r in resources), ZERO),
        forecast=forecast,
        notices=notices,
    )


def export(report: Report, period: Literal["daily", "monthly"]) -> str:
    """Each exported period uses precisely the service amounts in the response."""
    out = StringIO()
    writer = csv.writer(out)
    services = [share.service for share in report.breakdown]
    writer.writerow([period, *(name + " ($)" for name in services), "Total costs ($)"])
    for row in report.daily if period == "daily" else report.monthly:
        values = [format(row.by_service[s], "f") if s in row.by_service else "" for s in services]
        writer.writerow([row.date, *values, format(row.cost, "f")])
    return out.getvalue()
