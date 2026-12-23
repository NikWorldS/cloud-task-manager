resource "yandex_vpc_network" "task_manager" {
  name      = "task-manager-network"
  folder_id = var.folder_id
}

resource "yandex_vpc_subnet" "task_manager" {
  name           = "task-manager-subnet"
  folder_id      = var.folder_id
  v4_cidr_blocks = [var.subnet_cidr]
  zone           = var.zone
  network_id     = yandex_vpc_network.task_manager.id
}

resource "yandex_vpc_subnet" "secondary" {
  name           = "task-manager-secondary"
  folder_id      = var.folder_id
  v4_cidr_blocks = [var.secondary_subnet_cidr]
  zone           = var.secondary_zone
  network_id     = yandex_vpc_network.task_manager.id

  lifecycle {
    precondition {
      condition     = var.zone != var.secondary_zone
      error_message = "Choose two distinct zones."
    }
    precondition {
      condition = try(alltrue([for cidr in [var.subnet_cidr, var.secondary_subnet_cidr] :
        cidrhost("${split("/", var.subnet_cidr)[0]}/${split("/", cidr)[1]}", 0) !=
        cidrhost("${split("/", var.secondary_subnet_cidr)[0]}/${split("/", cidr)[1]}", 0)
      ]), false)
      error_message = "Use two non-overlapping IPv4 subnets."
    }
  }
}

resource "yandex_vpc_security_group" "alb" {
  name       = "task-manager-alb-sg"
  folder_id  = var.folder_id
  network_id = yandex_vpc_network.task_manager.id

  ingress {
    protocol          = "TCP"
    port              = 30080
    predefined_target = "loadbalancer_healthchecks"
    description       = "Allow Yandex ALB platform health checks."
  }

  ingress {
    protocol       = "TCP"
    port           = 80
    v4_cidr_blocks = ["0.0.0.0/0"]
    description    = "Public HTTP ingress for the application load balancer."
  }

  egress {
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
    description    = "ALB return traffic and control-plane communication."
  }
}

resource "yandex_vpc_security_group" "vm" {
  name       = "task-manager-vm-sg"
  folder_id  = var.folder_id
  network_id = yandex_vpc_network.task_manager.id

  ingress {
    protocol          = "TCP"
    port              = 8080
    security_group_id = yandex_vpc_security_group.alb.id
    description       = "Accept application traffic only from the ALB security group."
  }

  ingress {
    protocol          = "TCP"
    port              = 8080
    predefined_target = "loadbalancer_healthchecks"
    description       = "Instance Group liveness probes."
  }

  dynamic "ingress" {
    for_each = local.monitor ? [9100, 9101] : []
    content {
      protocol          = "TCP"
      port              = ingress.value
      security_group_id = yandex_vpc_security_group.monitoring[0].id
      description       = "Private scrape access from the monitoring VM."
    }
  }

  dynamic "ingress" {
    for_each = var.ssh_public_key == "" ? [] : [true]
    content {
      protocol       = "TCP"
      port           = 22
      v4_cidr_blocks = compact([var.subnet_cidr, var.ssh_admin_cidr])
      description    = "SSH from the project subnet and optional administrator IP."
    }
  }

  egress {
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
    description    = "Allow package download and YDB/metadata/API access."
  }
}

resource "yandex_vpc_security_group" "monitoring" {
  count      = local.monitor ? 1 : 0
  name       = "task-manager-monitoring-sg"
  folder_id  = var.folder_id
  network_id = yandex_vpc_network.task_manager.id

  dynamic "ingress" {
    for_each = var.ssh_admin_cidr == null ? [] : [var.ssh_admin_cidr]
    content {
      protocol       = "TCP"
      port           = 22
      v4_cidr_blocks = [ingress.value]
      description    = "Administrator SSH tunnel only."
    }
  }

  egress {
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
    description    = "Fetch images, secrets and metrics, probe ALB and send SMTP."
  }
}
