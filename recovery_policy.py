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

def resolve_asof(requested, due):
    if requested is None:
        return due
    if not verified_target(requested, due):
        raise ValueError("target date no longer current")
    return requested

def report_marker(asof, strategy, protocol):
    return {"asof": asof, "strategy": strategy, "protocol": protocol, "status": "success"}

def marker_matches(marker, asof, strategy, protocol):
    return marker == report_marker(asof, strategy, protocol)
