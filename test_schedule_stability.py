from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from schedule_stability import fallback_allowed, report_needed

@pytest.mark.parametrize("day,hour,expected", [(4,16,False),(4,17,True),(4,23,True),(5,18,False),(25,18,False),(4,0,False)])
def test_window(day,hour,expected):
    assert fallback_allowed(datetime(2026,12,day,hour,tzinfo=ZoneInfo("Asia/Taipei"))) == expected

@pytest.mark.parametrize("recorded,event,manual,expected", [(False,"workflow_run",False,True),(True,"workflow_run",False,False),(True,"schedule",False,True),(True,"workflow_dispatch",True,True)])
def test_report(recorded,event,manual,expected):
    assert report_needed(recorded,event,manual) == expected
