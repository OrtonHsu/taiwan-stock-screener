import pytest
from recovery_policy import resolve_asof, report_marker, marker_matches

def test_pinned_date():
    assert resolve_asof("2026-12-04", "2026-12-04") == "2026-12-04"
    with pytest.raises(ValueError):
        resolve_asof("2026-12-04", "2026-12-07")

@pytest.mark.parametrize("field", ["asof", "strategy", "protocol", "status"])
def test_wrong_marker(field):
    marker = report_marker("2026-12-04", "v2.1.0", "V2.2-A-20261120")
    assert marker_matches(marker, "2026-12-04", "v2.1.0", "V2.2-A-20261120")
    marker[field] = "wrong"
    assert not marker_matches(marker, "2026-12-04", "v2.1.0", "V2.2-A-20261120")
