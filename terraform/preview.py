"""Preview a new two-zone deployment with monitoring. No apply or saved plan."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
GIB = 2**30


def requirements(ssd):
    # Fresh deployment only. The monitoring VM and its data disk stay in A.
    limits = {
        "compute": {"instances.count": 3, "instanceGroups.count": 1, "disks.count": 4},
        "vpc": {"networks.count": 1, "subnets.count": 2, "securityGroups.count": 3,
                "externalAddresses.count": 4},
        "alb": {"loadBalancers.count": 1, "targetGroups.count": 1,
                "httpRouters.count": 1, "backendGroups.count": 1},
        "ydb": {"serverlessDatabases.count": 1},
        "storage": {"buckets.count": 1},
        "iam": {"serviceAccounts.count": 3},
    }
    for zone, vms in [("ru-central1-a", 2), ("ru-central1-d", 1)]:
        compute = limits["compute"]
        compute[f"instanceCores.count.{zone}"] = vms  # 2 cores at 50% per VM
        compute[f"instanceMemory.size.{zone}"] = 2 * vms * GIB
        hdd = (20 if zone.endswith("-a") else 0) + (0 if ssd else 10)
        if hdd:
            compute[f"hddDisks.size.{zone}"] = hdd * GIB
        if ssd:
            compute[f"ssdDisks.size.{zone}"] = 10 * GIB
    return limits


def preview(profile, ssd, terraform):
    if any(ROOT.glob("*.auto.tfvars*")) or (ROOT / "terraform.tfvars.json").exists() or (ROOT / "terraform.tfvars").exists():
        raise SystemExit("Run this fresh-install preview in a clean checkout without automatic variable files.")
    if (ROOT / "terraform.tfstate").exists() or (ROOT / "terraform.tfstate.d").exists():
        raise SystemExit("Existing state detected. Review your deployment with terraform plan directly.")

    def yc(*args):
        return subprocess.check_output(
            ["yc", *args, "--profile", profile, "--no-browser"], text=True, timeout=45
        ).strip()

    cloud = yc("config", "get", "cloud-id")
    folder = yc("config", "get", "folder-id")
    if not cloud or not folder:
        raise SystemExit("The selected profile needs a cloud and folder.")
    issues = []
    for service, needed in requirements(ssd).items():
        response = json.loads(yc("quota-manager", "quota-limit", "list", "--service", service,
                                 "--resource-type", "resource-manager.cloud", "--resource-id", cloud,
                                 "--format", "json"))
        rows = response if isinstance(response, list) else response["quota_limits"]
        prefix = "apploadbalancer" if service == "alb" else service
        free = {r["quota_id"]: float(r["limit"]) - float(r["usage"]) for r in rows}
        for key, amount in needed.items():
            name = f"{prefix}.{key}"
            if name not in free:
                issues.append(f"{name} unknown")
            elif free[name] < amount:
                scale = GIB if ".size." in name else 1
                unit = " GiB" if scale == GIB else ""
                issues.append(f"{name} needs {amount / scale:g}{unit}, free {free[name] / scale:g}{unit}")

    print("Quota issues:", issues or "none detected", flush=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TF_VAR_", "TF_CLI_ARGS"))}
    env.update(
        YC_TOKEN=yc("iam", "create-token"),
        TF_VAR_cloud_id=cloud, TF_VAR_folder_id=folder,
        TF_VAR_bucket_name="ctm-static-" + folder[-10:],
        TF_VAR_backend_disk_type="network-ssd" if ssd else "network-hdd",
        TF_VAR_ssh_admin_cidr="203.0.113.10/32",
        TF_VAR_ssh_public_key="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA test",
        TF_VAR_monitoring_secret_id="e6q00000000000000000",
        TF_VAR_monitoring_gmail="false",
    )
    subprocess.run([terraform, "plan", "-input=false", "-no-color"], env=env, cwd=ROOT, check=True)
    print("Preview only. Replace test SSH and Lockbox inputs and recheck shared quotas before deployment.")
    return 2 if issues else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--ssd", action="store_true", help="Use network SSDs on the two backends only")
    parser.add_argument("--terraform", default="terraform", help="Terraform executable")
    args = parser.parse_args()
    try:
        sys.exit(preview(args.profile, args.ssd, args.terraform))
    except (OSError, subprocess.SubprocessError, KeyError, ValueError) as exc:
        sys.exit(f"Preview failed: {exc}")
