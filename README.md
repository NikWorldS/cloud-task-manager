# Yandex Cloud Task Manager

A small persistent task manager for a Yandex Cloud course. The Flask application uses YDB Serverless for CRUD storage, Yandex Object Storage serves only the public CSS, JavaScript, and SVG assets, and an Application Load Balancer routes HTTP traffic to two Flask replicas in a fixed-size Instance Group.

## Stack

- Python 3.10+ and Flask 3.1.2
- Gunicorn
- Yandex Managed Database for YDB Serverless
- Yandex Compute VM
- Yandex Application Load Balancer
- Yandex Virtual Private Cloud
- Yandex Object Storage
- Prometheus, Grafana, Blackbox Exporter, Node Exporter and Mailpit (local Compose stack)
- Terraform
- pytest

## Project layout

- `frontend/` contains the HTML page, styles, JavaScript and images.
- `backend/` contains the Flask API, Python dependencies and tests.
- [`monitoring/`](monitoring/README.md) runs the local stack with Docker Compose.
- `terraform/` provisions the infrastructure and packages both directories.

Run Python commands from the repository root. Without `STATIC_BASE_URL`, Flask serves local assets at `/static/`. Live CRUD still requires YDB.

### Backend API

- `GET /live` checks the HTTP process without opening YDB. Use this for VM recovery.
- `GET /health` checks YDB readiness and returns 503 on failure. Use this for ALB routing.
- `X-Backend-Instance` identifies the responding host across Gunicorn workers. Compare it on repeated API requests through the load balancer. Distribution need not alternate.
- Each worker initializes the shared table lazily with idempotent DDL. Conflicting updates retry the full serializable transaction and reread the row before applying the patch.


- `backend/app.py` builds the Flask app and registers JSON error handlers.
- `backend/config.py` reads settings. The local launcher loads the root `.env` first.
- `backend/routes/` contains the task and health blueprints.
- `backend/schemas/task.py` defines Pydantic v2 request and response models.
- `backend/repositories/` initializes YDB on demand. Tests inject an in-memory repository.

Send JSON objects with `Content-Type: application/json`. POST to `/api/tasks` with a
`title` (1–200 characters after trimming). PUT to `/api/tasks/<id>` with a title,
a boolean `completed`, or both. Omitted fields stay unchanged. Nulls, unknown
fields and empty updates return 400. Unsupported content types return 415.
API errors contain an `error` string and schema violations include `details`.

### YDB integrity checks

The readiness probe reads the task columns with LIMIT 1. It accepts an empty table.
Updates and deletes read and write in one serializable transaction, including on retries.
Use a separate test database for a live CRUD check. The unit suite exercises the SDK
parameter converter but simulates sessions and transaction conflicts.

Before serving an existing database, back it up and run the following from the project
root with the intended YDB environment. The audit lists invalid IDs and field names.
The first connection may initialize a missing table. Scanning does not change rows.

```sh
python -m flask --app backend.app audit-tasks
python -m flask --app backend.app audit-tasks --repair-id <id> --completed false
python -m flask --app backend.app audit-tasks
```

Replace the example ID and field with verified values from the backup. Repair accepts
--title, --completed and --created-at (with time zone). It refreshes updated_at and
refuses to overwrite healthy rows or save an invalid result. Restore invalid primary
keys separately from backup. Keep the strict list response contract and resolve all
audit errors before deployment. A malformed row can still block the list until repaired.

### Frontend checks

The page loads three deferred scripts in order. The API client handles HTTP requests,
the row renderer displays confirmed state and the form controller serializes writes.
Refresh reconciles an uncertain result without automatically repeating a write.
Check the refreshed list before retrying a submission after a connection failure.

Browser tests use the actual page and static files served by the Flask test client.
They intercept API calls to control failures and response order. No YDB access is needed.

```sh
python -m pip install playwright==1.66.1
python -m playwright install chromium --only-shell
python -m pytest -q tests/test_frontend.py
```

Without Playwright, pytest skips the browser module.

## Architecture

```text
Browser
  |
  | HTTP :80
  v
Application Load Balancer
  |
  | HTTP :8080, restricted to ALB security group
  v
Instance Group (one VM in each of two zones) -> shared YDB Serverless (task CRUD)
  |
  +-- public CSS / JS / SVG <- Yandex Object Storage
```

Only static assets in `frontend/css`, `frontend/js`, and `frontend/images` are public. The VM runs the server and YDB credentials are supplied through its attached service account. Do not publish the Flask source, YDB credentials, Terraform state, or `.tfvars`.

## Local prerequisites

- Python 3.10+
- A YDB endpoint and database for live YDB runs
- YDB credentials via environment variables or the VM metadata service
- A Yandex Cloud account for deployment
- Terraform 1.7+
- Yandex Cloud CLI or provider credentials, optional for authenticated deployment

No cloud resources are needed for the unit-test suite.

## Run locally

Create a virtual environment and install dependencies with the normal platform-specific Python commands. This is a Windows-host example:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q
```

PowerShell activation policy may require your existing environment to allow local scripts. Alternatively, run `.venv\Scripts\python.exe` directly.

### Local configuration

From the project root, copy the template once if the file is missing.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Edit the root `.env` locally. Never commit tokens or put this file in `frontend/`.
Existing environment variables take priority. Restart the process after changes.

| Variable | Purpose |
| --- | --- |
| `YDB_ENDPOINT` | YDB gRPC endpoint including scheme and port, e.g. `grpcs://<host>:2135`. |
| `YDB_DATABASE` | Database path from the connection settings, e.g. `/ru-central1/<folder>/<database>`. |
| `YDB_ACCESS_TOKEN_CREDENTIALS` | Uncomment for Serverless and supply a short-lived IAM token. Refresh when expired. |
| `YDB_ANONYMOUS_CREDENTIALS` | Set to `1` only for a separately running local YDB that accepts anonymous requests. Use one authentication mode at a time. |
| `PORT` | Local port for `python -m backend.app`, default `8080`. |
| `FLASK_DEBUG` | Optional local debug mode, off by default. |
| `STATIC_BASE_URL` | Leave blank for local assets or set a public HTTPS asset base URL. |

Run from the repository root with the development dependencies installed.

```powershell
.venv\Scripts\python.exe -m backend.app
```

Open `http://127.0.0.1:8080/`. Without YDB, the page and assets load but task operations fail and `/health` returns 503. Unit tests use in-memory storage. The browser calls the same origin and needs no separate environment file.

On the VM, Cloud-init sets `YDB_METADATA_CREDENTIALS=1` to use the attached service account. Gunicorn reads the service environment and binds to port 8080. Do not upload the local `.env` to the VM.

## Preview a fresh deployment

From a clean checkout with Python 3.10+, Terraform and the YC CLI, run these commands in `terraform/` before creating any tfvars or local state. Substitute your profile name. The preview checks the default two-zone layout including monitoring.

```powershell
terraform init -lockfile=readonly
terraform fmt -check -recursive
terraform validate
terraform test
python preview.py --profile yc-devops-learn
# If HDD quota is tight, compare an alternative with two SSD boot disks
python preview.py --profile yc-devops-learn --ssd
```

The preview reads cloud quotas, then runs an authenticated plan using test SSH and Lockbox inputs. It never applies changes or writes a plan file. Exit 0 means the checked quotas and plan passed, 2 means the plan passed with quota issues, and 1 indicates a failed check. Capacity is shared and can change. A plan does not verify the secret, bucket name availability or permission to provision resources.

The default layout needs 30 GiB HDD in A and 10 GiB HDD in D. With `--ssd` it needs 10 GiB SSD per zone and 20 GiB HDD in A. To use that alternative for a real deployment set `backend_disk_type = "network-ssd"` in your ignored tfvars **before** deployment. Changing disk types for an existing group may disrupt service. Compare pricing for three VMs, four public IPv4 addresses, four disks and two ALB zones. Include traffic, storage, YDB and Lockbox usage.

For deployment replace the test inputs with your SSH public key, trusted /32 and a dedicated Lockbox secret as described in [the monitoring guide](monitoring/cloud/README.md). Leave Gmail disabled for Mailpit. Run a separate plan with the real inputs and review it before deploying.

## Deploy from the single Terraform root

All infrastructure is in [`terraform/`](terraform/). This is the only Terraform root; there are no modules.

1. Copy `terraform/terraform.tfvars.example` to `terraform/terraform.tfvars`.
2. Enter a real cloud ID, folder ID, globally unique bucket name, and optional absolute CDN URL.
3. Check the active Yandex CLI profile and target folder. Use a short-lived IAM token in the process environment. Remove any old `iam_token` entry from tfvars. For PowerShell, run the following in `terraform/`:

```powershell
yc config profile list
yc config get folder-id
$token = yc iam create-token
if ($LASTEXITCODE -ne 0 -or !$token) { throw "Check the active yc profile and sign in again." }
$env:YC_TOKEN = $token
Remove-Variable token
terraform init
terraform validate
terraform plan
```

4. Check the plan, permissions and costs before running `terraform apply`. Use the `alb_public_address` output. A successful plan does not prove write access to Object Storage. Try IAM authentication first and check bucket permissions before considering separate S3 credentials.
5. Run `Remove-Item Env:YC_TOKEN` when finished. Keep tokens, private keys, tfvars and state out of source control.

## Ports

- `80/tcp`: public ALB listener
- `8080/tcp`: VM application and ALB health check; VM ingress accepts the ALB security group and platform health probes only
- `22/tcp`: closed unless an SSH public key is configured. The monitoring VM accepts SSH only from the trusted administrator /32.
- `9100/tcp` and `9101/tcp`: optional private application metrics and readiness, restricted to the monitoring security group.
- egress: allowed from network resources so the VM can reach YDB, package repositories, and cloud metadata

Set `ssh_public_key` to a single OpenSSH public key to allow SSH from `subnet_cidr`. For direct access, also set `ssh_admin_cidr` to your trusted public IPv4 address with /32. Use the default Ubuntu account. After changing the key, follow the rolling recreation procedure below.

Cloud-init stops on setup errors and runs `pip check` before enabling Gunicorn. The service runs as the unprivileged `task-manager` user. Check `cloud-init status --long`, `/var/log/cloud-init-output.log` and `sudo journalctl -u task-manager` if startup fails.

## YDB persistence

The VM service account receives [`ydb.editor`](https://yandex.cloud/en/docs/ydb/security/) on the project database only. The deploying identity must be able to manage its IAM policy. `YdbTaskRepository.init()` creates a `tasks` table at first API request. List, create, update, and delete operations use YQL transactions. YDB endpoint/database values come from Terraform and are written to systemd environment variables.

Database deletion protection defaults to true. Before an intentional teardown, back up the data, set `ydb_deletion_protection = false`, review the plan and apply that change separately. Verify protection is disabled before running `terraform plan -destroy` and reviewing the proposed deletion. Destroying the database loses all tasks. Restore the default before redeploying.

## Static assets

Terraform creates public-read Object Storage objects with explicit MIME types:

- `css/app.css`: `text/css`
- `js/api.js`, `js/tasks.js`, `js/app.js`: `application/javascript`
- `images/cloud.svg`: `image/svg+xml`

The bucket has listing disabled. The HTML is generated on the VM and references the Object Storage/optional CDN base URL. HTTPS/certificates are not configured in this HTTP teaching setup.

## Monitoring

Run `python -m backend.app` and open [the local Prometheus endpoint](http://127.0.0.1:8080/metrics).
It works without YDB. Only loopback clients can scrape it. The current ALB connects from a remote address and receives 404. Do not forward the endpoint through a local public proxy.

| Series | Meaning |
| --- | --- |
| `http_requests_total` | Responses by method, route template and status. Exclude probes with `route!~"/health|/live"` when measuring user traffic. |
| `http_request_duration_seconds` | Flask response time histogram by method and route, excluding network transfer. |
| `ydb_requests_total`, `ydb_errors_total` | Logical operations by name, including connection attempts. Retries count once. |
| `ydb_request_duration_seconds` | Time per operation including retries. |
| `tasks_created_total`, `tasks_completed_total`, `tasks_deleted_total` | Successful writes. Completion counts transitions from false to true. |

Scrapes do not count as traffic. Metrics contain no task titles or IDs. These are process counters, not a durable audit log.

On Linux, run `gunicorn --config backend/gunicorn_conf.py --workers 2 backend.app:app` from the repository root without preload. Each master creates a private temporary directory before its workers import the client. Workers share counter and histogram data until the master restarts. See [multiprocess mode](https://prometheus.github.io/client_python/multiprocess/).

See the [local monitoring guide](monitoring/README.md) for Compose startup, Grafana access and the smoke test. The [dashboard and alerts](monitoring/README.md#dashboard-and-alerts) use Mailpit locally. The Gmail override is opt-in. Enable the [optional monitoring VM](monitoring/cloud/README.md) in the same Terraform root using a dedicated Lockbox secret and an SSH tunnel.

## Deployment prerequisites and unverified platform checks

The ALB security group includes the documented `predefined_target = "loadbalancer_healthchecks"` ingress rule on TCP port `30080`. This platform health-check ingress is separate from the application/backend health check.

The VM security group permits port 8080 from the ALB security group and the predefined platform health check sources. The ALB backend is also configured with target port `8080` and healthcheck port `8080`. No 30080 listener or Gunicorn process is used by this application.

## Verification status

Run these checks from `terraform/` with Terraform 1.7+ and the locked Yandex provider. Initialization needs access to the provider package. The tests use a mock provider and do not need cloud credentials.

```sh
terraform init -backend=false
terraform fmt -check -recursive
terraform validate
terraform test
```

### Backend rollout

The fixed group runs two standard-v3 VMs with 2 vCPUs at 50%, 2 GiB RAM and a 10 GiB boot disk each (HDD by default). Use different zones and disjoint subnets (defaults ru-central1-a and ru-central1-d). The group owns the ALB target group. ALB uses `/health` for routing. Instance Groups uses `/live` independently for recovery and ignores ALB readiness failures. Allow time for first boot and verify both targets before a failover test.

The group controller receives compute.editor, alb.editor, vpc.user and vpc.publicAdmin in the project folder and iam.serviceAccounts.user on the application account only. The deploying identity must be allowed to grant these roles. The VM template only attaches the application account.

For an existing standalone deployment, inspect the removal of the old VM and target group before applying. Schedule downtime for that migration. The output `backend_group_id` replaces `vm_id`.

Cloud-init installs the code on first boot. A template metadata update can restart existing VMs without rerunning first boot. After applying a changed bootstrap (backend, HTML, requirements, SSH or monitoring), check the instances and roll any stale deployment using the group policy. This recreates boot disks and loses local files. Check that both targets are healthy first.

```powershell
$group = terraform output -raw backend_group_id
yc compute instance-group list-instances --id $group
# Only for a reviewed deployment update, never during plan verification
yc compute instance-group rolling-recreate --id $group --all
```

The policy permits one unavailable VM and no extra replicas. Verify each target and the X-Backend-Instance response header through the ALB after rollout. Tasks live in YDB. Changes limited to CSS, JavaScript or SVG update the corresponding bucket objects.

These tests do not verify live permissions, image availability, VM startup, YDB connectivity or ALB health. Review the authenticated plan before applying.


## План завершения и подготовки к защите

Этот план дополняет разделы Run locally, Deploy и Verification status выше. Он не заменяет критерии курса: сначала сверьте его с заданием преподавателя и отметьте обязательные артефакты, сроки и условия демонстрации.

### 1. Проверить требования и текущее состояние
Сопоставьте требования курса с функциями приложения и облачными сервисами; составьте список того, что ещё не выполнено. Зафиксируйте фактические результаты отдельно от планов: на момент описания в Verification status развёртывание и интеграции в Yandex Cloud не были проверены.

### 2. Проверить приложение локально
Подготовьте Python 3.10+, создайте .venv, установите backend/requirements-dev.txt и выполните python -m pytest -q по разделу Run locally. Запишите результат и исправьте ошибки. Unit-тесты используют память, поэтому их успех не подтверждает работу настоящей YDB.

Для локального запуска с YDB подготовьте endpoint и путь базы, временные учётные данные в файле .env (STATIC_BASE_URL необязателен); запустите Flask по инструкции выше. Проверьте страницу, создание, просмотр, изменение, отметку выполнения и удаление задач, а также некорректный ввод.

### 3. Подготовить и проверить облако
Подготовьте аккаунт Yandex Cloud с доступом к нужным сервисам, cloud ID, folder ID и уникальное имя бакета. Проверьте квоты и оцените стоимость ресурсов на время работы и защиты.

В terraform скопируйте terraform.tfvars.example в terraform.tfvars и заполните параметры. Для авторизации используйте временный IAM-токен через YC_TOKEN по инструкции в разделе Deploy. Не публикуйте ключи, токены, tfvars и Terraform state.

Выполните terraform init и terraform validate, разберите диагностику и сверьте несовместимости с документацией. Изучите terraform plan: какие ресурсы будут созданы, их настройки и расходы. Только после проверки плана развёртывайте инфраструктуру с terraform apply.

Проверьте вывод alb_public_address, состояние VM и Application Load Balancer, health check, доступ VM к YDB и загрузку CSS, JavaScript и изображений из Object Storage. При ошибках изучите диагностику Terraform, состояние ресурсов и журналы приложения; повторите проверки после исправлений.

### 4. Проверить результат в облаке
Откройте адрес ALB и выполните полный сценарий CRUD. Обновите страницу и перезапустите приложение или VM: задачи должны сохраниться в YDB. Проверьте ошибки ввода и недоступность зависимостей. Сохраните результаты и скриншоты без секретов.

Проверить локальные метрики можно через GET /metrics на 127.0.0.1. Для защиты потребуется показать дашборд и получение тестового уведомления. Учебная схема использует HTTP; если требуется защищённый публичный доступ, отдельно настройте и проверьте HTTPS.

### 5. Подготовить материалы и демонстрацию
Подготовьте описание задачи, требований и реализованных возможностей; схему Browser → ALB → Instance Group (2 × Flask) → YDB и Object Storage для статики; объяснение Terraform, сетевых правил и сервисного аккаунта. Покажите отдельно, что тестируется локально, а что проверено в реальном облаке.

Подготовьте презентацию или отчёт в требуемом формате, ссылки на репозиторий и работающий адрес, результаты тестов, скриншоты ресурсов и мониторинга. Не показывайте секреты или state. Отрепетируйте создание и изменение задачи, отметку выполнения, обновление страницы и удаление; покажите здоровье ALB, YDB, статику и метрики.

Подготовьте резервные скриншоты или запись на случай сбоев сети; честно обозначьте ограничения и ещё не проверенные пункты. Заранее проверьте регламент выступления и возможность доступа к демонстрации.

### 6. После защиты
Сохраните материалы и данные по условиям курса. Если облачные ресурсы больше не нужны, сначала определите, что сохранить, затем проверьте план удаления и стоимость; после согласованного удаления проверьте оставшиеся ресурсы и начисления.