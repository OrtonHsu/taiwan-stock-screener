import pytest
from recovery_policy import verified_target, needs_report
@pytest.mark.parametrize('marker,due,expected', [('2026-12-04','2026-12-04',True),('2026-12-03','2026-12-04',False),('2026-12-05','2026-12-04',False),('', '2026-12-04',False),(None,'2026-12-04',False)])
def test_verified_target(marker,due,expected):
    assert verified_target(marker,due) == expected
@pytest.mark.parametrize('hit,manual,expected', [(False,False,True),(True,False,False),(True,True,True)])
def test_report(hit,manual,expected):
    assert needs_report(hit,manual) == expected
