data "yandex_compute_image" "ubuntu" {
  family = var.vm_image_family
}

resource "yandex_iam_service_account" "vm" {
  name        = "task-manager-vm"
  folder_id   = var.folder_id
  description = "VM identity for YDB task persistence."
}

resource "yandex_ydb_database_iam_member" "vm_ydb_editor" {
  database_id = yandex_ydb_database_serverless.tasks.id
  role        = "ydb.editor"
  member      = "serviceAccount:${yandex_iam_service_account.vm.id}"
}

locals {
  static_base_url = var.static_cdn_domain != "" ? trimsuffix(var.static_cdn_domain, "/") : "https://storage.yandexcloud.net/${yandex_storage_bucket.static.bucket}"
  cloud_init = templatefile("${path.module}/cloud-init.yaml", {
    monitoring     = local.monitor
    ydb_endpoint   = "grpcs://${yandex_ydb_database_serverless.tasks.ydb_api_endpoint}"
    ydb_database   = yandex_ydb_database_serverless.tasks.database_path
    ssh_public_key = trimspace(var.ssh_public_key)
    static_base    = local.static_base_url
    backend_sources = {
      for relpath in fileset("${path.module}/../backend", "**/*.py") :
      relpath => base64gzip(replace(file("${path.module}/../backend/${relpath}"), "\r\n", "\n"))
      if !startswith(relpath, "tests/")
    }
    requirements_source = file("${path.module}/../backend/requirements.txt")
    index_source = replace(
      file("${path.module}/../frontend/index.html"),
      "__STATIC_BASE_URL__",
      local.static_base_url,
    )
  })
}

resource "yandex_iam_service_account" "group" {
  folder_id = var.folder_id
  name      = "task-manager-group"
}

resource "yandex_resourcemanager_folder_iam_member" "group" {
  for_each  = toset(["compute.editor", "alb.editor", "vpc.publicAdmin", "vpc.user"])
  folder_id = var.folder_id
  role      = each.key
  member    = "serviceAccount:${yandex_iam_service_account.group.id}"
}

resource "yandex_iam_service_account_iam_member" "attach_app" {
  service_account_id = yandex_iam_service_account.vm.id
  role               = "iam.serviceAccounts.user"
  member             = "serviceAccount:${yandex_iam_service_account.group.id}"
}

locals {
  replicas    = 2
  host_prefix = "task-manager-app"
  zones       = [var.zone, var.secondary_zone]
}

resource "yandex_compute_instance_group" "backend" {
  name                         = "task-manager-backend"
  folder_id                    = var.folder_id
  service_account_id           = yandex_iam_service_account.group.id
  max_checking_health_duration = 600

  instance_template {
    name               = "${local.host_prefix}-{instance.index}"
    hostname           = "${local.host_prefix}-{instance.index}"
    platform_id        = "standard-v3"
    service_account_id = yandex_iam_service_account.vm.id
    metadata           = { user-data = local.cloud_init }

    resources {
      cores         = 2
      core_fraction = 50
      memory        = 2
    }
    boot_disk {
      initialize_params {
        image_id = data.yandex_compute_image.ubuntu.id
        size     = 10
        type     = var.backend_disk_type
      }
    }
    network_interface {
      network_id         = yandex_vpc_network.task_manager.id
      subnet_ids         = [yandex_vpc_subnet.task_manager.id, yandex_vpc_subnet.secondary.id]
      nat                = true
      security_group_ids = [yandex_vpc_security_group.vm.id]
    }
  }

  scale_policy {
    fixed_scale { size = local.replicas }
  }
  allocation_policy { zones = local.zones }
  deploy_policy {
    max_unavailable  = 1
    max_expansion    = 0
    max_creating     = 1
    max_deleting     = 1
    startup_duration = 60
  }

  health_check {
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
    http_options {
      port = 8080
      path = "/live"
    }
  }

  application_load_balancer {
    target_group_name = "task-manager-backend-targets"
    # Only /live should trigger recovery. ALB checks /health for routing.
    ignore_health_checks = true
  }

  depends_on = [
    yandex_resourcemanager_folder_iam_member.group,
    yandex_iam_service_account_iam_member.attach_app,
    yandex_ydb_database_iam_member.vm_ydb_editor,
  ]
}
