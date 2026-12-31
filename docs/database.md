# Local metrics, incident storage and assistant retrieval

FastAPI stores local measurements in one table and incident state in another. The incident snapshot separates real host events from synthetic sandbox events. The [assistant](assistant.md) builds a separate search index from approved evidence. The browser-only fleet of 24 example servers stays outside the database. Switching between SQLite and PostgreSQL selects a different history. The launcher leaves the other database intact.

## Choose a database

Run one of these options from the repository root. Use Python 3.12 or newer and Node.js 24. On Windows, replace `python3` with `py -3.12`.

| Option | First run | Subsequent runs | Where data lives |
| --- | --- | --- | --- |
| SQLite | `python3 scripts/dev.py --setup` | `python3 scripts/dev.py` | `apps/api/.data/metrics.sqlite3` |
| PostgreSQL 17 | `python3 scripts/dev.py --setup --postgres` | `python3 scripts/dev.py --postgres` | Compose volume `postgres_data` |

SQLite needs no Docker installation. PostgreSQL requires Docker with the Compose v2 plugin. Both paths apply Alembic migrations before starting the API. Keep the database file, Docker volume and credentials private.

For PostgreSQL, the launcher generates a random password in a new root `.env` when no password or file exists. If you copied `.env.example`, supply a random `POSTGRES_PASSWORD` yourself. The default database is `cloudpulse`, the local development owner is `cloudpulse_owner` and the published port is `127.0.0.1:5432`. To resolve a port conflict, add `POSTGRES_PORT=5433` to `.env` and start again. The application and Compose both use this setting.

The `--postgres` flag starts the database and sets `CLOUDPULSE_DB=postgres` for that launch. For commands outside the launcher, set the same variable in your shell or root `.env`. Shell values take precedence. The default is `sqlite`. An unavailable PostgreSQL service produces an error so that an unexpected empty history cannot mask a connection problem.

## Verify the setup

Open [the history endpoint](http://127.0.0.1:8100/api/v1/metrics) on the API machine. Check the `backend` field and note the first `time` under `samples`. Stop the launcher with Ctrl+C, start it again with the same database and reload. The original timestamp should still appear alongside newer observations within the selected window.

For PostgreSQL, use these commands from the root to check the configuration and service.

```sh
docker compose config -q
docker compose ps
```

The `db` container should show `healthy`. Its health check authenticates over TCP and runs `SELECT 1`. To inspect the latest stored timestamps using the container's bundled client, run the following command in a POSIX shell.

```sh
docker compose exec -T db sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT host, source, time FROM metric_samples ORDER BY time DESC LIMIT 5;"'
```

## Host measurement history

- One row in `metric_samples` represents an observation. The primary key combines host and time. A second index on time supports cleanup across hosts.
- The API stores timestamps in UTC. The table names each unit in its column, including percentages, bytes, seconds, milliseconds and megabits per second. A missing reading stays SQL `NULL`. Process names, PIDs and command lines never enter this table.
- The database rejects duplicate timestamps for a host, simulated sources and invalid values such as CPU utilization over 100%. Each write and its cleanup run in one transaction. The oldest retained timestamp is seven days before the newest observation, inclusive. Cleanup runs on writes, so data can remain on disk longer while the API is stopped.
- The history endpoint filters by host and inclusive time bounds. When a range contains more than 360 observations, SQL `ntile` divides the time-ordered rows into 360 groups of similar size. The query keeps the first observation of the first group and the last of each remaining group. Every returned point is a recorded sample. A short spike can fall between selected points. Zoom in to inspect smaller intervals.

## Incident state and retention

[Migration 0002](../apps/api/migrations/versions/0002_incident_state.py) adds `incident_state` alongside the original `metric_samples` table. It creates a single row with `id = 1`. On first use, the service initializes the empty snapshot with default rules. The [storage layer](../apps/api/app/storage.py) stores a bounded JSON document in the `snapshot` text column. Pydantic validates it when loading the state.

The document has separate `local` and `sandbox` sections. Each holds rules, pending counts, incident IDs, timestamps and event history. The sandbox also stores its scenario, deadline and trace. Starting another run replaces the trace and preserves the incident history within the limits below.

| Data | Storage and retention |
| --- | --- |
| Host and API measurements | Seven days relative to the latest written observation, cleaned up on writes |
| Incidents | Up to 100 per source. The oldest resolved record is removed first so active incidents survive. |
| CloudPulse event logs | The latest 500 entries per source, independent of the incident limit |
| Sandbox trace | Current or most recent run, up to 60 fault readings and one recovery reading |
| Process names, IDs and process usage | Current snapshot in memory. The process endpoint rejects stale snapshots after 15 seconds. |
| Email previews | Up to 30 `.eml` files per source in `apps/api/.data/outbox`, outside the database |

The seven-day cleanup applies only to host measurements. An incident can outlive its original measurement. The timing averages use the incident timestamps retained for each source. Switching databases changes those records. Email previews share the same project outbox across both database choices.

## Assistant search index

[Migration 0003](../apps/api/migrations/versions/0003_assistant_vectors.py) advances the Alembic revision on both engines. SQLite keeps its existing tables and builds vectors in API process memory on demand. Restarting clears that cache. PostgreSQL uses the `vector` extension in the `public` schema and a separate `assistant_vectors` table. The supplied Compose image includes the extension files. The migration role needs permission to install the extension if it is missing. Downgrading to 0002 drops only the vector table and leaves the shared extension installed.

Each PostgreSQL row contains a source (`local`, `sandbox` or `example`), a passage ID, a content fingerprint and a 1,024-dimensional vector. The source and passage ID form the primary key. The [index](../apps/api/app/vector_index.py) represents words and adjacent word pairs as normalized counts. It ranks eligible passages by cosine distance with pgvector's `<=>` operator. An exact scan is practical for this bounded history.

When a report needs retrieval, CloudPulse builds approved passages from the selected source's incident records, verified event logs and reviewed runbooks. A PostgreSQL transaction serializes refresh and search within that source. It updates changed vectors and removes obsolete ones. Derived rows can remain on disk until the next search in that source. CloudPulse ranks only IDs in the current approved snapshot. It keeps questions, generated reports and duplicate passage text out of the vector table. Protect this table like the rest of your database because the vectors still reflect local activity.

To verify retrieval, start CloudPulse with `--postgres` and request the [example report](../apps/api/README.md#troubleshooting-assistant). The incident list should show `"index": "pgvector"`. Run the following from the project root to confirm the example has indexed passages with 1,024 dimensions.

```sh
docker compose exec -T db sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT scope, count(*), min(public.vector_dims(embedding)) AS dimensions FROM assistant_vectors GROUP BY scope;"'
```

## Device and release history

[Migration 0004](../apps/api/migrations/versions/0004_fleet_releases.py) creates `devices`, `device_readings` and `releases` on both engines. Each device has its own identifier and a digest of its random token. The ingest transaction verifies the active token, enforces the minimum interval, inserts a server-timestamped reading and removes expired samples. The API returns at most 360 readings per chart. Revocation removes the digest. The device name and registration remain for the history view.

A release event records the running service, action, Git revision and UTC time. The newest 100 events persist across restarts. Authentication sessions and request traces are memory-only. Back up the database before a rollout. Switching the container image leaves the migrated schema in place.

## What a transaction protects

The [incident service](../apps/api/app/incident_service.py) takes a lock, reads the snapshot, applies a change and commits the updated state as one transaction. PostgreSQL additionally locks the row with `SELECT FOR UPDATE`. SQLite relies on the service lock in the one API worker. This design keeps restarts simple for a single host. A larger deployment would benefit from separate indexed tables for incidents and log events so a status change would not require rewriting a whole snapshot.

The host measurement commits first. A failure during alert evaluation leaves that measurement in history and can cause a missed alert. After the incident transaction commits, the API attempts to save an email preview for each opening and resolution. The default is local files only. Set the process environment variable `CLOUDPULSE_SMTP_PORT` to the port of a test inbox on `127.0.0.1` to receive a copy there. Email delivery is best effort. Keep the database, previews and downloaded copies private.

To check persistence, start a short scenario in **Failure Simulator** and note the `SIM-` incident ID after detection. Restart the API using the same database, then inspect [the sandbox report](http://127.0.0.1:8100/api/v1/incidents/sandbox) and [the local report](http://127.0.0.1:8100/api/v1/incidents/local). The synthetic incident belongs only to the sandbox. Its original expiry still applies even if the browser was closed or the API was stopped at the deadline.

## Migrations and automated checks

After setup, run these commands from `apps/api`. On Windows, replace `.venv/bin/python` with `.venv\Scripts\python.exe`. Set `CLOUDPULSE_DB=postgres` first if you want to inspect PostgreSQL instead of the default SQLite file.

```sh
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
.venv/bin/python -m alembic check
.venv/bin/python -m pytest tests/test_storage.py tests/test_vector_index.py tests/test_assistant_api.py tests/test_incident_engine.py tests/test_incident_api.py tests/test_notifications.py
```

The `alembic check` command compares the tables declared in SQLAlchemy metadata. The PostgreSQL vector table uses explicit SQL migrations and is covered by `test_vector_index.py`.

The storage tests use temporary SQLite files. To run them against both engines, start the local Compose database and run the following command from `apps/api`.

```sh
CLOUDPULSE_TEST_POSTGRES=1 .venv/bin/python -m pytest tests/test_storage.py tests/test_vector_index.py tests/test_assistant_api.py
```

The PostgreSQL tests create and clean up isolated schemas, each with its own migration history. They require schema creation permission and can install the shared `vector` extension if absent. These tests check persistence, retention, downsampling, transaction rollback, source isolation and retrieval of a known incident with its supporting logs and runbook.

## Operations and limitations

- The default local API grants administrator privileges to loopback clients. See [access controls](access.md) for required mode. Other programs on this computer can access incident history, previews and rule controls. Use a trusted computer.
- Stop the launcher first. Then `docker compose down` from the project root removes the container and retains the data volume.
- A password in `.env` initializes an empty PostgreSQL volume. Editing that file alone cannot change the password in an existing volume. Keep your original file or deliberately rotate the database password before changing it.
- If startup fails, check `docker compose logs --tail 50 db`. Use `docker compose config -q` for validation because the full configuration can print secrets.
- Compose uses the database owner for this local development setup. A production deployment should separate migration credentials from the application's limited runtime role. The runtime role needs read and write access to the derived index, while extension installation belongs to migration setup.

## Transfer an earlier SQLite database

After cloning the repository on a Mac, you can copy the previous SQLite database into the fresh project. Stop both launchers first. Run this once before starting the new copy. Adjust the old directory name if necessary. The command leaves the old database in place and skips the copy if a destination already exists.

```sh
cd ~/Downloads/CloudPulse-AI
old="../CloudPulse-Assistant/apps/api/.data/metrics.sqlite3"
new="apps/api/.data/metrics.sqlite3"
if [ -f "$old" ] && [ ! -e "$new" ]; then
  mkdir -p -m 700 apps/api/.data && sqlite3 -readonly "$old" ".backup '$new'"
fi
```

Start with `python3 scripts/dev.py --setup` as usual. The launcher applies any outstanding migrations. The local email archive stays in the earlier directory. Normal seven-day sample retention still applies. The SQLite command does not transfer PostgreSQL history, process snapshots or credentials. A PostgreSQL user upgrading in the same project directory can keep the existing password and Compose volume and apply the migrations with `python3 scripts/dev.py --setup --postgres`. Back up important data before upgrading.
