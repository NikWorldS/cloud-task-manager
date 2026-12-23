variable "cloud_id" {
  type        = string
  description = "Yandex Cloud cloud ID."

  validation {
    condition     = can(regex("^[a-z0-9]{20}$", var.cloud_id))
    error_message = "Enter a 20-character Yandex Cloud ID."
  }
}

variable "folder_id" {
  type        = string
  description = "Yandex Cloud folder ID."

  validation {
    condition     = can(regex("^[a-z0-9]{20}$", var.folder_id))
    error_message = "Enter a 20-character Yandex folder ID."
  }
}

variable "zone" {
  type        = string
  default     = "ru-central1-a"
  description = "Primary availability zone."

  validation {
    condition     = can(regex("^[a-z]+-[a-z]+[0-9]+-[a-z]$", var.zone))
    error_message = "Use a zone name such as ru-central1-a."
  }
}

variable "subnet_cidr" {
  type    = string
  default = "10.20.10.0/24"

  validation {
    condition     = try(cidrsubnet(var.subnet_cidr, 0, 0) == var.subnet_cidr && can(cidrnetmask(var.subnet_cidr)) && tonumber(split("/", var.subnet_cidr)[1]) >= 16 && tonumber(split("/", var.subnet_cidr)[1]) <= 28, false)
    error_message = "Use an IPv4 network address with a prefix from /16 to /28."
  }
}

variable "bucket_name" {
  type        = string
  description = "Globally unique public static-assets bucket name."

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.bucket_name)) && !can(regex("[.][.]|[.]-|-[.]|^[0-9]+[.][0-9]+[.][0-9]+[.][0-9]+$", var.bucket_name))
    error_message = "Use a 3-63 character bucket name with lowercase letters, digits, dots or hyphens. Avoid IP addresses and adjacent separators involving a dot."
  }
}

variable "static_cdn_domain" {
  type        = string
  default     = ""
  description = "Optional absolute CDN/domain base URL, including https://. Empty uses https://storage.yandexcloud.net/<bucket>."

  validation {
    condition     = var.static_cdn_domain == "" || can(regex("^https://[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?(/[a-zA-Z0-9._/-]*)?$", var.static_cdn_domain))
    error_message = "static_cdn_domain must be empty or an absolute HTTPS URL."
  }
}

variable "ssh_public_key" {
  type        = string
  default     = ""
  description = "Optional OpenSSH public key for the default Ubuntu user. Empty disables SSH ingress."

  validation {
    condition     = var.ssh_public_key == "" || can(regex("^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) [A-Za-z0-9+/]+={0,2}( [^\\r\\n]*)?$", trimspace(var.ssh_public_key)))
    error_message = "Supply a single OpenSSH public key, never a private key."
  }
}

variable "ssh_admin_cidr" {
  type        = string
  default     = null
  description = "Optional trusted IPv4 /32 for SSH in addition to the project subnet."

  validation {
    condition     = var.ssh_admin_cidr == null || try(can(cidrnetmask(var.ssh_admin_cidr)) && endswith(var.ssh_admin_cidr, "/32"), false)
    error_message = "Use a single trusted IPv4 address with /32."
  }
}

variable "ydb_deletion_protection" {
  type        = bool
  default     = true
  description = "Disable and apply separately before an intentional database deletion."
}

variable "vm_image_family" {
  type    = string
  default = "ubuntu-2204-lts"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]*[a-z0-9]$", var.vm_image_family))
    error_message = "Enter an image family such as ubuntu-2204-lts."
  }
}

variable "secondary_zone" {
  type        = string
  default     = "ru-central1-d"
  description = "Secondary availability zone."

  validation {
    condition     = can(regex("^[a-z]+-[a-z]+[0-9]+-[a-z]$", var.secondary_zone))
    error_message = "Use a zone name such as ru-central1-d."
  }
}

variable "secondary_subnet_cidr" {
  type    = string
  default = "10.20.11.0/24"

  validation {
    condition     = try(cidrsubnet(var.secondary_subnet_cidr, 0, 0) == var.secondary_subnet_cidr && can(cidrnetmask(var.secondary_subnet_cidr)) && tonumber(split("/", var.secondary_subnet_cidr)[1]) >= 16 && tonumber(split("/", var.secondary_subnet_cidr)[1]) <= 28, false)
    error_message = "Use an IPv4 network address with a prefix from /16 to /28."
  }
}

variable "backend_disk_type" {
  type        = string
  default     = "network-hdd"
  description = "Boot disk type shared by both backend replicas."

  validation {
    condition     = contains(["network-hdd", "network-ssd"], var.backend_disk_type)
    error_message = "Choose network-hdd or network-ssd for the backend group."
  }
}
