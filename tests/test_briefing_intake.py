from real_video_agent import briefing_intake as i
from real_video_agent import briefing_runs as r

def test_discovery_real_entry_and_repeat(tmp_path):
    calls=[]
    def fetch(path,endpoint):calls.append(endpoint);return {'status':'retrieved','artifact':'fixture','truth_verified':False}
    a=i.prepare(tmp_path,'morning',collector=fetch)
    assert a['automatic_production_ready'] is False and a['scheduled'] is False
    b=i.prepare(tmp_path,'morning',collector=fetch)
    assert b['status']=='existing_run_no_reexecution' and calls==['latest','hot']

def test_network_blocks_no_fake_no_news(tmp_path):
    a=i.prepare(tmp_path,'evening',collector=lambda *a:{'status':'unavailable_here'})
    assert a['status']=='source_unavailable_host_fallback_required' and a['notification_required']
    row=r.snapshot(tmp_path/'state')['runs'][a['run_id']]
    assert row['status']=='failed'

def test_explicit_inspected_recovery_can_resume(tmp_path):
    a=i.prepare(tmp_path,'evening',collector=lambda *a:{'status':'unavailable_here'})
    row=r.snapshot(tmp_path/'state')['runs'][a['run_id']]
    r.reconcile_no_effect(tmp_path/'state',a['run_id'],row['attempts'][-1]['id'],inspection_sha256='a'*64)
    calls=[]
    def fetch(*args):calls.append(1);return {'status':'retrieved'}
    b=i.prepare(tmp_path,'evening',collector=fetch)
    assert b['status']=='awaiting_host_original_source_verification_and_selection' and len(calls)==2
    assert len(r.snapshot(tmp_path/'state')['runs'][a['run_id']]['attempts'])==2

def test_recovery_preserves_failed_manifest(tmp_path):
    from pathlib import Path
    a=i.prepare(tmp_path,'evening',collector=lambda *a:{'status':'unavailable_here'})
    old=Path(a['manifest']);before=old.read_bytes()
    row=r.snapshot(tmp_path/'state')['runs'][a['run_id']]
    r.reconcile_no_effect(tmp_path/'state',a['run_id'],row['attempts'][-1]['id'],inspection_sha256='a'*64)
    b=i.prepare(tmp_path,'evening',collector=lambda *a:{'status':'retrieved'})
    assert a['manifest']!=b['manifest'] and old.read_bytes()==before
