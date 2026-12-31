# Private dashboard access

## Choose the boundary

Use the default launcher on a trusted computer. It binds to loopback, requires a local Host and checks browser origins. It grants administrator access to local clients, including other programs on the computer. Keep both development ports private.

For a shared installation use the [private deployment](aws.md). Its image requires authentication, serves the production web bundle and API together, and expects HTTP over an encrypted tunnel with a loopback endpoint. Do not publish the API, the development server or the Prometheus endpoint to the internet. In required mode the server accepts non-loopback peers behind Docker's port mapping. The Host and Origin checks alone cannot authenticate a client.

| Credential | Capabilities |
| --- | --- |
| Viewer | Read performance, process names, devices, incidents, email previews and release history. Request assistant and cost reports. |
| Admin | Viewer access plus rule changes, incident acknowledgement, simulations, manual samples, device management, release records, traces and Prometheus counters. |
| Device | Append only its own CPU, memory and disk measurements. It cannot use a dashboard session or read any history. |

Grant viewer access only to someone authorized to see all monitored systems. The UI hides restricted actions and FastAPI enforces the roles independently. A device token grants no additional dashboard access. Even in local mode, a device reading needs its own token.

## Try both dashboard roles locally

Complete setup once. Stop the launcher, then run the following from the project directory in a private Terminal window on your Mac. It generates two throwaway keys in a subshell. The admin key is copied to the clipboard. Keep your clipboard private and avoid shared clipboard managers.

```sh
(
  export CLOUDPULSE_AUTH=required
  export CLOUDPULSE_ADMIN_TOKEN="$(openssl rand -hex 32)"
  export CLOUDPULSE_VIEWER_TOKEN="$(openssl rand -hex 32)"
  printf '%s' "$CLOUDPULSE_ADMIN_TOKEN" | pbcopy
  python3 scripts/dev.py --port 3005 --api-port 8105 --observe --open-devices
)
```

Paste into **Access token**, then click **Sign in**. Look for **Add device**. Open the user menu and choose **Sign out**. Press **Ctrl+C** in Terminal. Repeat the block with `"$CLOUDPULSE_VIEWER_TOKEN"` on the `pbcopy` line. The new keys replace the old ones on restart. A viewer can inspect readings but cannot add devices. Clear the clipboard with `pbcopy < /dev/null` after pasting. For normal local use restart the launcher outside the subshell.

## Session and key handling

- Required mode reads two distinct random 32-byte values encoded as 64 lowercase hexadecimal characters. Supply `CLOUDPULSE_ADMIN_TOKEN` and `CLOUDPULSE_VIEWER_TOKEN` through the process environment, or mount read-only ASCII files at `/run/secrets/cloudpulse_admin` and `/run/secrets/cloudpulse_viewer`. The environment takes precedence. Missing, invalid or identical keys stop startup. Keep real keys out of source, Vite configuration, URLs and shell arguments.
- The browser exchanges a key for an opaque HttpOnly, SameSite=Strict session cookie scoped to `/api/v1`. It keeps no key in local storage. Sessions expire after eight hours, logout or a worker restart. Only 128 sessions are retained. The dashboard checks the session on focus and every 30 seconds. WebSocket authorization is rechecked before each sample.
- HTTP loopback cookies are shared across ports on the same host. Use a dedicated browser profile on a trusted computer, avoid other loopback sites while signed in, and sign out before closing a tunnel. The cookie carries the Secure flag on HTTPS. The private HTTP endpoint relies on the tunnel.
- These are two shared roles on one worker. There is no individual identity, per-device viewer policy or personal audit trail. Rotate a shared key and restart the server if access changes. Revoke individual agent tokens under **Devices**.
- API clients can use an Authorization header with the Bearer scheme. The Prometheus path is outside the session cookie path and needs the admin bearer key in required mode. See [tracing and scraping](observability.md).

## Check the packaged server without AWS

With Docker running, start in the project root. The image uses the compiled assets from the first command. The smoke test launches one disposable container on a randomly assigned loopback port, checks authentication and release history, and removes it on exit. Its keys and database are temporary.

```sh
(cd apps/web && npm ci && npm run build)
docker build -t cloudpulse:local .
python3 scripts/check_image.py cloudpulse:local
```
