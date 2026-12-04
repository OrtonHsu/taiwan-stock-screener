from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
import pytest
from tw_market_calendar import market_is_open, expected_market_dates, latest_due_market_date, UnsupportedCalendarYear

# Independent transcription of TPEx weekday stock closures.
CLOSED = '01-01 02-02 02-03 02-04 02-05 02-08 02-09 02-10 03-01 04-05 04-06 04-30 06-09 09-15 09-28 10-11 10-25 12-24 12-31'.split()

@pytest.mark.parametrize('day', CLOSED)
def test_official_closure(day):
    assert not market_is_open('2027-' + day)

@pytest.mark.parametrize('now,expected', [
    ('2026-12-31T18:00','2026-12-31'),
    ('2027-01-01T18:00','2026-12-31'),
    ('2027-01-04T15:59','2026-12-31'),
    ('2027-01-04T16:00','2027-01-04'),
    ('2027-02-02T18:00','2027-02-01'),
    ('2027-02-03T18:00','2027-02-01'),
    ('2027-02-10T18:00','2027-02-01'),
    ('2027-02-11T18:00','2027-02-11'),
    ('2027-04-06T18:00','2027-04-02'),
    ('2027-12-31T18:00','2027-12-30'),
])
def test_due(now, expected):
    assert latest_due_market_date(datetime.fromisoformat(now).replace(tzinfo=ZoneInfo('Asia/Taipei'))) == expected

def test_full_year():
    days = [date(2027,1,1)+timedelta(days=i) for i in range(365)]
    expected = [d.isoformat() for d in days if d.weekday()<5 and d.strftime('%m-%d') not in CLOSED]
    assert len(expected) == 242
    assert expected_market_dates('2027-01-01','2027-12-31') == expected
    assert expected_market_dates('2026-12-31','2027-01-04') == ['2026-12-31','2027-01-04']

def test_unknown_year():
    with pytest.raises(UnsupportedCalendarYear):
        market_is_open('2028-01-04')
