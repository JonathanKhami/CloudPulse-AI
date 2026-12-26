# Incident email previews

CloudPulse creates a plain-text email when a local or sandbox incident opens and again when it resolves. Acknowledging an incident does not create another message. Each email includes the source, service, severity, incident ID, transition time in UTC and the condition that triggered detection. A resolution message describes the original trigger.

By default, CloudPulse saves email previews locally. The sender is `cloudpulse@example.test` and the recipient is `oncall@example.test`. These are reserved test addresses. No mail account or API key is needed.

## Try a controlled incident

1. Start the application using the [project instructions](../README.md).
2. Run a CPU spike in Failure Simulator using the default sandbox CPU rule. Wait for an incident to open.
3. Allow the run to expire or stop it. Inspect the [sandbox previews](http://127.0.0.1:8100/api/v1/notifications/sandbox). The newest message should report resolution. The opening message for the same incident should follow it.
4. To download a message, append a slash and the message's `id` to the preview URL. Open the resulting `.eml` in a mail reader. The [local host archive](http://127.0.0.1:8100/api/v1/notifications/local) lists only actual monitoring alerts.

| Endpoint | Response |
| --- | --- |
| `GET /api/v1/notifications/{source}` | Up to 30 messages, newest first. Choose `local` or `sandbox`. Each entry includes `id`, `incident_id`, `subject`, `body`, `time` and `recipient`. |
| `GET /api/v1/notifications/{source}/{id}` | An RFC 5322 email attachment. Unknown IDs or a source mismatch return HTTP 404. |

## Optional local SMTP test

If you already run an SMTP capture tool on this computer, use a loopback listener with forwarding disabled. Set the port in Terminal for the launch. For a listener on port 1025, run the following from the project root after setup.

```sh
CLOUDPULSE_SMTP_PORT=1025 python3 scripts/dev.py
```

The API copies new messages to `127.0.0.1` on that port. The host and recipient are fixed. Port numbers must be between 1024 and 65535. Start the app normally to disable SMTP. Configure this only with a trusted local test inbox. The connection uses plain SMTP with a two-second socket timeout.

To check delivery without installing any mail server, run the notification tests. The suite starts a temporary loopback receiver, captures a synthetic email and compares the received bytes with the saved preview.

```sh
cd apps/api
.venv/bin/python -m pytest tests/test_notifications.py
```

## Storage and limits

The private archive lives under `apps/api/.data/outbox` and is excluded from Git. It keeps the latest 30 messages for each source, independent of the seven-day metric window. Both database choices share the same archive in a given installation. Messages may include measured values. Keep the files private when sharing a project.

Email generation happens after the incident is stored. Delivery is best effort. Replaying an event already in the archive skips duplicate delivery. An SMTP failure leaves the preview accessible. Errors produce a warning in the API log and there is no automatic mail retry. A preview confirms the app created a message. Check the capture tool itself to confirm SMTP receipt.
