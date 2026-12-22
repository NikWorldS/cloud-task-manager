# Monitoring on Yandex Compute Cloud

Use the existing `terraform/` root. Monitoring is off until `monitoring_secret_id` is set. Enabling it adds a paid Ubuntu VM (2 vCPUs at 50%, 2 GiB RAM), a public IPv4 address, a 10 GiB boot disk, a separate 10 GiB data disk, a security group and a service account. Check quotas, Lockbox availability and costs before deployment. Enabling or disabling monitoring changes both application bootstraps. Follow the backend rollout instructions in the root README.

## Prepare access

1. Create a dedicated [Lockbox secret](https://yandex.cloud/en/docs/lockbox/operations/secret-create) outside Terraform. Add the text entry `GRAFANA_ADMIN_PASSWORD`. Use a unique single-line password. Use the standard managed encryption key unless you have arranged the additional decryption permissions required for a customer key.
2. Keep `monitoring_gmail = false` during the demonstration. For real delivery, the same secret also needs text entries `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` and `ALERT_EMAIL`. Use an eligible [Google app password](https://support.google.com/accounts/answer/185833) without spaces and a recipient authorized to receive alerts. Setting `monitoring_gmail = true` enables real delivery via STARTTLS, including existing incidents.
3. Ensure the deploying identity can grant [`lockbox.payloadViewer`](https://yandex.cloud/en/docs/lockbox/security/) on this secret and attach the new service account. The application VM keeps its own identity. Do not grant either identity folder-wide Lockbox access.
4. In your ignored `terraform/terraform.tfvars`, set these values alongside the existing project inputs. Replace the examples with your actual public SSH key, trusted public IPv4 /32 and secret ID.

```hcl
ssh_public_key       = "ssh-ed25519 AAAA... admin"
ssh_admin_cidr       = "203.0.113.10/32"
monitoring_secret_id = "e6q00000000000000000"
monitoring_gmail     = false
```

Only the secret ID goes into Terraform. Never put secret contents into tfvars, user data, environment files in Git or a Terraform data source. The monitoring service fetches the current [secret payload](https://yandex.cloud/en/docs/lockbox/api-ref/Payload/get) using a short-lived VM identity token at startup. Password files live in `/run/task-monitor`. Restart `task-monitor.service` to refresh SMTP credentials. The Grafana admin password only initializes an empty Grafana database. Rotate existing admin passwords in Grafana as well.

## Deploy and verify

From the repository root run `python monitoring/cloud/test_start.py`. Then from `terraform/` run the following checks.

```sh
terraform init
terraform fmt -check -recursive
terraform validate
terraform test
terraform plan
```

The last command needs the authenticated provider and project inputs described in the root README. Check the group template, monitoring VM replacements, disk actions and access grants before applying the reviewed configuration. After deployment, run `terraform output -raw monitoring_tunnel`. Run the displayed SSH command in a separate terminal, supplying `-i` before the destination if the key is outside your SSH agent. Verify the host fingerprint.

- [Grafana](http://127.0.0.1:3300/d/task-manager/cloud-task-manager) uses login `admin` and the initial Lockbox password. In Explore run `up` and `probe_success`. Check the ten alert rules. Expect two ready backends and nine successful scrape targets excluding Prometheus itself. Compare traffic and CPU by replica. If one backend fails readiness for a minute, expect BackendDegraded. If neither is ready, expect NoBackendReady. HTTP 503 on the private readiness check also triggers DatabaseUnavailable. A failed scrape is tracked separately.
- [Mailpit](http://127.0.0.1:8325/) is available through the tunnel in the default mode. Use the Grafana contact point test and verify the new message. The Gmail mode omits Mailpit.
- The dashboard links in emails use the tunnel address. Other users need their own authorized tunnel.
- On the monitoring VM inspect `cloud-init status --long`, `findmnt /srv/monitor-data` and `sudo journalctl -u task-monitor.service`. On each application VM check `sudo systemctl status task-manager nginx prometheus-node-exporter`.

## Network and lifecycle

The only ingress to the monitoring VM is SSH from the trusted /32. Grafana and Mailpit bind to loopback. Prometheus and Blackbox stay inside Docker. The template assigns task-manager-app-1 and task-manager-app-2 as hostnames. Verify both .ru-central1.internal names resolve inside the VPC after initial deployment and replacement. Prometheus reads application CPU and memory on private TCP 9100 and Flask metrics on TCP 9101. Only the monitoring security group can reach those ports. Nginx proxies exactly `/metrics` and `/health` to loopback. The public ALB continues to use port 8080 where Flask rejects non-local metrics requests.

Blackbox checks the public home page through the ALB and tests readiness directly on private port 9101. A 503 from the application can therefore still signal a database problem after the ALB removes both backends. Readiness failures can also reflect credentials or table permissions. The monitoring VM cannot alert on its own outage.

The monitoring bootstrap bundles an allowlist of versioned configuration files. Changes to them, ALB address, key, secret ID or mail mode can replace the monitoring VM. The data disk remains attached across replacements by detaching from the old VM and mounting on the new one. The startup service refuses to run without the mount. Prometheus keeps up to seven days with a 5 GB retention target. Mailpit messages are temporary.

**Removal deletes data.** Setting the secret ID back to null, changing zones or destroying the project can destroy the separately managed disk. Before doing so, stop the service, snapshot the disk identified by `terraform output -raw monitoring_disk_id`, and review the plan. Disk persistence during VM replacement is not a backup. Lockbox remains outside the Terraform lifecycle.

### Public API checks

Blackbox requests GET /api/tasks through the ALB every five seconds without retries. This adds 12 list operations per minute. The two cloud-only panels show any failed probe and the highest sampled status over the past minute. A zero HTTP code means no HTTP response. Samples can miss short incidents. Flask counters exclude errors generated upstream. PublicApiUnavailable fires after one minute of failing evaluations. Email timestamps use Asia/Yekaterinburg (UTC+5).
