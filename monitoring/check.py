"""Smoke test for the running local Compose stack. Uses only Python's standard library."""
import argparse
import json
import smtplib
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

http = build_opener(ProxyHandler({}))


def get(port, path):
    with http.open(f"http://127.0.0.1:{port}{path}", timeout=4) as response:
        return response.read()


def query(expr):
    data = json.loads(get(9090, "/api/v1/query?" + urlencode({"query": expr})))
    return data["data"]["result"]


def verify(require_ydb):
    get(8080, "/")
    get(8025, "/readyz")
    with smtplib.SMTP("127.0.0.1", 1025, timeout=4) as smtp:
        smtp.ehlo_or_helo_if_needed()
    if json.loads(get(3000, "/api/health"))["database"] != "ok":
        raise RuntimeError("Grafana storage is not ready")
    targets = {r["metric"].get("check", r["metric"]["job"]): r["value"][1]
               for r in query("up")}
    for job in ("prometheus", "blackbox", "node", "task-manager", "web", "database"):
        if targets.get(job) != "1":
            raise RuntimeError(f"Prometheus target {job} is down or pending")
    for metric in ("http_requests_total", "node_cpu_seconds_total", "node_memory_MemTotal_bytes"):
        if not query(metric):
            raise RuntimeError(f"No samples for {metric}")
    probes = {r["metric"]["check"]: r["value"][1] for r in query('probe_success{job="http-probe"}')}
    if probes.get("web") != "1":
        raise RuntimeError("Web probe failed")
    if probes.get("database") != "1":
        status = query('probe_http_status_code{check="database"}')
        if require_ydb or not status or status[0]["value"][1] != "503":
            raise RuntimeError("Database probe failed")
        print("WARNING: /health returns 503. YDB is unavailable.")
    else:
        print("Database probe passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-ydb", action="store_true", help="Require /health to return 200")
    args = parser.parse_args()
    deadline = time.monotonic() + 90
    while True:
        try:
            verify(args.require_ydb)
            print("Local monitoring stack checks passed.")
            break
        except (OSError, RuntimeError, ValueError, KeyError, smtplib.SMTPException) as exc:
            if time.monotonic() >= deadline:
                raise SystemExit(f"Stack check failed: {exc}") from exc
            time.sleep(3)
