variable "cloud_id" {
  type        = string
  description = "Yandex Cloud cloud ID."
}

variable "folder_id" {
  type        = string
  description = "Yandex Cloud folder ID."
}

variable "iam_token" {
  type        = string
  sensitive   = true
  default     = null
  description = "Optional short-lived IAM/OAuth token; use environment-based provider auth when possible."
}

variable "zone" {
  type        = string
  default     = "ru-central1-a"
  description = "Primary availability zone."
}

variable "subnet_cidr" {
  type    = string
  default = "10.20.10.0/24"
}

variable "bucket_name" {
  type        = string
  description = "Globally unique public static-assets bucket name."
}

variable "static_cdn_domain" {
  type        = string
  default     = ""
  description = "Optional absolute CDN/domain base URL, including https://. Empty uses https://storage.yandexcloud.net/<bucket>."

  validation {
    condition     = var.static_cdn_domain == "" || can(regex("^https://", var.static_cdn_domain))
    error_message = "static_cdn_domain must be empty or an absolute HTTPS URL."
  }
}

variable "instance_subnet_id" {
  type        = string
  default     = ""
  description = "Reserved for future multi-subnet plans; currently the generated subnet is used."
}

variable "ssh_public_key" {
  type        = string
  default     = ""
  description = "Optional public SSH key. If empty, SSH is still blocked by security policy."
}

variable "vm_image_family" {
  type    = string
  default = "ubuntu-2204-lts"
}

