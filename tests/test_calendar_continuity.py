import pandas as pd
import pytest
from market_risk import build_market_breadth, assess_risk
from tw_market_calendar import expected_market_dates, UnsupportedCalendarYear


def sample(dates):
    return pd.DataFrame([(d,m,str(i),100+j,1000) for j,d in enumerate(dates) for m,n in [('TWSE',900),('TPEX',700)] for i in range(n)],columns=['date','market','code','close','volume'])

@pytest.mark.parametrize('dates',[['2026-07-09','2026-07-13'],['2026-07-17','2026-07-20'],['2026-04-02','2026-04-07'],['2026-12-31','2027-01-04']])
def test_contiguous(dates):
    assert build_market_breadth(sample(dates)).iloc[-1].data_status == 'ok'

def test_gap_resets_volume():
    dates=expected_market_dates('2026-08-03','2026-09-10')
    del dates[22]
    r=build_market_breadth(sample(dates))
    assert r.iloc[21].volume_ratio == 1
    assert r.iloc[22].data_status == 'insufficient'
    assert assess_risk(r.iloc[22].to_dict())['level']=='unknown'
    assert r.iloc[23].data_status=='ok'
    assert pd.isna(r.iloc[23].volume_ratio)

def test_unsupported():
    with pytest.raises(UnsupportedCalendarYear):
        build_market_breadth(sample(['2028-01-03']))

def test_closed_quote():
    with pytest.raises(ValueError,match='closed-session'):
        build_market_breadth(sample(['2026-07-10']))

def test_2026_coverage():
    assert len(expected_market_dates('2026-03-02','2026-12-04'))==190
