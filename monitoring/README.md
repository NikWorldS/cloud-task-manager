# Local monitoring

Run all commands from `monitoring/` with Docker Compose v2 or newer, Linux containers and Python 3.10+. Stop any local server already using port 8080. No cloud resources are created.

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
- `sum by (status) (rate(http_requests_total{route!="/health"}[5m]))` includes the periodic web probe. Use API route filters for user traffic.

To simulate downtime, run `docker compose stop app`. Prometheus stays up. After the next scrapes, both probes should read zero. Run `docker compose start app` and repeat the check.

## Stop and troubleshoot

```sh
docker compose ps
docker compose logs --tail 50 app prometheus grafana
docker compose down
```

Prometheus keeps samples for up to seven days with a 1 GiB retention target. Its data and Grafana settings use named volumes that survive `down`. The Grafana admin password initializes only an empty volume. Mailpit messages are temporary. Grafana SMTP points to Mailpit. Alert rules, dashboards and Gmail delivery are separate steps.
