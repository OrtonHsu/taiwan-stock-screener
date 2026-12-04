import io,json,zipfile
import pytest
import find_report_artifact as m
@pytest.mark.parametrize('case,expected',[('ok',True),('wrong_version',False),('download_error',False),('failed_run',False),('foreign',False),('branch',False),('missing',False)])
def test_lookup(monkeypatch,case,expected):
    def fake(path):
        if '?' in path:
            return json.dumps({'artifacts': [] if case=='missing' else [{'id':1,'workflow_run':{'id':2,'head_branch':'feature' if case=='branch' else 'main'}}]})
        if '/runs/' in path:
            return json.dumps({'path':'.github/workflows/v21_paper_tracking.yml','conclusion':'failure' if case=='failed_run' else 'success','event':'workflow_run','head_repository':{'full_name':'other/repo' if case=='foreign' else 'owner/repo'}})
        if case=='download_error': raise OSError('offline')
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            z.writestr('v22-report.json',json.dumps({'asof':'2026-12-04','strategy':'wrong' if case=='wrong_version' else m.VERSION,'protocol':m.PROTOCOL,'status':'success'}))
        return buf.getvalue()
    monkeypatch.setattr(m,'gh',fake)
    assert m.find('owner/repo','2026-12-04') is expected
