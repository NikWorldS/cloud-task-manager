variable "monitoring_secret_id" {
  description = "Existing Lockbox secret ID. Null keeps the monitoring VM and data disk disabled."
  type        = string
  default     = null

  validation {
    condition     = var.monitoring_secret_id == null || can(regex("^[a-z0-9]{20}$", var.monitoring_secret_id))
    error_message = "Use a Lockbox secret ID, never the secret contents."
  }
}

variable "monitoring_gmail" {
  type        = bool
  default     = false
  description = "Deliver real notifications via Gmail instead of the private Mailpit inbox."
}

locals {
  monitor        = var.monitoring_secret_id != null
  monitoring_dir = "${path.module}/../monitoring"
  monitor_images = yamldecode(file("${local.monitoring_dir}/docker-compose.yml")).services
  app_hosts      = [for i in range(1, local.replicas + 1) : "${local.host_prefix}-${i}.ru-central1.internal"]
  alb_url        = "http://${yandex_alb_load_balancer.task_manager.listener[0].endpoint[0].address[0].external_ipv4_address[0].address}"

  # Explicit allowlist: never package .env, local secrets or an entire working tree.
  monitor_files = local.monitor ? merge({
    for path in [
      "blackbox/blackbox.yml",
      "compose.gmail.yml",
      "grafana/dashboards/task-manager.json",
      "grafana/provisioning/datasources/prometheus.yml",
      "grafana/provisioning/dashboards/provider.yml",
      "grafana/provisioning/alerting/email.yml",
      "grafana/provisioning/alerting/rules.yml",
      "cloud/start.py",
    ] : path => file("${local.monitoring_dir}/${path}")
    }, {
    "docker-compose.yml" = templatefile("${local.monitoring_dir}/cloud/compose.yml.tftpl", {
      images = { for k in ["prometheus", "grafana", "blackbox", "mailpit"] : k => local.monitor_images[k].image }
    })
    "prometheus/prometheus.yml" = templatefile("${local.monitoring_dir}/cloud/prometheus.yml.tftpl", {
      app_hosts = local.app_hosts
      alb_url   = local.alb_url
    })
  }) : {}

  monitoring_init = local.monitor ? templatefile("${path.module}/monitoring-cloud-init.yaml", {
    ssh_public_key = trimspace(var.ssh_public_key)
    files          = { for name, body in local.monitor_files : name => base64gzip(replace(body, "\r\n", "\n")) }
    secret_id      = var.monitoring_secret_id
    mode           = var.monitoring_gmail ? "gmail" : "mailpit"
  }) : ""
}

resource "yandex_iam_service_account" "monitoring" {
  count     = local.monitor ? 1 : 0
  name      = "task-manager-monitoring"
  folder_id = var.folder_id
}

resource "yandex_lockbox_secret_iam_member" "monitoring" {
  count     = local.monitor ? 1 : 0
  secret_id = var.monitoring_secret_id
  role      = "lockbox.payloadViewer"
  member    = "serviceAccount:${yandex_iam_service_account.monitoring[0].id}"
}

resource "yandex_compute_disk" "monitoring" {
  count     = local.monitor ? 1 : 0
  name      = "task-manager-metrics"
  folder_id = var.folder_id
  zone      = var.zone
  type      = "network-hdd"
  size      = 10
}

resource "terraform_data" "monitoring" {
  count            = local.monitor ? 1 : 0
  triggers_replace = sha256(local.monitoring_init)
}

resource "yandex_compute_instance" "monitoring" {
  count              = local.monitor ? 1 : 0
  name               = "task-manager-monitoring"
  platform_id        = "standard-v3"
  folder_id          = var.folder_id
  zone               = var.zone
  service_account_id = yandex_iam_service_account.monitoring[0].id

  lifecycle {
    replace_triggered_by = [terraform_data.monitoring[count.index]]
    precondition {
      condition     = var.ssh_public_key != "" && var.ssh_admin_cidr != null
      error_message = "Monitoring requires an SSH public key and a trusted administrator /32 for the tunnel."
    }
  }

  resources {
    cores         = 2
    memory        = 2
    core_fraction = 50
  }

  boot_disk {
    initialize_params {
      image_id = data.yandex_compute_image.ubuntu.id
      size     = 10
      type     = "network-hdd"
    }
  }

  secondary_disk {
    disk_id     = yandex_compute_disk.monitoring[0].id
    device_name = "monitor-data"
    auto_delete = false
  }

  network_interface {
    subnet_id          = yandex_vpc_subnet.task_manager.id
    nat                = true
    security_group_ids = [yandex_vpc_security_group.monitoring[0].id]
  }

  metadata   = { user-data = local.monitoring_init }
  depends_on = [yandex_lockbox_secret_iam_member.monitoring]
}
