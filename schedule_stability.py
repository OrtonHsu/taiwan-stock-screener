"""Offline-testable scheduling policy; no network or database access."""
from datetime import datetime
from zoneinfo import ZoneInfo
from tw_market_calendar import market_is_open

def fallback_allowed(now):
    if now.tzinfo is None:
        raise ValueError("timezone required")
    local = now.astimezone(ZoneInfo("Asia/Taipei"))
    return 17 <= local.hour < 24 and market_is_open(local.date())

def report_needed(already_recorded, upstream_event, manual=False):
    # Scheduled/manual runs retry the read-only report even after tracker commit.
    return manual or not already_recorded or upstream_event == "schedule"

if __name__ == "__main__":
    import os
    allowed = fallback_allowed(datetime.now(ZoneInfo("Asia/Taipei")))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"allowed={str(allowed).lower()}\n")
