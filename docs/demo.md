# CloudPulse AI interview demo

In this walkthrough, a fictional worker goes offline for 15 seconds. Follow one incident from its first failed check to a cited report.

> “I’ll show you how CloudPulse decides when to alert, then check the assistant’s explanation against the same records the monitor used.”

## Start the free demo

After checking the [Node.js and Python requirements](../README.md#run-it-on-your-mac), run this command from the project folder in Terminal.

```sh
python3 scripts/dev.py --setup --demo
```

If you already cloned the project to `~/Downloads/CloudPulse-Assistant` on your Mac, stop the previous launcher with **Control+C** and use this block instead.

```sh
cd ~/Downloads/CloudPulse-Assistant &&
git pull --ff-only &&
python3 scripts/dev.py --setup --demo --port 3005 --api-port 8105
```

Keep Terminal open. **Failure Simulator** opens automatically. If no tab appears, use the dashboard URL printed in Terminal. The default ports are 3000 for the dashboard and 8100 for FastAPI. The demo can choose another free port if one is busy. For a shorter launch, use `python3 scripts/dev.py --demo`. Demo mode installs missing dependencies on first use. Add `--setup` to reinstall them after an update.

The demo uses a temporary SQLite database and email inbox. It skips host sampling, real devices and SMTP delivery. You need no AWS account, Docker installation or paid model key. Share the browser tab alone to keep your Terminal and personal files private.

## 1. Show what the monitor observes

Confirm **Service outage**, **worker-sandbox** and **15 seconds**, then select **Start simulation**. The simulator calculates availability values for a fictional worker. No process stops on your computer.

| Scenario time | What happens | What to show |
| --- | --- | --- |
| 0 seconds | The first reading is 0% available. | The default rule waits for two consecutive failed readings. |
| 2 seconds | A second failure opens one critical incident. | Open the new `SIM-` entry in **History**. If there is time, select **Acknowledge** and open **Related logs**. |
| 15 seconds | The scenario expires and availability returns to 100%. | Return to **History** and open the resolved incident. Check the timestamps and the reason it closed. |

**Detection took 2 seconds. Resolution took 13 seconds from detection.** Acknowledgment records when someone clicked the button. Recovery closes the alert. These timings come from the simulator clock and default rules. The summary cards average all retained incidents, so use the individual record for this example.

## 2. Check the assistant’s evidence

Inside the resolved incident, click **Ask assistant**. Confirm **Sandbox**, the same incident ID and `worker-sandbox`. The **Example** source can reuse an ID on a different timeline.

- Choose **How long did it last?** Open the numbered citations and compare the incident timestamps with the opening log.
- Choose **What could cause this?** A stalled worker is one hypothesis from a reviewed runbook. The simulation caused this outage. The records give no count of affected users.
- Choose **Download report** to keep a Markdown copy with citations. The default report uses retrieval and validated facts. Optional [local AI drafting](assistant.md) selects approved sentences and has no tools to change infrastructure.

## 3. Explain one engineering decision

Open **Anomaly Detection**. The demo shows the evaluation automatically. It uses a separate, fixed synthetic workload. Both detectors saw 720 healthy training readings followed by 240 test readings, 50 of which contained a fault.

| Detector | Faulty readings detected | Healthy readings flagged | F1 |
| --- | ---: | ---: | ---: |
| Default rules | 34 of 50 | 3 | 78.16% |
| Isolation Forest | 27 of 50 | 8 | 63.53% |

The forest spotted CPU saturation one reading earlier at 09:02:30 UTC, but the rules caught more faults overall and raised fewer false alarms. CloudPulse uses rules to open incidents and shows anomaly scores as additional evidence. These scores apply to this replay. A real service needs evaluation on its own labeled history.

To reproduce the comparison, open another Terminal in the project folder after setup. [Evaluation notes](evaluation.md) explain the labels, mistakes and how F1 balances precision and recall.

```sh
(
  cd apps/api &&
  .venv/bin/python - <<'PY'
from app.benchmark import evaluate
replay = evaluate()
for name, result in (("Default rules", replay.rules), ("Isolation Forest", replay.model)):
    print(f"{name} · {result.tp} detected · {result.fp} false alarms · {result.f1:.2%} F1")
PY
)
```

## 4. Rehearse a rollback and trace a request

Open **Deployments** and show two ways to investigate a failure.

1. **Fictional release.** Click **Simulate failed release**, inspect the timeline, then choose **Roll back to v1**. Point out the restored revision. **Reset rehearsal** returns the example to its starting state. These controls never deploy code or contact AWS.
2. **Real local request.** Click **Run trace check**. FastAPI rejects an invalid analytics filter with HTTP 422. Open the row and match the trace ID to the JSON entry in Terminal. [Prometheus verification](observability.md) shows how to count many such responses.

![Release rehearsal after v2 fails a health check and v1 is restored](rehearsal.png)

Stop both servers with **Control+C**. The demo discards its temporary history on normal shutdown. Files you downloaded remain on your computer.

For follow-up questions, see the [architecture and trade-offs](architecture.md#interview-walkthrough), [forecast checks](analytics.md) and [optional AWS runbook](aws.md). The live AWS deployment and rollback still require an approved rehearsal.
