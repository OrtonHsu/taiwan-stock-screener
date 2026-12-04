"""Pure policy for verified upstream snapshots and report retries."""
from datetime import date

def verified_target(marker, due):
    """Never replay a stale signal or accept a future date."""
    try:
        return date.fromisoformat(marker).isoformat() == due
    except (TypeError, ValueError):
        return False

def needs_report(cache_hit, manual):
    return manual or not cache_hit
