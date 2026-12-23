mock_provider "yandex" {
  mock_data "yandex_compute_image" {
    defaults = { id = "fixed-image" }
  }
  mock_resource "yandex_ydb_database_serverless" {
    defaults = { ydb_api_endpoint = "ydb.test:2135", database_path = "/test/tasks" }
  }
}

# Set deployment inputs explicitly so local tfvars cannot change these fixtures.
variables {
  zone                    = "ru-central1-a"
  secondary_zone          = "ru-central1-d"
  subnet_cidr             = "10.20.10.0/24"
  secondary_subnet_cidr   = "10.20.11.0/24"
  monitoring_gmail        = false
  backend_disk_type       = "network-hdd"
  static_cdn_domain       = ""
  ydb_deletion_protection = true
  vm_image_family         = "ubuntu-2204-lts"
  cloud_id                = "b1g00000000000000000"
  folder_id               = "b1g00000000000000001"
  bucket_name             = "task-manager-test"
  monitoring_secret_id    = "e6q00000000000000000"
  ssh_admin_cidr          = "203.0.113.10/32"
  ssh_public_key          = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA test"
}

run "disabled" {
  command = apply
  variables { monitoring_secret_id = null }
  assert {
    condition     = length(yandex_compute_instance.monitoring) == 0 && length(yandex_compute_disk.monitoring) == 0 && !strcontains(local.cloud_init, "9101")
    error_message = "Disabled monitoring must not provision resources or install exporters."
  }
}

run "require_admin" {
  command = plan
  variables { ssh_admin_cidr = null }
  expect_failures = [yandex_compute_instance.monitoring[0]]
}

run "enabled" {
  command = apply
  assert {
    condition = (
      length(yandex_vpc_security_group.monitoring[0].ingress) == 1 &&
      one(yandex_vpc_security_group.monitoring[0].ingress).port == 22 &&
      one(one(yandex_vpc_security_group.monitoring[0].ingress).v4_cidr_blocks) == var.ssh_admin_cidr &&
      toset([for r in yandex_vpc_security_group.vm.ingress : r.port if r.security_group_id == yandex_vpc_security_group.monitoring[0].id]) == toset([9100, 9101])
    )
    error_message = "Allow admin SSH only and restrict both scrape ports to the monitoring SG."
  }
  assert {
    condition = (
      yandex_lockbox_secret_iam_member.monitoring[0].secret_id == var.monitoring_secret_id &&
      yandex_lockbox_secret_iam_member.monitoring[0].role == "lockbox.payloadViewer" &&
      !one(yandex_compute_instance.monitoring[0].secondary_disk).auto_delete &&
      strcontains(output.monitoring_tunnel, "8325") &&
      length(local.app_hosts) == 2 &&
      yamldecode(local.monitor_files["prometheus/prometheus.yml"]).scrape_configs[0].static_configs[0].labels.deployment == "cloud" &&
      alltrue([for index in [1, 2, 4] :
        toset([for target in yamldecode(local.monitor_files["prometheus/prometheus.yml"]).scrape_configs[index].static_configs :
          target.labels.replica if can(target.labels.replica)
        ]) == toset(["task-manager-app-1", "task-manager-app-2"])
      ]) &&
      yandex_compute_disk.monitoring[0].size == 10 &&
      yandex_compute_instance.monitoring[0].resources[0].memory == 2 &&
      strcontains(local.monitor_files["prometheus/prometheus.yml"], "${output.alb_public_address}/") &&
      alltrue([for host in ["task-manager-app-1.ru-central1.internal", "task-manager-app-2.ru-central1.internal"] :
        strcontains(local.monitor_files["prometheus/prometheus.yml"], "${host}:9100") &&
        strcontains(local.monitor_files["prometheus/prometheus.yml"], "${host}:9101") &&
        strcontains(local.monitor_files["prometheus/prometheus.yml"], "${host}:9101/health")
      ])
    )
    error_message = "Check Lockbox access, data disk lifetime, tunnel and real scrape targets."
  }
  assert {
    condition = (
      contains(yamldecode(local.cloud_init).packages, "prometheus-node-exporter") &&
      strcontains(local.cloud_init, "location = /metrics") &&
      length(yamldecode(local.monitoring_init).write_files) == length(local.monitor_files) + 1 &&
      !contains(keys(local.monitor_files), ".env") &&
      strcontains(one(yamldecode(local.monitoring_init).runcmd), "mountpoint -q") &&
      strcontains(local.monitoring_init, "cloud/start.py ${var.monitoring_secret_id} mailpit")
    )
    error_message = "Verify both rendered bootstraps and Mailpit by default."
  }
}

run "unchanged" {
  command = plan
  assert {
    condition     = output.monitoring_vm_id == run.enabled.monitoring_vm_id
    error_message = "No replacement should be scheduled on identical inputs."
  }
}

run "change_delivery" {
  command = apply
  variables { monitoring_gmail = true }
  assert {
    condition = (
      output.monitoring_disk_id == run.enabled.monitoring_disk_id &&
      output.monitoring_vm_id != run.enabled.monitoring_vm_id &&
      output.backend_group_id == run.enabled.backend_group_id &&
      !strcontains(output.monitoring_tunnel, "8325") &&
      strcontains(local.monitoring_init, "cloud/start.py ${var.monitoring_secret_id} gmail")
    )
    error_message = "Delivery changes must replace only the monitoring VM and keep its data disk."
  }
}

run "backend_ssd" {
  command = plan
  variables { backend_disk_type = "network-ssd" }
  assert {
    condition = (
      yandex_compute_instance_group.backend.instance_template[0].boot_disk[0].initialize_params[0].type == "network-ssd" &&
      yandex_compute_instance.monitoring[0].boot_disk[0].initialize_params[0].type == "network-hdd" &&
      yandex_compute_disk.monitoring[0].type == "network-hdd"
    )
    error_message = "The backend disk choice must preserve the monitoring HDDs."
  }
}

run "reject_unknown_disk" {
  command = plan
  variables { backend_disk_type = "unknown" }
  expect_failures = [var.backend_disk_type]
}
