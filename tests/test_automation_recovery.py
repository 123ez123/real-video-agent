from datetime import datetime, timedelta, timezone
import urllib.error

import pytest

from real_video_agent import automation as a
from real_video_agent import automation_recovery as r


@pytest.fixture
def runtime(tmp_path):
    a.initialize(tmp_path, tmp_path/'hub')
    cfg=a.config(tmp_path);cfg['recovery_enabled']=True;a.write(tmp_path/'config.json',cfg)
    return tmp_path


def test_recovery_does_not_start_new_work_or_pass_user_gate(runtime,monkeypatch):
    a.register(runtime,'new','not dispatched')
    for status in ('waiting_user','paused','needs_attention','awaiting_host_tools','delivered'):
        row=a.register(runtime,status.replace('_','-'),status)
        a.save(runtime,row,'hold',status=status)
    monkeypatch.setattr(a,'emit',lambda *args:pytest.fail('must not dispatch'))
    assert r.tick(runtime)==[]


def test_outbox_replays_same_event_after_network_error(runtime,monkeypatch):
    row=a.register(runtime,'one','topic')
    row['host_dispatch']={'event_id':'one:accepted:v1','status':'pending'}
    a.save(runtime,row,'accepted',status='queued')
    seen=[]
    def emit(root,id,event):
        seen.append(event)
        if len(seen)==1:raise urllib.error.URLError('offline')
    monkeypatch.setattr(a,'emit',emit)
    assert r.tick(runtime)==[]
    assert a.read(runtime/'jobs/one.json')['host_dispatch']['status']=='pending'
    assert r.tick(runtime)[0]['dispatched']
    assert r.tick(runtime)==[]
    assert seen==['one:accepted:v1']*2


def test_retry_is_bounded_and_not_before_due(runtime,monkeypatch):
    row=a.register(runtime,'one','topic');row['stage']='audio_review'
    at=datetime(2026,11,15,tzinfo=timezone.utc)
    assert r.retry(runtime,row,'network_transient',current=at)
    monkeypatch.setattr(a,'emit',lambda *args:None)
    assert r.tick(runtime,current=at)==[]
    assert len(r.tick(runtime,current=at+timedelta(seconds=16)))==1
    assert r.retry(runtime,row,'network_transient',current=at)
    assert not r.retry(runtime,row,'network_transient',current=at)


def test_uncertain_model_tts_and_auth_failures_do_not_blind_retry(runtime):
    row=a.register(runtime,'one','topic')
    for stage in ('research','compile','voice','render'):
        row['stage']=stage
        assert not r.retry(runtime,row,'network_transient')
    assert r.classify(TimeoutError())[1] is False
    assert r.classify(urllib.error.HTTPError('https://example.com',403,'denied',{},None))[1] is False
    assert r.classify(urllib.error.HTTPError('https://example.com',503,'down',{},None))==('network_transient',True)


def test_first_dispatch_survives_hub_outage_without_manual_resubmission(runtime,monkeypatch):
    a.register(runtime,'one','topic')
    calls=[]
    def hub(root,path,body):
        calls.append(body['id'])
        if len(calls)==1:raise urllib.error.URLError('hub down')
        return {'event':1,'duplicate':False}
    monkeypatch.setattr(a,'hub',hub)
    with pytest.raises(urllib.error.URLError):a.emit(runtime,'one')
    out=list((runtime/'event-outbox/one').glob('*.json'))
    assert len(out)==1 and a.read(out[0])['status']=='pending'
    assert r.tick(runtime)[0]['dispatched']
    assert calls==['one:start','one:start']
    assert a.read(out[0])['status']=='sent'
    a.emit(runtime,'one')
    assert len(calls)==2
