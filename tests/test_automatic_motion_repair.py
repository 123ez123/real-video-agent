import pytest
from real_video_agent import autopilot as flow
from real_video_agent.download_support import digest,write_json


@pytest.mark.parametrize('motion_pass',[False,True])
def test_motion_failure_archives_and_requests_repair_before_host_review(tmp_path,monkeypatch,motion_pass):
    state=flow.start(tmp_path,'Fixture topic','2026-11-13',free_online=True)
    state.update(stage='render',status='running',pending=None);write_json(tmp_path/'flow/state.json',state)
    # This test exercises controller routing, not media quality; render is a stub.
    out=tmp_path/'rendered';(out/'review/motion').mkdir(parents=True)
    movie=out/'one-minute-final.mp4';movie.write_bytes(b'controller fixture, not a real film')
    sha=digest(movie)
    write_json(out/'qa.json',dict(passed=True,sha256=sha));write_json(out/'timeline.json',{'shots':[]})
    write_json(out/'review/motion/audit.json',dict(sha256=sha,passed=motion_pass,cuts=[dict(frame=919,passed=motion_pass)]))
    monkeypatch.setattr(flow,'render',lambda root:dict(passed=True,sha256=sha))
    monkeypatch.setattr(flow,'review_packet',lambda root:dict(sha256=sha,motion_audit='rendered/review/motion/audit.json'))
    result=flow.advance(tmp_path)
    assert result['status']=='awaiting_agent_tools'
    assert result['pending']['kind']==('review' if motion_pass else 'repair')
    if not motion_pass:
        issue=result['pending']['payload']['issues'][0]
        assert issue['stage']=='motion' and issue['failed_frames']==[919]
        assert digest(tmp_path/issue['archive']/'one-minute-final.mp4')==sha
        assert not any(r.get('kind')=='review' for r in result['history'])
