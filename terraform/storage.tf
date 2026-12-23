resource "yandex_storage_bucket" "static" {
  bucket    = var.bucket_name
  folder_id = var.folder_id

  anonymous_access_flags {
    read        = true
    list        = false
    config_read = false
  }
}

resource "yandex_storage_object" "css" {
  bucket       = yandex_storage_bucket.static.bucket
  key          = "css/app.css"
  source       = "${path.module}/../frontend/css/app.css"
  source_hash  = filemd5("${path.module}/../frontend/css/app.css")
  content_type = "text/css"
  acl          = "public-read"
}

resource "yandex_storage_object" "js" {
  bucket       = yandex_storage_bucket.static.bucket
  key          = "js/app.js"
  source       = "${path.module}/../frontend/js/app.js"
  source_hash  = filemd5("${path.module}/../frontend/js/app.js")
  content_type = "application/javascript"
  acl          = "public-read"
}

resource "yandex_storage_object" "js_dependencies" {
  for_each     = toset(["api.js", "tasks.js"])
  bucket       = yandex_storage_bucket.static.bucket
  key          = "js/${each.value}"
  source       = "${path.module}/../frontend/js/${each.value}"
  source_hash  = filemd5("${path.module}/../frontend/js/${each.value}")
  content_type = "application/javascript"
  acl          = "public-read"
}

resource "yandex_storage_object" "image" {
  bucket       = yandex_storage_bucket.static.bucket
  key          = "images/cloud.svg"
  source       = "${path.module}/../frontend/images/cloud.svg"
  source_hash  = filemd5("${path.module}/../frontend/images/cloud.svg")
  content_type = "image/svg+xml"
  acl          = "public-read"
}
