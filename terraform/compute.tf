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
      relpath => filebase64("${path.module}/../backend/${relpath}")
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

# Cloud-init runs at first boot. Replace the VM only when its rendered payload changes.
resource "terraform_data" "bootstrap" {
  triggers_replace = sha256(local.cloud_init)
}

resource "yandex_compute_instance" "task_manager" {
  lifecycle {
    replace_triggered_by = [terraform_data.bootstrap]
  }

  name        = "task-manager-vm"
  platform_id = "standard-v3"
  zone        = var.zone
  folder_id   = var.folder_id

  resources {
    cores  = 2
    memory = 2
  }

  boot_disk {
    initialize_params {
      image_id = data.yandex_compute_image.ubuntu.id
      size     = 20
      type     = "network-hdd"
    }
  }

  network_interface {
    subnet_id          = yandex_vpc_subnet.task_manager.id
    nat                = true
    security_group_ids = [yandex_vpc_security_group.vm.id]
  }

  service_account_id = yandex_iam_service_account.vm.id
  metadata = {
    user-data = local.cloud_init
  }

  depends_on = [
    yandex_ydb_database_iam_member.vm_ydb_editor,
    yandex_ydb_database_serverless.tasks,
  ]
}
