# Cost Optimization

## Try the example

Open **Cost Optimization** in the local dashboard. The example covers January 1 through April 30, 2026. It uses synthetic weekday demand, gradual growth, occasional spikes and five fictional compute resources. The figures below are reproducible examples. They do not describe an AWS account, real prices or realized savings.

1. Compare the 120 daily totals with the four monthly totals. Both sum to **$9,648.28**. January contributes $2,393.98, February $2,213.47, March $2,533.48 and April $2,507.35.
2. Filter to **Amazon EC2** and April 1–30. The filtered total is **$1,178.53**. Export the daily report. Sum its 30 daily amounts and compare them with the single row in the monthly export.
3. Return to the full example. Three of five resources meet the review rule. At an assumed 30% lower cost, the potential difference over the **entire 120 days** is $788.27.
4. Download the example CSV and import it as a file. The input label changes, but the amounts and screening results should match. The file remains synthetic after import.

## Bring an authorized export

CloudPulse reads an existing CSV on your computer. It has no AWS client, credentials, provisioning or billing actions. Use only exports you are authorized to analyze and remove sensitive information before importing. The browser sends the selected CSV with each request to the loopback API. The server validates and aggregates it in memory. It never writes billing rows to the monitoring database or sends them to an AI model. Refreshing the page clears the selection. A file you export remains on your computer.

### AWS Cost Explorer

Use a **daily** USD cost report grouped by **Service**. Choose the cost metric you intend to analyze in Cost Explorer before downloading. Keep one consistent metric, currency and account scope. A daily unblended-cost export and an amortized-cost export answer different questions. CloudPulse cannot infer the chosen basis, detect a partial billing day, verify the uploader or reconcile against charges outside the file.

The reader accepts a date column headed `Service`, `Date`, `Time`, `Cost` or `Costs`, followed by service names ending in `($)` or `(USD)`. A final total column and a service total row are optional. Here is a fictional example.

```csv
Service,EC2-Instances($),Amazon S3($),Credits($),Total costs($)
Service total,12.045,1.25,-0.20,13.095
2026-01-31,5.005,0.50,-0.20,5.305
2026-02-01,7.040,0.75,,7.790
```

The importer checks supplied daily and service totals **before** filtering. It accepts a discrepancy up to $0.000001 with a rounding notice. A larger discrepancy rejects the entire import. The report sums the underlying charges exactly using decimal arithmetic. A blank service cell in this format represents zero spend. Missing dates remain absent. Credits count as negative spend.

Service totals alone provide no utilization evidence. To screen resources, use the format below.

### Normalized daily records

For a simple service report, use `date,service,cost_usd`. For resource review, combine authorized daily charges by resource with the same day's CPU and memory percentages from a monitoring source. Use a stable pseudonym per resource and align the reporting dates across inputs. Each row represents a distinct charge for one day.

```csv
date,service,resource,cost_usd,cpu_pct,memory_pct
2026-01-31,Amazon EC2,worker-a,4.25,13.5,31
2026-01-31,Amazon EC2,worker-b,5.90,43,60
2026-01-31,Amazon S3,,0.87,,
```

Leave resource and both utilization fields blank together for an aggregate service charge. Never mix a service total with individual resource costs for the same day and service. Missing observations must stay missing. Avoid inserting zeroes for unavailable utilization. Percentages must be between 0 and 100.

The file must be comma-separated UTF-8 with ISO dates and USD numbers without currency symbols or thousands separators. The reader accepts up to 1 MiB, 50,000 charges, 100 services, 500 service/resource pairs and 731 calendar days. Use printable ASCII names up to 120 characters starting with a letter or digit. Service names `Total`, `Total cost` and `Total costs` are reserved for totals. Name restrictions also keep spreadsheet formulas out of exported names. Duplicate or overlapping rows, invalid dates and non-finite values reject the file. The reader accepts signed amounts under one trillion dollars in magnitude with up to 18 decimal places.

## How to explain the calculations

**Totals.** Inclusive date and service filters apply to daily records first. Monthly results group those same records by calendar month. A partial month includes just the selected days. The chart rounds dollar labels for display. JSON and CSV preserve decimal amounts, so use the exported amounts when reconciling small charges. Missing service entries remain blank in exports. The dashboard leaves gaps out of the total.

**Resource review.** For each resource, sort daily CPU and memory observations separately. Take the value at rank `ceil(0.95 × days)` counting from one. A candidate needs CPU p95 below 20%, memory p95 below 40%, positive spend, no credits and observations on every selected day across at least 14 days. The screen uses the daily measurements supplied in the file. It can miss short peaks. Review peak load, latency targets, storage, network needs and existing commitments before making decisions.

**Potential savings.** Assume an alternative configuration can serve the same load at 70% of the recorded cost. Multiply each candidate's selected-period spend by 0.30, round half up to cents, and add the differences. A resource with $100 in eligible charges contributes $30 to the scenario. No pricing catalog or instance resizing is involved. No estimate is justified when utilization is missing.

**Outlook and validation.** A seven-day forecast requires all selected services on each of the last 35 days. First use the earliest 28 of those days to predict the final seven. For each weekday, average its four preceding observations. Compare each prediction with the actual net spend for that day. Daily mean absolute error is the sum of the seven absolute differences divided by seven. Then roll the input window forward a week to forecast the next seven days after the selected end date.

In the full example, the held-out April 24–30 week has a daily mean absolute error of about **$1.91**. The estimated total for May 1–7 is **$584.47**. A single historical week offers limited evidence. New deployments, one-time credits and rate changes can shift the next bill substantially.

## Local HTTP API

| Route | Result |
| --- | --- |
| `GET /api/v1/costs/example.csv` | Download the synthetic charge and utilization rows. |
| `POST /api/v1/costs/report` | Return selected totals, service shares, date buckets, resource screens, forecast, held-out comparisons and notices. |
| `POST /api/v1/costs/export` | Download daily or monthly totals with one column per selected service. |

Send JSON to the two POST endpoints. All dates are inclusive. Omit filters to use the full range and all services. The export period defaults to `daily`. The report always includes both granularities.

```json
{
  "source": "example",
  "start": "2026-04-01",
  "end": "2026-04-30",
  "service": "Amazon EC2",
  "period": "monthly"
}
```

For a file, use `"source": "upload"` with a `csv` field containing the text itself. The API accepts no file paths, remote URLs or query parameters. The JSON request limit is 3 MiB including escapes. HTTP 413 indicates an oversized input, 415 requires JSON and 422 identifies a validation issue. Validation messages omit the offending cell values.

Run the regression tests from the repository root after local setup.

```sh
cd apps/api && .venv/bin/python -m pytest -q tests/test_costs.py
```
