output "backend_group_id" {
  description = "Compute instance group ID for deployment checks."
  value       = yandex_compute_instance_group.backend.id
}

output "alb_public_address" {
  description = "Application URL (HTTP)."
  value       = local.alb_url
}

output "static_bucket_endpoint" {
  description = "Absolute public Object Storage base URL."
  value       = "https://storage.yandexcloud.net/${yandex_storage_bucket.static.bucket}"
}

output "ydb_database" {
  description = "YDB database path."
  value       = yandex_ydb_database_serverless.tasks.database_path
}

output "monitoring_disk_id" {
  description = "Persistent monitoring data disk. Snapshot before teardown."
  value       = one(yandex_compute_disk.monitoring[*].id)
}

output "monitoring_vm_id" {
  value = one(yandex_compute_instance.monitoring[*].id)
}

output "monitoring_tunnel" {
  description = "SSH tunnel to Grafana and optionally Mailpit. Use the matching private key."
  value       = local.monitor ? "ssh -N -L 127.0.0.1:3300:127.0.0.1:3000 ${var.monitoring_gmail ? "" : "-L 127.0.0.1:8325:127.0.0.1:8025 "}ubuntu@${yandex_compute_instance.monitoring[0].network_interface[0].nat_ip_address}" : null
}
