# Comparing anomaly scores with incident rules

On this synthetic replay, **the default rules detected 34 of 50 faulty readings** and raised alerts on three healthy readings. Isolation Forest detected 27 of 50 and flagged eight healthy readings. Keep the incident rules in charge of alerting and use anomaly scores to help investigate unusual activity.

| Detector | True positives | False positives | True negatives | False negatives | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Isolation Forest | 27 | 8 | 182 | 23 | 77.14% | 54.00% | 63.53% |
| Default incident rules | 34 | 3 | 187 | 16 | 91.89% | 68.00% | 78.16% |

One decision covers **one five-second reading**. Precision is the share of flagged readings that had a fault. Recall is the share of faulty readings that were flagged. F1 is the harmonic mean of precision and recall. Undefined rates count as zero. Long faults carry more weight than short ones.

## Reproduce the result

After [project setup](../README.md), run these commands from the project root in Terminal. The API and dashboard can stay closed.

```sh
cd apps/api
.venv/bin/python -m app.benchmark | .venv/bin/python -c '
import json, sys
report = json.load(sys.stdin)
for key in ("model", "rules"):
    print(key, report[key])
'
```

Run `.venv/bin/python -m app.benchmark` on its own for the full JSON. Each row of `points` includes the injected fault label, scenario name, rule decision and model output with timestamp, readings, score, severity and feature deviations. Compare `label` with `rule_alert` or with a `point.severity` of `warning` or `critical` to inspect individual mistakes.

The [replay](../apps/api/app/benchmark.py) runs entirely in memory with a fresh incident engine. It does not read your computer's metrics, use your customized rules, save incidents or send notifications. The reported run used Python 3.12 and the [pinned API dependencies](../apps/api/pyproject.toml).

## How the replay works

The generator uses NumPy seed 2027. It simulates cyclical traffic, correlated CPU, memory and response times, gradual disk use and cleanup, and a varying fraction of failed requests. Recurring high-CPU batch jobs and brief cache refreshes are healthy activities in both windows. All times are UTC on January 15, 2026.

- **Training** uses 720 healthy readings from 08:00:00 through 08:59:55. Only this hour determines the model and its cutoff. The same hour initializes rule history.
- **Testing** uses the next 240 readings from 09:00:00 through 09:19:55. Both detectors receive the same measurements in time order. The replay keeps labels separate and never refits the forest or adjusts thresholds during testing.

The simulator assigns a positive label whenever any scheduled fault is active, regardless of whether either detector sees it. Sample indices start at zero in the test window. The intervals below include both endpoints.

| Fault | Test indices | Change to the healthy workload |
| --- | --- | --- |
| CPU saturation | 30–38 | CPU reaches 94–99% and latency rises by 170 ms |
| Upstream errors | 73–82 | Each request has an 18% failure probability and latency rises by 550 ms |
| Memory pressure | 80–89 | Memory reaches 92–97% and CPU rises by 14 percentage points |
| Queue buildup | 132–147 | Added latency grows from 30 to 120 ms and CPU rises by four percentage points |
| Slow database | 190–197 | Latency rises by 640 ms |

The upstream and memory faults coincide on three readings. Counting each reading once yields 50 positives and 190 negatives.

The [forest](../apps/api/app/detector.py) uses CPU, memory, disk, latency and error rate, with random seed 42 and 2% contamination. It flags a reading when the anomaly score exceeds the 98th percentile of training scores, about 0.61334 in this run. A higher score means a more unusual reading. It does not estimate the probability of failure.

The [Phase 3 engine](../apps/api/app/incident_engine.py) opens an incident after two consecutive readings at or above a metric's threshold. Defaults are 90% for CPU, memory and disk, 500 ms for latency and 10% for errors. Each metric recovers on a reading below its threshold. A sample counts as flagged if any incident is active after that reading.

## Where the detectors disagree

- At **09:00:55**, a scheduled batch reached 92.72% CPU. The forest flagged this healthy reading with a score of 0.64042. The rules waited until 09:01:00 and then flagged three healthy readings during the batch.
- At **09:02:30**, the forest immediately flagged the first CPU saturation reading. The rules needed the next sample to confirm it.
- At **09:06:55**, memory was still at 93.67% after the upstream errors stopped. The memory rule stayed active while the model score fell to 0.52201. The forest missed the seven readings with memory pressure alone.
- Both methods missed **13 of 16** queue buildup readings. The first three coincided with a scheduled batch. Its CPU usage triggered the rules, so those true positives give no evidence that the rules recognized the queue itself.

This single synthetic workload has frequent faults, complete HTTP metrics and a clean training period. A quiet laptop may have missing HTTP metrics and very different usage patterns. This run cannot establish accuracy on a real host, identify root causes or determine whether software is safe. To compare future changes fairly, tune on separate data and reserve a fresh labeled window for the final evaluation.
