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

variables {
  cloud_id    = "b1g00000000000000000"
  folder_id   = "b1g00000000000000001"
  bucket_name = "task-manager-test"
}

run "bootstrap" {
  command = apply

  assert {
    condition     = strcontains(local.cloud_init, "YDB_ENDPOINT=grpcs://ydb.example.test:2135") && strcontains(local.cloud_init, "YDB_DATABASE=/ru-central1/test/tasks")
    error_message = "The VM needs a TLS endpoint and a separate database path."
  }
  assert {
    condition = alltrue([for path in ["backend/app.py", "backend/routes/tasks.py", "backend/requirements.txt", "frontend/index.html"] :
      strcontains(local.cloud_init, "/opt/task-manager/${path}")
    ]) && !strcontains(local.cloud_init, "/backend/tests/")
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
    condition     = yandex_compute_instance.task_manager.id == run.bootstrap.vm_id
    error_message = "Identical inputs should preserve the VM."
  }
}

run "changed_bootstrap" {
  command = plan
  variables {
    static_cdn_domain = "https://cdn.example.test/"
  }
  assert {
    condition     = terraform_data.bootstrap.triggers_replace == sha256(local.cloud_init) && strcontains(local.cloud_init, "STATIC_BASE_URL=https://cdn.example.test")
    error_message = "The bootstrap digest must reflect the new static URL."
  }
}

run "redeploy" {
  command = apply
  variables {
    static_cdn_domain = "https://cdn.example.test/"
  }
  assert {
    condition     = output.vm_id != run.bootstrap.vm_id && output.ydb_database == run.bootstrap.ydb_database
    error_message = "Changing cloud-init should replace the VM and preserve the database path."
  }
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
