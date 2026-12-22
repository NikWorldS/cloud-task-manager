"""Run the deployed PromQL against synthetic samples, without a running cluster."""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RULES = (ROOT / "grafana/provisioning/alerting/rules.yml").read_text(encoding="utf8")
PANELS = json.loads((ROOT / "grafana/dashboards/task-manager.json").read_text(encoding="utf8"))
QUERIES = dict(re.findall(r"- uid: (tm-[\w-]+).*?expr: '([^']+)'", RULES, re.S))


def check(expr, samples):
    return {
        "expr": expr, "eval_time": "2m",
        "exp_samples": [{"labels": labels, "value": value} for labels, value in samples.items()],
    }


def scenario(name, series, *checks):
    return {
        "name": name, "interval": "30s",
        "input_series": [{"series": key, "values": values} for key, values in series.items()],
        "promql_expr_test": checks,
    }


def cases():
    targets = ['up{job="blackbox"}', 'up{job="http-probe",check="web"}']
    for replica in ("a", "b"):
        for job in ("task-manager", "node", "http-probe"):
            targets.append(f'up{{job="{job}",replica="{replica}"}}')
    samples = dict.fromkeys(targets[:5], "1x4")
    yield scenario("local", samples, check(QUERIES["tm-up"], {"{}": 1}))
    targets.append('up{job="public-api"}')
    yield scenario("unavailable public API", {'probe_success{job="public-api"}': "0x4"},
                   check(QUERIES["tm-api"], {'probe_success{job="public-api"}': 0}))
    samples = dict.fromkeys(targets, "1x4")
    samples['up{job="prometheus",deployment="cloud"}'] = "1x4"
    yield scenario("cloud", samples, check(QUERIES["tm-up"], {"{}": 1}))
    yield scenario("failed scrape", {**samples, targets[-1]: "0x4"}, check(QUERIES["tm-up"], {"{}": 0}))
    samples.pop(targets[-1])
    yield scenario("missing target", samples, check(QUERIES["tm-up"], {"{}": 0}))

    a, b = [f'{{job="http-probe",check="database",replica="{r}"}}' for r in "ab"]
    for name, first, second in [("healthy", 200, 200), ("one down", 0, 200),
                                ("both down", 0, 0), ("YDB unavailable", 503, 503)]:
        probes = {}
        for labels, status in [(a, first), (b, second)]:
            probes["probe_success" + labels] = f"{int(status == 200)}x4"
            probes["probe_http_status_code" + labels] = f"{status}x4"
        yield scenario(name, probes,
                       check(f'({QUERIES["tm-partial"]}) < 1', {"probe_success" + a: 0} if first != second else {}),
                       check(f'({QUERIES["tm-down"]}) < 1', {} if second == 200 else {"{}": 0}),
                       check(f'({QUERIES["tm-db"]}) > 0', {a: 1, b: 1} if first == 503 else {}))

    yield scenario("one busy host", {
        'node_cpu_seconds_total{job="node",mode="idle",replica="a"}': "0+0x4",
        'node_cpu_seconds_total{job="node",mode="idle",replica="b"}': "0+30x4",
    }, check(f'({QUERIES["tm-cpu"]}) > 85', {'{replica="a"}': 100}))
    share = next(p for p in PANELS["panels"] if p["id"] == 17)["targets"][0]["expr"]
    yield scenario("traffic split", {
        'http_requests_total{job="task-manager",route="/api/tasks",replica="a"}': "0+30x4",
        'http_requests_total{job="task-manager",route="/api/tasks",replica="b"}': "0+90x4",
    }, check(share, {'{replica="a"}': 25, '{replica="b"}': 75}))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "replicas.yml"
        path.write_text(json.dumps({"tests": list(cases())}), encoding="utf8")
        subprocess.run([sys.argv[1] if len(sys.argv) > 1 else "promtool", "test", "rules", str(path)], check=True)
