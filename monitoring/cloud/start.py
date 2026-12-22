"""Start the cloud stack with credentials fetched by the monitoring VM identity."""
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import Request, urlopen


def fetch(secret_id):
    metadata = Request(
        "http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token",
        headers={"Metadata-Flavor": "Google"},
    )
    with urlopen(metadata, timeout=5) as response:
        token = json.load(response)["access_token"]
    payload = Request(
        f"https://payload.lockbox.api.cloud.yandex.net/lockbox/v1/secrets/{secret_id}/payload",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urlopen(payload, timeout=10) as response:
        entries = json.load(response)["entries"]
    return {e["key"]: e["textValue"] for e in entries if "textValue" in e}


def start(secret_id, mode):
    if not os.path.ismount("/srv/monitor-data"):
        raise RuntimeError("Monitoring data disk is not mounted")
    values = fetch(secret_id)
    keys = {"grafana_password": "GRAFANA_ADMIN_PASSWORD"}
    command = ["docker", "compose", "-f", "docker-compose.yml"]
    env = os.environ.copy()
    if mode == "gmail":
        keys["gmail_app_password"] = "GMAIL_APP_PASSWORD"
        for field in ("GMAIL_ADDRESS", "ALERT_EMAIL"):
            if not values.get(field, "").strip():
                raise ValueError(f"Missing Lockbox entry {field}")
            env[field] = values[field]
        env["GRAFANA_ROOT_URL"] = "http://127.0.0.1:3300/"
        command.extend(["-f", "compose.gmail.yml"])
    elif mode == "mailpit":
        command.extend(["--profile", "mailpit"])
    else:
        raise ValueError("Unknown delivery mode")

    for filename, key in keys.items():
        value = values.get(key, "")
        if not value.strip() or "\n" in value or "\r" in value:
            raise ValueError(f"Missing or invalid Lockbox entry {key}")
        # The systemd RuntimeDirectory resides on /run. Compose bind-mounts
        # individual files, so match Grafana's container UID before startup.
        path = Path("/run/task-monitor") / filename
        path.write_text(value, encoding="utf-8")
        path.chmod(0o400)
        os.chown(path, 472, 0)

    subprocess.run(command + ["up", "--abort-on-container-exit", "--remove-orphans"],
                   env=env, check=True)


if __name__ == "__main__":
    start(*sys.argv[1:])
