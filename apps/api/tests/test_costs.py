"""Reconcile source cells through forecasts, the local API and the downloaded CSV."""

import csv
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import StringIO

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app import costs, monitor
from app.collector import Collector
from app.cost_import import MAX_BYTES, CostError, template
from app.main import create_app
from app.schemas import Sample
from app.storage import migrate

BASE = "/api/v1/costs"
REPORT = BASE + "/report"
EXPORT = BASE + "/export"
CSV = (
    '\ufeff"Service","EC2-Instances($)","Amazon S3 ($)","Credits(USD)","Total costs($)"\r\n'
    '"Service total","3.1303","1.22","-0.2","4.1503"\r\n'
    '"2026-02-01","2.0102","1","","3.0102"\r\n'
    '"2026-01-31","1.0201","0.02","-0.2","0.8401"\r\n'
    '"2026-01-30","0.1","0.2","","0.3"\r\n'
)
NORMAL = "date,service,cost_usd\n"
DETAIL = "date,service,resource,cost_usd,cpu_pct,memory_pct\n"


def upload(text: str, **kwargs) -> costs.Report:
    return costs.report(costs.Selection(source="upload", csv=text, **kwargs))


def test_cost_explorer_reconciles_before_filtering_and_never_counts_totals_twice():
    result = upload(CSV)
    assert result.total == Decimal("4.1503")
    assert result.resources == [] and result.savings == 0 and result.forecast is None
    assert [b.date for b in result.monthly] == ["2026-01", "2026-02"]
    assert result.monthly[0].cost == Decimal("1.1401")
    assert result.daily[0].by_service["Credits"] == 0
    for rows in (result.daily, result.monthly, result.breakdown):
        assert sum(r.cost for r in rows) == result.total
    for point in result.daily + result.monthly:
        assert sum(point.by_service.values()) == point.cost
    for changed in (
        CSV.replace("4.1503", "4.25"),
        CSV.replace("0.8401", "1.0401"),
        CSV.replace("3.1303", "3.1403").replace("1.22", "1.21"),
    ):
        with pytest.raises(CostError, match="total"):
            upload(changed, start=date(2026, 2, 1), service="Amazon S3")


def test_native_rounding_tolerance_is_visible_and_service_cells_stay_exact():
    report = upload(CSV.replace("0.8401", "0.8401000001").replace("Service", "Costs ($)", 1))
    assert report.total == Decimal("4.1503") and "rounding" in report.notices[0]
    result = upload(NORMAL + "2026-04-01,A,999999999999.000000000000000001\n2026-04-01,B,1e-18")
    assert result.model_dump(mode="json")["total"] == "999999999999.000000000000000002"


def test_gaps_do_not_create_costs_or_availability():
    report = upload(NORMAL + "2026-04-01,A,0.004\n2026-04-03,B,3.2")
    assert len(report.daily) == 2 and report.forecast is None and report.notices
    assert "B" not in report.daily[0].by_service
    missing = upload(
        NORMAL + "2026-04-01,A,0.004\n2026-04-03,B,3.2",
        service="A",
        start=date(2026, 4, 2),
    )
    assert not missing.daily and not missing.breakdown and missing.total == 0
    assert "No charges" in missing.notices[0]


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "service,EC2(EUR)\n2026-04-01,1",
        "service,EC2($),EC2($)\n2026-04-01,1,2",
        "service,EC2($),Total costs($)\n2026-04-01,1,",
        "service,EC2($)\nService total,3",
        "service,EC2($)\n2026-01-01,1\nService total,1\nService total,1",
        NORMAL + "2026-04-01,A,12\n2026-04-01,A,1",
        NORMAL + "2026-02-30,A,1",
        NORMAL + "2026-04-01,Total costs,2",
        NORMAL + "2026-01-01,A,1\n2028-01-02,A,1",
        NORMAL + '2026-04-01,"ABC,2',
        NORMAL + "2026-04-01,=1+2,1",
        NORMAL + "2026-04-01,  @ABC,1",
        NORMAL + '2026-04-01,"X\nY",1',
        NORMAL + "2026-04-01,A,1,2",
        NORMAL + "2026-04-01,A,NaN",
        NORMAL + "2026-04-01,A,inf",
        NORMAL + "2026-04-01,A,1e1000",
        NORMAL + "2026-04-01,A,1e-19",
        DETAIL + "2026-04-01,A,@x,1,20,30",
        DETAIL + "2026-04-01,A,x,1,20,",
        DETAIL + "2026-04-01,A,x,1,101,30",
        DETAIL + "2026-04-01,A,x,1,20,-1",
        DETAIL + "2026-04-01,A,x,1,20,30\n2026-04-01,A,,2,,",
        DETAIL + "2026-04-01,A,,2,,\n2026-04-01,A,x,1,20,30",
    ],
)
def test_invalid_or_ambiguous_input_rejected(bad: str):
    with pytest.raises(CostError):
        upload(bad)


def test_resource_p95_screen_requires_complete_history_and_low_usage_on_both_dimensions():
    rows = []
    for day in range(1, 21):
        stamp = f"2026-01-{day:02}"
        rows.extend(
            [
                f"{stamp},Compute,idle,0.41,{100 if day == 20 else 9},12",
                f"{stamp},Compute,active,1,{99 if day >= 19 else 12},19",
                f"{stamp},Compute,cpu,1,20,30",
                f"{stamp},Compute,memory,1,1,40",
                f"{stamp},Compute,credited,{-1 if day == 15 else 2},1,1",
            ]
        )
        if day != 3:
            rows.append(f"{stamp},Compute,gap,1,1,1")
    details = DETAIL + "\n".join(rows)
    result = upload(details)
    assert len(result.resources) == 6
    assert [r.resource for r in result.resources if r.underused] == ["idle"]
    assert result.resources[0].cpu_p95 == 9
    assert result.savings == Decimal("2.46")
    assert upload(details, end=date(2026, 1, 13)).savings == 0
    assert upload(details, end=date(2026, 1, 14)).resources[0].resource == "credited"


def test_forecast_compares_held_out_week_without_leakage():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(35)]
    cells = [f"{day},A,{i % 7 + 1}" for i, day in enumerate(days)]
    baseline = upload(NORMAL + "\n".join(cells))
    assert baseline.forecast and baseline.forecast.mae == 0
    cells[-1] = f"{days[-1]},A,77"
    result = upload(NORMAL + "\n".join(cells))
    test = result.forecast
    assert test and test.mae == 10
    assert test.backtest[-1].predicted == 7 and test.backtest[-1].actual == 77
    assert test.predictions[0].date == "2026-02-05"
    assert test.predictions[-1].cost == Decimal("24.5")
    assert sum(item.cost for item in test.predictions) == test.cost == Decimal("45.5")
    assert not upload(NORMAL + "\n".join(cells[1:])).forecast
    assert not upload(NORMAL + "\n".join([*cells, f"{days[1]},B,4"])).forecast


def test_example_is_reproducible_and_matches_imported_template():
    example = costs.report(costs.Selection(source="example"))
    assert example.model_copy(update={"source": "upload"}) == upload(template())
    assert len(example.daily) == 120 and len(example.monthly) == 4
    assert example.total == Decimal("9648.28") and example.savings == Decimal("788.27")
    assert example.forecast and example.forecast.cost == Decimal("584.4675")


@pytest.fixture
def client(url: sa.URL, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    migrate(url)
    monkeypatch.setattr(monitor, "INTERVAL", 600)
    sample = Sample(time=datetime.now(UTC), cpu=4, memory=22, disk=30)
    monkeypatch.setattr(Collector, "collect", lambda *_: (sample, []))
    with TestClient(
        create_app(url), base_url="http://127.0.0.1:3000", client=("127.0.0.1", 51000)
    ) as api:
        yield api


@pytest.mark.parametrize("period", ["daily", "monthly"])
def test_filtered_export_and_report_match(client: TestClient, period: str):
    body = dict(
        source="upload",
        csv=CSV,
        period=period,
        service="EC2-Instances",
        start="2026-01-31",
        end="2026-02-01",
    )
    response = client.post(REPORT, json=body)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["total"] == "3.0303" and data["minimum"] == "2026-01-30"
    assert len(data["services"]) == 3
    result = client.post(EXPORT, json=body)
    assert result.headers["content-type"].startswith("text/csv")
    assert f"upload-{period}.csv" in result.headers["content-disposition"]
    rows = list(csv.reader(StringIO(result.text)))
    assert rows[0] == [period, "EC2-Instances ($)", "Total costs ($)"]
    assert rows[1:] == [[b["date"], b["cost"], b["cost"]] for b in data[period]]
    assert client.app.state.monitor.traffic.summarize() == (None, None, 0)


def test_local_import_is_bounded_stateless_and_does_not_echo_invalid_values(client: TestClient):
    url = BASE + "/example.csv"
    assert client.get(url).text == template()
    assert client.request("GET", url, content=b"x").status_code == 422
    assert (
        client.post(REPORT, json={}, headers={"origin": "https://example.com"}).status_code == 403
    )
    assert client.post(EXPORT + "?source=example", json={}).status_code == 422
    assert client.post(REPORT, content=b"{}").status_code == 415
    for size in [MAX_BYTES + 1, MAX_BYTES * 3 + 1]:
        assert client.post(REPORT, json={"source": "upload", "csv": "x" * size}).status_code == 413
    valid = {"source": "upload", "csv": NORMAL + "2026-01-01,PrivateTag,1"}
    assert client.post(REPORT, json=valid).status_code == 200
    assert "PrivateTag" not in client.post(REPORT, json={"source": "example"}).text
    for bad in (
        {"source": "upload"},
        {"source": "example", "csv": "PrivateTag"},
        {**valid, "service": "missing"},
        {**valid, "end": "2025-12-31"},
        {**valid, "auth": "PrivateTag"},
        {**valid, "period": "weekly"},
        {**valid, "csv": NORMAL + "2026-01-01,=PrivateTag,4"},
        {**valid, "csv": NORMAL + "2026-01-01,X,PrivateTag"},
    ):
        result = client.post(REPORT, json=bad)
        assert result.status_code == 422 and "PrivateTag" not in result.text
