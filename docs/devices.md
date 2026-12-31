# Connect a computer

**Devices** shows computers you register, including your own Mac if you choose to add it. The agent sends three numbers every ten seconds — CPU usage, memory usage and root disk usage. The server timestamps each reading. The agent never sends process names, file names, or file contents. The status tells you whether readings are arriving. It cannot tell you whether a computer is safe.

## Try it on your Mac

1. In the project folder, start the dashboard. Keep this Terminal tab open. If CloudPulse is already running, open **Devices** from its sidebar instead.

   ```sh
   python3 scripts/dev.py --setup --port 3005 --api-port 8105 --open-devices
   ```

2. In [Devices](http://127.0.0.1:3005/#devices), select **Add device**, enter a unique name such as `Office Mac`, then select **Create token**. Only administrators can register computers or revoke access. Local development gives you administrator access by default.

3. Save the token in a password manager before closing the dialog. Open a **second Terminal tab** in the project folder and run the command in the dialog. On port 3005 it looks like this.

   ```sh
   apps/api/.venv/bin/python scripts/device.py --url http://127.0.0.1:3005
   ```

4. At the hidden prompt, paste the token and press Return. No characters will appear. Wait for `Device reading accepted.` and click **Done**. Use **Refresh devices** to update immediately or wait ten seconds. Choose the computer and a time range to see its chart.

Press **Control+C** in the agent tab to stop reporting. To resume, run the same command and paste the saved token again. For a single reading, append `--once` to the command. Allow at least five seconds between submissions.

## Add another computer privately

The address `127.0.0.1` always points to the computer running the command. Use a private connection to reach the dashboard on another computer. Keep the dashboard and API bound to loopback. For a shared deployment, enable required authentication with separate administrator and viewer credentials before forwarding any port. A tunnel to a default development dashboard gives its users full administrator access.

On the reporting computer, use a trusted copy of this project and Python 3.12 or newer. If you only need the agent, install its dependency in an isolated environment from the project folder.

```sh
python3 -m venv apps/api/.venv
apps/api/.venv/bin/python -m pip install psutil==7.2.2
```

If you already have authorized SSH access to the dashboard host, you can forward its private port. Replace `user@dashboard-host` with your SSH destination. Here the dashboard listens on port 3005 and the reporting computer uses the same local port.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:3005:127.0.0.1:3005 user@dashboard-host
```

Keep the tunnel open and confirm the destination before entering a token. Create a **new registration** for this computer. Follow steps 3 and 4 on the reporting computer, using the local forwarded port. The agent only accepts HTTPS or loopback HTTP. Never put a token in a command, a URL, a screenshot, or a Git commit. For unattended use, the agent can also read `CLOUDPULSE_DEVICE_TOKEN` injected by a secret manager.

## Read the dashboard

| Status | Meaning | What to do |
| --- | --- | --- |
| Pending | No reading has arrived yet. | Start the agent and verify the dashboard port and tunnel. |
| Online | A reading arrived within the last 30 seconds. | Select the computer to see its last reported values. |
| Offline | The last reading is over 30 seconds old. | Check whether the computer is asleep, the connection dropped, or the agent stopped. |
| Revoked | The token has been permanently disabled. | Create a new registration if you need to reconnect. |

The chart displays up to 360 observed readings from the last 15 minutes, one hour, 24 hours or seven days. It shows local time. The three percentages above the chart are the latest retained values, even if they fall outside your selected range. A dash means no reading is available. Old readings leave the seven-day history even if the device remains registered.

**Lost or exposed a token?** Select the computer, choose **Revoke access**, then confirm. The server keeps only a token digest and cannot recover the original. Revocation blocks future submissions while keeping existing history for its normal retention period. Use a different name for the replacement registration. Names stay reserved, including variants that differ only in capitalization.
