# Local monitoring

Run all commands from `monitoring/` with Docker Compose v2 or newer, Linux containers and Python 3.10+. Stop any local server already using port 8080. No cloud resources are created.

For the separate cloud VM, see [Cloud monitoring](cloud/README.md).

## Start

On the first run, copy `.env.example` to `.env` here and set a unique `GRAFANA_ADMIN_PASSWORD`. Keep the file private. The separate repository-root `.env` is for the native Flask workflow. Run Compose from this directory to avoid loading the wrong file.

For PowerShell, this creates a local password if the file is absent.

```powershell
if (!(Test-Path .env)) {
    (Get-Content .env.example) -replace '^GRAFANA_ADMIN_PASSWORD=$', ('GRAFANA_ADMIN_PASSWORD=' + [guid]::NewGuid().ToString('N')) | Set-Content .env -Encoding ascii
}
```

```sh
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 90
python check.py
```

The smoke test waits up to 90 seconds for samples. It checks the web page, Grafana storage, Mailpit HTTP and SMTP, all six Prometheus targets and application and system metrics. It sends no email.

Without YDB the web page loads, CRUD is unavailable and `/health` returns 503. The check prints a warning. For a healthy database probe, set the endpoint, database path and a temporary IAM access token for a test database in `monitoring/.env`. The application may initialize its tasks table. Recreate the app with `docker compose up -d --force-recreate app` and run `python check.py --require-ydb`.

## Inspect

| Service | Local URL | What to check |
| --- | --- | --- |
| Task manager | [Home](http://127.0.0.1:8080/) | Gunicorn with two workers |
| Grafana | [Explore](http://127.0.0.1:3000/explore) | Log in as `admin` with the local password. Select Prometheus and run `up`. |
| Prometheus | [Targets](http://127.0.0.1:9090/targets) | Check scrapes every 15 seconds |
| Blackbox Exporter | [Probes](http://127.0.0.1:9115/) | HTTP status of the web and database checks |
| Node Exporter | [Metrics](http://127.0.0.1:9100/metrics) | CPU, memory, load and time of the Linux environment |
| Mailpit | [Inbox](http://127.0.0.1:8025/) | Local test SMTP on port 1025 |

Published ports bind to 127.0.0.1. The app shares the Prometheus network namespace so Prometheus can scrape its loopback-only `/metrics`. A browser using the published Docker port may get 404 for that path. Use Prometheus to inspect the samples. The other services have their own network namespaces. Blackbox probes the web process from a separate container via the `task-app` alias. On Docker Desktop, Node Exporter observes the Linux VM, not the Windows host.

Useful queries in Grafana Explore or Prometheus:

- `up{job="task-manager"}` tracks whether the metrics endpoint can be scraped.
- `probe_success{job="http-probe"}` shows availability by check. A successful scrape can report a failed HTTP probe.
- `probe_http_status_code{check="database"}` shows the status of `/health`.
- `sum by (status) (rate(http_requests_total{route!~"/health|/live"}[5m]))` includes the periodic web probe. Use API route filters for user traffic.

To simulate downtime, run `docker compose stop app`. Prometheus stays up. After the next scrapes, both probes should read zero. Run `docker compose start app` and repeat the check.

## Dashboard and alerts

After pulling this change, run `docker compose up -d --force-recreate prometheus app grafana` to reload both configurations and the shared network namespace. Open [Cloud Task Manager](http://127.0.0.1:3000/d/task-manager/cloud-task-manager) and [Alert rules](http://127.0.0.1:3000/alerting/list). Allow two minutes for the first evaluations. Run `python check_alerts.py` and enter the local Grafana admin password when prompted. It checks the dashboard queries, data source, alert evaluations and email routing without sending a message. The provisioning files own the dashboard, rules, email contact point and default notification policy. Use a dedicated Grafana instance because applying the policy replaces its routing tree.

Run `python check_replicas.py` with promtool on PATH (or specify the binary as the first argument) to exercise synthetic failures, CPU and traffic split without sending email.

The top row shows web availability, readiness of at least one backend, scrape status, API requests per second, 5xx percentage and p95 latency. Compare ready and configured backend counts, API request rates and traffic share by replica. A traffic share of zero is normal with no traffic. The remaining charts cover per-host Linux resources, probes, API status codes, latency, database operations and task changes. API panels use matched `/api/` routes only. With no API traffic the rate is zero and latency may have no samples. Open [the task list API](http://127.0.0.1:8080/api/tasks) several times across at least two scrape intervals to generate traffic.

| Rule | Condition | Pending time |
| --- | --- | --- |
| ApplicationUnavailable | Home page fails the HTTP probe | 1 minute |
| DatabaseUnavailable | A backend /health returns HTTP 503 | 1 minute |
| MetricsUnavailable | Any required scrape target (five locally, nine in the cloud) fails or disappears, or the query fails | 2 minutes |
| PublicApiUnavailable | Cloud GET /api/tasks probe fails through ALB | 1 minute |
| BackendDegraded | A backend fails readiness while another passes | 1 minute |
| NoBackendReady | All readiness probes fail, including a shared YDB outage | 1 minute |
| HighServerErrorRate | More than 5% of matched API responses are 5xx over the last five minutes | None |
| HighLatency | API p95 over the last five minutes exceeds 1 second | 5 minutes |
| HighCPUUsage | CPU exceeds 85% | 5 minutes |
| HighMemoryUsage | Memory exceeds 90% | 5 minutes |

Grafana evaluates rules every 30 seconds. Notifications are grouped by rule, with a 10-second initial delay and reminders every four hours. A resolved message means that the condition cleared. Check both probes before concluding the database recovered. If Grafana itself stops, this stack cannot send notifications.

### Local demonstration

Use the default Compose file. All messages stay in [Mailpit](http://127.0.0.1:8025/). Without YDB, expect a DatabaseUnavailable email. To demonstrate an independent web outage:

1. Run `docker compose stop app`. Leave Prometheus, Grafana and the exporters running.
2. Wait for a new `[FIRING] Cloud Task Manager - ApplicationUnavailable` message, usually within two minutes.
3. Run `docker compose start app` even if the notification failed. Check for a new `[RESOLVED]` email for the same rule.
4. Run `python check.py` and inspect the availability chart. A separate database warning is expected without YDB.

### Optional Gmail delivery

This option sends real email, including pending alerts. Use only a recipient you control or have permission to notify. Do not enable it for the local demonstration.

1. Use a sender account eligible for a [Google app password](https://support.google.com/accounts/answer/185833). Enable two-step verification. Never use the account password.
2. Set `GMAIL_ADDRESS`, `ALERT_EMAIL` and `GRAFANA_ROOT_URL` in `monitoring/.env`. Use the Grafana base URL reachable by the recipient, including the trailing slash.
3. Store the app password alone without spaces in `monitoring/secrets/gmail_app_password`. Limit file access to the deploying user and Docker. The directory is ignored by Git. The override mounts the secret into Grafana and requires STARTTLS on port 587.
4. Validate with `docker compose -f docker-compose.yml -f compose.gmail.yml config --quiet`. When ready, use the same two files with `up -d --no-deps --force-recreate grafana` instead of `config --quiet`.
5. To switch back to Mailpit, run `docker compose -f docker-compose.yml up -d --no-deps --force-recreate grafana`. Revoke the app password when it is no longer needed.

## Stop and troubleshoot

```sh
docker compose ps
docker compose logs --tail 50 app prometheus grafana
docker compose down
```

Prometheus keeps samples for up to seven days with a 1 GiB retention target. Its data and Grafana settings use named volumes that survive `down`. The Grafana admin password initializes only an empty volume. Mailpit messages are temporary. Grafana SMTP points to Mailpit. Use the Gmail override only when you intend to send real messages.
