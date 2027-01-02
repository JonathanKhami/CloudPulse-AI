# CloudPulse security review

Use the [isolated demo](demo.md) when sharing your screen. Start the regular app only on a trusted computer. For a shared deployment, use the [required access mode](access.md) and a private tunnel. No mode needs a publicly accessible endpoint.

## What each mode can reach

| Mode | Exposure and storage |
| --- | --- |
| Local demo | The API omits host sampling, the process list, the live stream and device routes. SQLite and email previews live in a temporary directory. SMTP is disabled. Use sample bills and example questions during a presentation. |
| Normal local launch | Loopback clients have administrator access by default. Other programs on the machine can read process names and change rules. Switching the browser to simulated data leaves local collection running. |
| Private server | The image requires separate admin and viewer keys. Health and the compiled sign-in interface are visible within the tunnel. FastAPI checks protected routes independently of the UI. A viewer can see sensitive information across all monitored systems, including process names, alerts and email previews. |

The private server accepts Docker peers. Restrict the published port to loopback on the host. Keep proxy header trust disabled. A Host check limits browser access but cannot authenticate a command-line client. A tunnel to a default development server would give its users administrator access.

## Controls and regression checks

| Boundary | Enforced behavior | Evidence |
| --- | --- | --- |
| Dashboard credentials | The API validates a single bearer header when supplied. An invalid header cannot fall back to a cookie. Server-side sessions expire after eight hours or logout. At most 128 are retained. A live connection rechecks access before each sample. | [Access tests](../apps/api/tests/test_access.py) |
| Viewer actions | Viewers can read incidents, compute reports and download cost exports. Only administrators can control simulations, acknowledge incidents, edit rules, enroll devices or record a release. In required mode, Prometheus scrapes need the admin bearer key. Browser session cookies alone cannot authorize a scrape. | [Role checks](../apps/api/app/access.py) and [reader tests](../apps/api/tests/test_observability.py) |
| Inputs | Rule updates, scenario starts, device requests with JSON and release records accept at most 1 KiB. Assistant requests allow 2 KiB. Cost reports allow 3 MiB of JSON with a 1 MiB CSV limit. The framework counts streamed bytes. Validation errors omit submitted values and arbitrary field names. | [Input tests](../apps/api/tests/test_api.py) and [cost tests](../apps/api/tests/test_costs.py) |
| Devices | The API stores a digest of each random device credential. The server chooses the identity and timestamp for each reading. Revocation prevents further submissions and preserves previous history. Each device can still misreport its own usage. | [Device tests](../apps/api/tests/test_devices.py) |
| Simulation | The engine calculates synthetic readings for three predefined services. It accepts fixed durations and cannot invoke a host command or select an external target. The sandbox keeps separate rules and incident history. | [Simulator tests](../apps/api/tests/test_incident_api.py) |
| Assistant | Questions map to supported topics. The optional local writer receives approved passages and sentence choices. The API validates the selected sentences and supplies their citations. The writer has no tools. An unsupported selection falls back to evidence. | [Assistant tests](../apps/api/tests/test_assistant_api.py) and [writer checks](../apps/api/tests/test_local_draft.py) |
| Release evidence | Admins can record only the configured running revision. The endpoint stores an event without executing a deployment. Storage failures return a generic 503. An administrator can still submit an inaccurate action for the running revision. | [Release tests](../apps/api/tests/test_access.py) and [release procedure](aws.md) |

## Reproduce the checks

From the repository root after [local setup](../README.md#run-it-on-your-mac), run the focused checks. They use temporary databases and local test fixtures.

```sh
(
  cd apps/api &&
  .venv/bin/python -m pip check &&
  .venv/bin/python -m pytest -q tests/test_access.py tests/test_api.py \
    tests/test_assistant_api.py tests/test_local_draft.py tests/test_incident_api.py \
    tests/test_devices.py tests/test_costs.py tests/test_observability.py
)
bash infra/test-release.sh
```

## Dependency review

The API pins runtime and test dependencies separately. The web build uses `npm ci` with the committed lockfile. The Phase 8 review found two moderate advisories affecting transitive web development dependencies. The lockfile now selects `minimatch` 11.0.33 and `@isaacs/nonrecursive-glob-match` 1.1.15. A repeat `npm audit` reported zero known vulnerabilities. The Python advisory check on Linux with Python 3.12 also reported no known vulnerabilities for the applicable pinned packages. `pip check` found no installation conflicts.

To repeat the advisory checks, use an environment with `pip-audit` installed and access to the package registries. Start in the repository root.

```sh
(cd apps/web && npm audit)
pip-audit --no-deps --disable-pip -r apps/api/requirements-dev.txt
```

These findings are a snapshot of published advisories and the versions selected on the review platform. Future advisories, other operating systems and unreported issues can change the assessment. Repeat the checks before deployment and after updating dependencies.

## Remaining risks

- Shared keys cannot identify an individual. Rotate them and restart the single worker when access changes. Use a dedicated browser profile because loopback cookies can cross ports. Only trusted services should hold the Prometheus key, which grants administrator access.
- Protect local files and backups with OS permissions and disk encryption. The application does not encrypt SQLite or the email archive itself. Crash recovery may leave temporary files. Exported reports, terminal transcripts and browser downloads can outlive a session.
- The dashboard reports resource use. A process name or an anomaly score cannot establish whether software is malicious. Keep real names, logs, credentials and billing exports out of screenshots and commits.
- This review covers the repository and local regression tests. Live AWS permissions, account-level controls and recovery on a provisioned host still require an approved exercise. See the [AWS runbook](aws.md) before provisioning.
