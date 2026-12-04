"""Read-only lookup; failure to verify means rerun, never suppress report."""
import json
import os
import subprocess
import io
import zipfile
from recovery_policy import marker_matches
from paper_tracker_core import VERSION
from v22_signal_validation import PROTOCOL

def gh(*args):
    return subprocess.check_output(["gh", "api", *args], timeout=30)

def find(repo, asof):
    name = "v22-report-" + asof
    pages = json.loads(gh(f"repos/{repo}/actions/artifacts?name={name}&per_page=100"))
    for a in pages.get("artifacts", []):
        run = a.get("workflow_run") or {}
        if a.get("expired") or run.get("head_branch") != "main":
            continue
        try:
            info = json.loads(gh(f"repos/{repo}/actions/runs/{run['id']}"))
            if (info.get("path") != ".github/workflows/v21_paper_tracking.yml" or
                info.get("conclusion") != "success" or info.get("event") != "workflow_run" or
                (info.get("head_repository") or {}).get("full_name") != repo):
                continue
            raw = gh(f"repos/{repo}/actions/artifacts/{a['id']}/zip")
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                marker = json.loads(z.read("v22-report.json"))
            if marker_matches(marker, asof, VERSION, PROTOCOL):
                return True
        except Exception as exc:
            print("Artifact verification failed:", type(exc).__name__)
    return False

if __name__ == "__main__":
    try:
        found = find(os.environ["GITHUB_REPOSITORY"], os.environ["ASOF_DATE"])
    except Exception as exc:
        print("Artifact lookup unavailable:", type(exc).__name__)
        found = False
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"found={str(found).lower()}\n")
