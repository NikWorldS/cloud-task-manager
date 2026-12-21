# Yandex Cloud Task Manager

A small persistent task manager for a Yandex Cloud course. The Flask application uses YDB Serverless for CRUD storage, Yandex Object Storage serves only the public CSS, JavaScript, and SVG assets, and an Application Load Balancer routes HTTP traffic to a VM target.

## Stack

- Python 3.10+ and Flask 3.1.2
- Gunicorn
- Yandex Managed Database for YDB Serverless
- Yandex Compute VM
- Yandex Application Load Balancer
- Yandex Virtual Private Cloud
- Yandex Object Storage
- Yandex Monium
- Terraform
- pytest

## Project layout

- `frontend/` contains the HTML page, styles, JavaScript and images.
- `backend/` contains the Flask API, Python dependencies and tests.
- `terraform/` provisions the infrastructure and packages both directories.

Run Python commands from the repository root. Without `STATIC_BASE_URL`, Flask serves local assets at `/static/`. Live CRUD still requires YDB.

### Backend API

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
Compute VM -> YDB Serverless (task CRUD)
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

## Deploy from the single Terraform root

All infrastructure is in [`terraform/`](terraform/). This is the only Terraform root; there are no modules.

1. Copy `terraform/terraform.tfvars.example` to `terraform/terraform.tfvars`.
2. Enter a real cloud ID, folder ID, globally unique bucket name, and optional absolute CDN URL.
3. Authenticate the Yandex provider with `YC_TOKEN`, or supply the optional `iam_token` variable.
4. Configure separate Object Storage S3 credentials for `yandex_storage_object` resources. The provider's storage S3 authentication is separate from `YC_TOKEN`. Use a Yandex Cloud provider shared credentials file or the provider storage credential variables documented for the pinned provider version. Never put access keys or secrets in `terraform.tfvars`, source control, or Terraform state where avoidable.
5. From `terraform/`, run `terraform init`, `terraform validate`, `terraform plan`, and `terraform apply`.
6. Use the `alb_public_address` output.

Keep `terraform.tfvars` and `.terraform` out of source control. The example and ignore rules prevent credential and state leakage.

## Ports

- `80/tcp`: public ALB listener
- `8080/tcp`: VM application and ALB health check; VM ingress is restricted to the ALB security group
- `22/tcp`: documented administrative SSH only, restricted to `10.20.10.0/24`; it is not public
- egress: allowed from network resources so the VM can reach YDB, package repositories, and cloud metadata

The VM has no public SSH key unless `ssh_public_key` is configured.

## YDB persistence

The VM service account receives `ydb.editor` for the folder. `YdbTaskRepository.init()` creates a `tasks` table at first API request. List, create, update, and delete operations use YQL transactions. YDB endpoint/database values come from Terraform and are written to systemd environment variables.

## Static assets

Terraform creates public-read Object Storage objects with explicit MIME types:

- `css/app.css`: `text/css`
- `js/api.js`, `js/tasks.js`, `js/app.js`: `application/javascript`
- `images/cloud.svg`: `image/svg+xml`

The bucket has listing disabled. The HTML is generated on the VM and references the Object Storage/optional CDN base URL. HTTPS/certificates are not configured in this HTTP teaching setup.

## Monitoring

Yandex Monitoring was discontinued on 2026-12-01. Metrics are now served by Monium, so this project does not include an unverified Terraform Monitoring resource or deploy a dashboard/alarm.

After deployment and after verifying the current Monium console/API, create one dashboard with:

- Requests: `load_balancer.requests_count_per_second`, service `application-load-balancer`, label `load_balancer=<ALB ID>`, and optionally `code`
- Latency: histogram `load_balancer.requests_latency_milliseconds`, service `application-load-balancer`, label `load_balancer=<ALB ID>`
- 5xx: `load_balancer.requests_count_per_second{code=~"5.."}` with the `load_balancer` label

Create a 5xx alert in Monium with the 5xx query, an evaluation period of 5 minutes, and a threshold greater than 0 requests/second (or a course-specific threshold). Attach a notification channel only after verifying the current Monium alert syntax and channel format.

The exact dashboard widget schema and alert API are unverified here. Use only values confirmed in the deployed Monium interface or current product documentation.

## Deployment prerequisites and unverified platform checks

The ALB security group includes the documented `predefined_target = "loadbalancer_healthchecks"` ingress rule on TCP port `30080`. This platform health-check ingress is separate from the application/backend health check.

The VM security group permits `/health` traffic on `8080/tcp` only from the ALB security group. The ALB backend is also configured with target port `8080` and healthcheck port `8080`. No 30080 listener or Gunicorn process is used by this application.

## Verification status

Run these checks from `terraform/` with Terraform 1.7+ and the locked Yandex provider. Initialization needs access to the provider package. The tests use a mock provider and do not need cloud credentials.

```sh
terraform init -backend=false
terraform fmt -check -recursive
terraform validate
terraform test
```

Changes to the rendered cloud-init payload (backend code, requirements, HTML or runtime settings) replace the single VM. Expect downtime during startup and loss of files on the boot disk. Tasks live in YDB. Changes limited to CSS, JavaScript or SVG update the corresponding bucket objects.

These tests do not verify live permissions, image availability, VM startup, YDB connectivity or ALB health. Review the authenticated plan before applying. Monium dashboards and alerts are configured manually.


## План завершения и подготовки к защите

Этот план дополняет разделы Run locally, Deploy и Verification status выше. Он не заменяет критерии курса: сначала сверьте его с заданием преподавателя и отметьте обязательные артефакты, сроки и условия демонстрации.

### 1. Проверить требования и текущее состояние
Сопоставьте требования курса с функциями приложения и облачными сервисами; составьте список того, что ещё не выполнено. Зафиксируйте фактические результаты отдельно от планов: на момент описания в Verification status развёртывание и интеграции в Yandex Cloud не были проверены.

### 2. Проверить приложение локально
Подготовьте Python 3.10+, создайте .venv, установите backend/requirements-dev.txt и выполните python -m pytest -q по разделу Run locally. Запишите результат и исправьте ошибки. Unit-тесты используют память, поэтому их успех не подтверждает работу настоящей YDB.

Для локального запуска с YDB подготовьте endpoint и путь базы, временные учётные данные в файле .env (STATIC_BASE_URL необязателен); запустите Flask по инструкции выше. Проверьте страницу, создание, просмотр, изменение, отметку выполнения и удаление задач, а также некорректный ввод.

### 3. Подготовить и проверить облако
Подготовьте аккаунт Yandex Cloud с доступом к нужным сервисам, cloud ID, folder ID и уникальное имя бакета. Проверьте квоты и оцените стоимость ресурсов на время работы и защиты.

В terraform скопируйте terraform.tfvars.example в terraform.tfvars и заполните параметры. Авторизацию провайдера Yandex и отдельные S3-учётные данные для Object Storage настройте по разделу Deploy и документации закреплённой версии провайдера. Не публикуйте ключи, токены, tfvars и Terraform state.

Выполните terraform init и terraform validate, разберите диагностику и сверьте несовместимости с документацией. Изучите terraform plan: какие ресурсы будут созданы, их настройки и расходы. Только после проверки плана развёртывайте инфраструктуру с terraform apply.

Проверьте вывод alb_public_address, состояние VM и Application Load Balancer, health check, доступ VM к YDB и загрузку CSS, JavaScript и изображений из Object Storage. При ошибках изучите диагностику Terraform, состояние ресурсов и журналы приложения; повторите проверки после исправлений.

### 4. Проверить результат в облаке
Откройте адрес ALB и выполните полный сценарий CRUD. Обновите страницу и перезапустите приложение или VM: задачи должны сохраниться в YDB. Проверьте ошибки ввода и недоступность зависимостей. Сохраните результаты и скриншоты без секретов.

После проверки актуального интерфейса Monium подготовьте панель с запросами, задержкой и 5xx и настройте алерт, как описано в Monitoring. Схема виджетов и API в проекте не подтверждены; сверьте их с актуальной документацией. Учебная схема использует HTTP; если требуется защищённый публичный доступ, отдельно настройте и проверьте HTTPS.

### 5. Подготовить материалы и демонстрацию
Подготовьте описание задачи, требований и реализованных возможностей; схему Browser → ALB → VM/Flask → YDB и Object Storage для статики; объяснение Terraform, сетевых правил и сервисного аккаунта. Покажите отдельно, что тестируется локально, а что проверено в реальном облаке.

Подготовьте презентацию или отчёт в требуемом формате, ссылки на репозиторий и работающий адрес, результаты тестов, скриншоты ресурсов и мониторинга. Не показывайте секреты или state. Отрепетируйте создание и изменение задачи, отметку выполнения, обновление страницы и удаление; покажите здоровье ALB, YDB, статику и метрики.

Подготовьте резервные скриншоты или запись на случай сбоев сети; честно обозначьте ограничения и ещё не проверенные пункты. Заранее проверьте регламент выступления и возможность доступа к демонстрации.

### 6. После защиты
Сохраните материалы и данные по условиям курса. Если облачные ресурсы больше не нужны, сначала определите, что сохранить, затем проверьте план удаления и стоимость; после согласованного удаления проверьте оставшиеся ресурсы и начисления.