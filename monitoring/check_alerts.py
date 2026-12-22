"""Verify the provisioned local Grafana stack without sending a notification."""
import base64
import getpass
import json
import os
from pathlib import Path
from urllib.request import Request

from check import http, query


def verify(password):
    token = base64.b64encode(f"admin:{password}".encode()).decode()

    def grafana(path):
        request = Request("http://127.0.0.1:3000/api/" + path,
                          headers={"Authorization": "Basic " + token})
        with http.open(request, timeout=8) as response:
            return json.load(response)

    dashboard = grafana("dashboards/uid/task-manager")["dashboard"]
    expected = json.loads(Path(__file__).with_name("grafana").joinpath(
        "dashboards/task-manager.json").read_text(encoding="utf8"))
    if {p["id"] for p in dashboard["panels"]} != {p["id"] for p in expected["panels"]}:
        raise SystemExit("Dashboard panels differ from the provisioned version")
    for panel in dashboard["panels"]:
        for target in panel["targets"]:
            query(target["expr"])
    if grafana("datasources/uid/prometheus/health")["status"] != "OK":
        raise SystemExit("Grafana cannot reach Prometheus")

    expected_rules = {"tm-api", "tm-web", "tm-db", "tm-up", "tm-errors", "tm-p95", "tm-cpu", "tm-ram", "tm-partial", "tm-down"}
    rules = grafana("v1/provisioning/alert-rules")
    names = {r["title"] for r in rules if r["uid"] in expected_rules}
    if len(names) != len(expected_rules):
        raise SystemExit("Missing alert rules")
    groups = grafana("prometheus/grafana/api/v1/rules")["data"]["groups"]
    healthy = {r["name"] for group in groups for r in group["rules"] if r["health"] == "ok"}
    if names - healthy:
        raise SystemExit(f"Waiting for successful evaluations: {sorted(names - healthy)}")
    if not any(c["uid"] == "tm-email" and c["type"] == "email" and not c.get("disableResolveMessage")
               for c in grafana("v1/provisioning/contact-points")):
        raise SystemExit("Email contact point or recovery notifications missing")
    if grafana("v1/provisioning/policies")["receiver"] != "task-manager-email":
        raise SystemExit("Unexpected default notification receiver")
    print(f"Verified {len(dashboard['panels'])} panels, {len(names)} rules and email routing.")


if __name__ == "__main__":
    verify(os.getenv("GRAFANA_ADMIN_PASSWORD") or getpass.getpass("Local Grafana admin password: "))
