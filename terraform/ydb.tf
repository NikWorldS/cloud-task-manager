resource "yandex_ydb_database_serverless" "tasks" {
  name      = "task-manager-ydb"
  folder_id = var.folder_id
}
