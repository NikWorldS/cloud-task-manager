output "vm_id" {
  description = "Compute instance ID for deployment checks."
  value       = yandex_compute_instance.task_manager.id
}

output "alb_public_address" {
  description = "Application URL (HTTP)."
  value       = "http://${yandex_alb_load_balancer.task_manager.listener[0].endpoint[0].address[0].external_ipv4_address[0].address}"
}

output "static_bucket_endpoint" {
  description = "Absolute public Object Storage base URL."
  value       = "https://storage.yandexcloud.net/${yandex_storage_bucket.static.bucket}"
}

output "ydb_database" {
  description = "YDB database path."
  value       = yandex_ydb_database_serverless.tasks.database_path
}
