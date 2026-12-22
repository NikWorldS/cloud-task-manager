# Развёртывание в новом каталоге

1. Выберите профиль YC, проверьте каталог и права выдавать роли из [compute.tf](../terraform/compute.tf). Проверьте квоты обеих зон и доступный бюджет. Для полного стенда нужны три ВМ, сеть, две подсети, три группы безопасности, три сервисных аккаунта, ALB, Instance Group, YDB и бакет. Учитывайте также диски и публичные адреса.
2. Установите Terraform и YC CLI. На стенде использовались Terraform 1.12.2 и провайдер Yandex 0.268.0. Запускайте Terraform из единственного корня `terraform/`. Для проверки нового каталога начните с [предварительного плана](../README.md#preview-a-fresh-deployment). Не копируйте состояние действующего стенда.
3. Скопируйте [пример](../terraform/terraform.tfvars.example) в terraform.tfvars. Укажите cloud_id, folder_id и уникальный bucket_name. Если меняете зоны, задайте обе. Для испытанного варианта выберите основную зону ru-central1-d, вторую ru-central1-a и backend_disk_type = "network-ssd". Проверьте свободные квоты заново.
4. Для полного стенда подготовьте публичный ключ SSH, доверенный IP /32 и [секрет Lockbox](../monitoring/cloud/README.md). В terraform.tfvars запишите только публичный ключ, CIDR и ID секрета. Без monitoring_secret_id ВМ мониторинга не создаётся. Для Gmail дополнительно включите monitoring_gmail после заполнения полей секрета. При первом запуске возможны письма до готовности реплик.
5. Выполните [команды авторизации и планирования](../README.md#deploy-from-the-single-terraform-root). Cloud-init упаковывает Python и HTML из рабочей копии, Terraform загружает пять объектов с MIME-типами. Проверьте выбранный каталог и операции удаления. После согласования выполните terraform apply и проверьте результаты.

```powershell
$base = terraform output -raw alb_public_address
curl.exe -fsS "$base/health"
yc compute instance-group list-instances --id (terraform output -raw backend_group_id)
terraform output -raw monitoring_tunnel
terraform plan -detailed-exitcode
```

Ожидаются database=ready, две RUNNING_ACTUAL и код последнего плана 0. Код 2 означает запланированные изменения, 1 означает ошибку. При частичном развёртывании сохраните state, устраните причину и повторите план. После обновления шаблонов проверьте [порядок обновления ВМ](../README.md#backend-rollout).

## После защиты

Сохраните результаты, выгрузите нужные данные YDB и сделайте снимок диска мониторинга. Для удаления защищённой БД сначала измените ydb_deletion_protection на false, проверьте и отдельно примените это изменение. Затем проверьте terraform plan -destroy. Только при подтверждённом решении удалить весь стенд выполните terraform destroy. Секрет Lockbox остаётся отдельным, отзовите ненужный пароль приложения. Не публикуйте state, сохранённые планы, .env и ключи.
