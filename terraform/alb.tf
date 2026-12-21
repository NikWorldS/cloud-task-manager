resource "yandex_alb_target_group" "task_manager" {
  name      = "task-manager-targets"
  folder_id = var.folder_id

  target {
    subnet_id  = yandex_vpc_subnet.task_manager.id
    ip_address = yandex_compute_instance.task_manager.network_interface[0].ip_address
  }
}

resource "yandex_alb_backend_group" "task_manager" {
  name      = "task-manager-backends"
  folder_id = var.folder_id

  http_backend {
    name             = "task-manager-http"
    port             = 8080
    target_group_ids = [yandex_alb_target_group.task_manager.id]

    healthcheck {
      healthcheck_port    = 8080
      timeout             = "5s"
      interval            = "10s"
      healthy_threshold   = 2
      unhealthy_threshold = 3

      http_healthcheck {
        path = "/health"
      }
    }
  }
}

resource "yandex_alb_http_router" "task_manager" {
  name      = "task-manager-router"
  folder_id = var.folder_id
}

resource "yandex_alb_virtual_host" "task_manager" {
  name           = "task-manager-host"
  http_router_id = yandex_alb_http_router.task_manager.id

  route {
    name = "task-manager-route"
    http_route {
      http_route_action {
        backend_group_id = yandex_alb_backend_group.task_manager.id
        timeout          = "10s"
      }
    }
  }
}

resource "yandex_alb_load_balancer" "task_manager" {
  name       = "task-manager-alb"
  folder_id  = var.folder_id
  network_id = yandex_vpc_network.task_manager.id

  allocation_policy {
    location {
      zone_id   = var.zone
      subnet_id = yandex_vpc_subnet.task_manager.id
    }
  }

  security_group_ids = [yandex_vpc_security_group.alb.id]

  listener {
    name = "http"
    endpoint {
      address {
        external_ipv4_address {}
      }
      ports = [80]
    }
    http {
      handler {
        http_router_id = yandex_alb_http_router.task_manager.id
      }
    }
  }
}
