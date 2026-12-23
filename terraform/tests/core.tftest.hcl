# The mock provider never makes requests to Yandex Cloud.
mock_provider "yandex" {
  mock_data "yandex_compute_image" {
    defaults = { id = "fixed-image" }
  }

  mock_resource "yandex_ydb_database_serverless" {
    defaults = {
      ydb_api_endpoint = "ydb.example.test:2135"
      database_path    = "/ru-central1/test/tasks"
    }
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
  ssh_public_key          = ""
  ssh_admin_cidr          = null
  monitoring_secret_id    = null
  cloud_id                = "b1g00000000000000000"
  folder_id               = "b1g00000000000000001"
  bucket_name             = "task-manager-test"
}

run "bootstrap" {
  assert {
    condition     = yandex_storage_bucket.static.folder_id == var.folder_id
    error_message = "Create the static bucket in the configured folder."
  }
  command = apply
  assert {
    condition = (
      yandex_compute_instance_group.backend.scale_policy[0].fixed_scale[0].size == 2 &&
      toset(yandex_compute_instance_group.backend.allocation_policy[0].zones) == toset(["ru-central1-a", "ru-central1-d"]) &&
      toset(yandex_compute_instance_group.backend.instance_template[0].network_interface[0].subnet_ids) == toset([yandex_vpc_subnet.task_manager.id, yandex_vpc_subnet.secondary.id]) &&
      toset([for location in yandex_alb_load_balancer.task_manager.allocation_policy[0].location : location.zone_id]) == toset(local.zones) &&
      yandex_compute_instance_group.backend.deploy_policy[0].max_unavailable == 1 &&
      yandex_compute_instance_group.backend.deploy_policy[0].max_expansion == 0
    )
    error_message = "Use both zones and update one of two replicas at a time."
  }
  assert {
    condition = (
      yandex_compute_instance_group.backend.health_check[0].http_options[0].path == "/live" &&
      yandex_compute_instance_group.backend.application_load_balancer[0].ignore_health_checks &&
      one(yandex_alb_backend_group.task_manager.http_backend).healthcheck[0].http_healthcheck[0].path == "/health" &&
      one(one(yandex_alb_backend_group.task_manager.http_backend).target_group_ids) == yandex_compute_instance_group.backend.application_load_balancer[0].target_group_id &&
      anytrue([for r in yandex_vpc_security_group.vm.ingress : r.port == 8080 && r.predefined_target == "loadbalancer_healthchecks"])
    )
    error_message = "Use group liveness for recovery and ALB readiness only for routing."
  }
  assert {
    condition = (
      yandex_compute_instance_group.backend.service_account_id == yandex_iam_service_account.group.id &&
      yandex_compute_instance_group.backend.instance_template[0].service_account_id == yandex_iam_service_account.vm.id &&
      yandex_iam_service_account_iam_member.attach_app.service_account_id == yandex_iam_service_account.vm.id &&
      yandex_compute_instance_group.backend.instance_template[0].resources[0].core_fraction == 50 &&
      yandex_compute_instance_group.backend.instance_template[0].boot_disk[0].initialize_params[0].size == 10
    )
    error_message = "Keep management access separate from the application and respect the disk budget."
  }

  assert {
    condition = (
      alltrue([for rule in yandex_vpc_security_group.vm.ingress : rule.port != 22]) &&
      !can(yamldecode(local.cloud_init).ssh_authorized_keys) &&
      yamldecode(local.cloud_init).ssh_pwauth == false
    )
    error_message = "SSH must be closed by default."
  }
  assert {
    condition = (
      yandex_ydb_database_serverless.tasks.deletion_protection &&
      yandex_ydb_database_iam_member.vm_ydb_editor.database_id == yandex_ydb_database_serverless.tasks.id &&
      yandex_ydb_database_iam_member.vm_ydb_editor.member == "serviceAccount:${yandex_iam_service_account.vm.id}"
    )
    error_message = "Protect the database and scope the VM role to it."
  }
  assert {
    condition = (
      startswith(one(yamldecode(local.cloud_init).runcmd), "set -eu") &&
      strcontains(one(yamldecode(local.cloud_init).runcmd), "pip check") &&
      anytrue([for f in yamldecode(local.cloud_init).write_files :
        f.path == "/etc/systemd/system/task-manager.service" && strcontains(f.content, "User=task-manager")
      ])
    )
    error_message = "Fail fast on installation errors and run the service without root."
  }

  assert {
    condition     = strcontains(local.cloud_init, "YDB_ENDPOINT=grpcs://ydb.example.test:2135") && strcontains(local.cloud_init, "YDB_DATABASE=/ru-central1/test/tasks")
    error_message = "The VM needs a TLS endpoint and a separate database path."
  }
  assert {
    condition = (alltrue([for path in ["backend/app.py", "backend/routes/tasks.py", "backend/requirements.txt", "frontend/index.html"] :
      strcontains(local.cloud_init, "/opt/task-manager/${path}")
      ]) && !strcontains(local.cloud_init, "/backend/tests/") &&
      length(local.cloud_init) < 32000 &&
    alltrue([for f in yamldecode(local.cloud_init).write_files : f.encoding == "gzip+base64" if endswith(f.path, ".py")]))
    error_message = "Check bootstrap files and test exclusion."
  }
  assert {
    condition = alltrue([for asset in concat(
      [yandex_storage_object.css, yandex_storage_object.js, yandex_storage_object.image],
      values(yandex_storage_object.js_dependencies)
    ) : asset.source_hash == filemd5(asset.source)])
    error_message = "Every published asset must track its contents."
  }
}

run "unchanged" {
  command = plan
  assert {
    condition     = yandex_compute_instance_group.backend.id == run.bootstrap.backend_group_id
    error_message = "Identical inputs should preserve the group."
  }
}

run "changed_bootstrap" {
  command = plan
  variables {
    static_cdn_domain = "https://cdn.example.test/"
  }
  assert {
    condition     = yandex_compute_instance_group.backend.instance_template[0].metadata["user-data"] == local.cloud_init && strcontains(local.cloud_init, "STATIC_BASE_URL=https://cdn.example.test")
    error_message = "The group template must reflect the new static URL."
  }
}

run "redeploy" {
  command = apply
  variables {
    static_cdn_domain = "https://cdn.example.test/"
  }
  assert {
    condition     = output.backend_group_id == run.bootstrap.backend_group_id && output.ydb_database == run.bootstrap.ydb_database
    error_message = "Changing cloud-init must preserve the group and the database path."
  }
}

run "ssh_access" {
  command = apply
  variables {
    subnet_cidr    = "10.24.0.0/24"
    ssh_admin_cidr = "203.0.113.10/32"
    ssh_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA test"
  }
  assert {
    condition = (
      one(yamldecode(local.cloud_init).ssh_authorized_keys) == var.ssh_public_key &&
      toset(one([for rule in yandex_vpc_security_group.vm.ingress : rule.v4_cidr_blocks if rule.port == 22])) == toset([var.subnet_cidr, var.ssh_admin_cidr])
    )
    error_message = "SSH must use the configured key, subnet and trusted IP."
  }
}

run "reject_open_ssh" {
  command = plan
  variables {
    ssh_public_key = "invalid"
    ssh_admin_cidr = "0.0.0.0/0"
  }
  expect_failures = [var.ssh_public_key, var.ssh_admin_cidr]
}

run "reject_bad_inputs" {
  command = plan
  variables {
    cloud_id          = "replace-me"
    folder_id         = ""
    bucket_name       = "Bad bucket"
    subnet_cidr       = "10.20.10.1/24"
    zone              = "wrong"
    static_cdn_domain = "https://"
    vm_image_family   = ""
  }
  expect_failures = [var.cloud_id, var.folder_id, var.bucket_name, var.subnet_cidr, var.zone, var.static_cdn_domain, var.vm_image_family]
}

run "reject_duplicate_zones" {
  command = plan
  variables { secondary_zone = "ru-central1-a" }
  expect_failures = [yandex_vpc_subnet.secondary]
}

run "reject_overlapping_subnets" {
  command = plan
  variables { secondary_subnet_cidr = "10.20.10.128/25" }
  expect_failures = [yandex_vpc_subnet.secondary]
}
