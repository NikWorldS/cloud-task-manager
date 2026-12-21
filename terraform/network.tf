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
    protocol       = "TCP"
    port           = 22
    v4_cidr_blocks = ["10.20.10.0/24"]
    description    = "Optional SSH restricted to the VPC subnet."
  }

  egress {
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
    description    = "Allow package download and YDB/metadata/API access."
  }
}
