"""Gate metadata adversaries; codec correctness is separately exercised below."""
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from real_video_agent import iteration_gate as gate
from real_video_agent.download_support import digest


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value),encoding='utf-8')


@pytest.fixture
def revisions(tmp_path,monkeypatch):
    parent,current=tmp_path/'parent',tmp_path/'current'
    for root in (parent,current):
        out=root/'rendered';out.mkdir(parents=True)
        (out/'one-minute-final.mp4').write_bytes(root.name.encode())
        (root/'source.mp4').write_bytes(b'real media identity fixture')
        sha=digest(out/'one-minute-final.mp4')
        asset=dict(file=str(root/'source.mp4'),sha256=digest(root/'source.mp4'),duration_seconds=10,page_url='https://example.org/source')
        timeline=dict(duration_seconds=4,assets={'a':asset},shots=[dict(kind='video',asset='a',source_start=0,duration=4,start=0)])
        write(out/'timeline.json',timeline)
        write(root/'voice/timing.json',dict(tempo_ratio=1,clauses=[dict(start=0,end=4)]))
        checks={k:True for k in ('full_decode','planned_duration','no_source_interval_reuse','captions_in_bounds','captions_do_not_overlap','audio_level')}
        write(out/'qa.json',dict(passed=True,sha256=sha,checks=checks,duration=4,tempo_ratio=1))
    out=current/'rendered';sha=digest(out/'one-minute-final.mp4')
    write(out/'review/motion/audit.json',dict(sha256=sha,passed=True,applicable_cut_count=0,cuts=[]))
    Image.new('RGB',(32,32),'green').save(out/'review/contact.jpg')
    write(current/'flow/jobs/001-request.json',dict(id='001',kind='review'))
    review=dict(sha256=sha,verdict='pass',claim_visual_match=True,source_labels=True,screenshots_readable=True,narrative_complete=True,no_padding=True,motion_review=True)
    artifacts=['rendered/qa.json','rendered/timeline.json','voice/timing.json','rendered/review/motion/audit.json','rendered/review/contact.jpg']
    write(current/'flow/jobs/001-result.json',dict(job_id='001',status='done',worker='active_agent',review=review,artifacts=artifacts,artifact_sha256={a:digest(current/a) for a in artifacts}))
    monkeypatch.setattr(gate,'_media_facts',lambda p:dict(duration=4,width=1920,height=1080))
    # Only metadata/window comparison is under test here; actual PCM audit has
    # dedicated real FFmpeg tests in test_audio_audit.py.
    monkeypatch.setattr(gate,'audit_editorial_audio',lambda *a:dict(passed=True,details={'input_sha256':{}}))
    return parent,current


def change(path,mutate):
    value=json.loads(path.read_text());mutate(value);write(path,value)


def refresh(current):
    def update(r):r['artifact_sha256']={a:digest(current/a) for a in r['artifacts']}
    change(current/'flow/jobs/001-result.json',update)


def compare(revisions):return gate.compare_revision(*revisions,['Improve readable conclusion layout'])


def test_technical_nonregression_is_not_automatic_upward(revisions):
    r=compare(revisions)
    assert r['technical_non_regression'],r
    assert r['editorial_review_required'] and not r['upward_confirmed']
    assert 'score' not in r


def test_explicit_current_host_evidence_can_confirm_upward(revisions):
    parent,current=revisions
    iteration=dict(parent_sha256=digest(parent/'rendered/one-minute-final.mp4'),verdict='upward',regressions=[],
        improvements=[dict(objective='Improve readable conclusion layout',observation='Conclusion labels are readable without covering the example frame.',evidence=['rendered/review/contact.jpg'])])
    change(current/'flow/jobs/001-result.json',lambda r:r['review'].update(iteration=iteration))
    r=compare(revisions)
    assert r['upward_confirmed'] and not r['editorial_review_required']


@pytest.mark.parametrize('mutation',[
    lambda r:r.update(passed=True,checks={}),
    lambda r:r['checks'].update(full_decode=False),
    lambda r:r.update(sha256='old movie'),
])
def test_fake_or_stale_qa_rejected(revisions,mutation):
    change(revisions[1]/'rendered/qa.json',mutation);refresh(revisions[1])
    assert not compare(revisions)['technical_non_regression']


def test_old_movie_review_rejected(revisions):
    change(revisions[1]/'flow/jobs/001-result.json',lambda r:r['review'].update(sha256='old'))
    assert not compare(revisions)['technical_non_regression']


def test_changed_visual_artifact_rejected(revisions):
    (revisions[1]/'rendered/review/contact.jpg').write_bytes(b'changed after review')
    r=compare(revisions)
    assert not r['technical_non_regression'] and 'artifact changed' in r['error']


def test_changed_source_rejected(revisions):
    (revisions[1]/'source.mp4').write_bytes(b'changed source')
    assert not compare(revisions)['technical_non_regression']


def test_increased_speed_rejected_even_with_refreshed_qa(revisions):
    current=revisions[1]
    change(current/'voice/timing.json',lambda r:r.update(tempo_ratio=1.08))
    change(current/'rendered/qa.json',lambda r:r.update(tempo_ratio=1.08));refresh(current)
    r=compare(revisions)
    assert not r['technical_non_regression'] and 'speedup' in r['error']


def test_repeated_source_under_another_asset_alias_rejected(revisions):
    def mutate(r):
        r['assets']['alias']=r['assets']['a'].copy()
        r['shots'].append(dict(r['shots'][0],asset='alias'))
    change(revisions[1]/'rendered/timeline.json',mutate);refresh(revisions[1])
    assert not compare(revisions)['technical_non_regression']


def original(root,start=1,duration=1,asset='a'):
    def mutate(t):
        if asset!='a':t['assets'][asset]=t['assets'].pop('a')
        t['shots']=[dict(kind='video',asset=asset,mode='immersive',start=start,source_start=2,duration=duration)]
    change(root/'rendered/timeline.json',mutate)


def test_parent_original_window_cannot_be_dropped(revisions):
    original(revisions[0])
    r=compare(revisions)
    assert not r['technical_non_regression'] and 'removed, shortened' in r['error']


def test_original_window_cannot_be_shortened(revisions):
    original(revisions[0]);original(revisions[1],duration=.9);refresh(revisions[1])
    assert not compare(revisions)['technical_non_regression']


def test_original_identity_uses_hash_not_alias_or_timeline_position(revisions):
    original(revisions[0]);original(revisions[1],start=2,asset='renamed')
    current=revisions[1];write(current/'rendered/source-audio.json',{})
    change(current/'flow/jobs/001-result.json',lambda r:r['artifacts'].append('rendered/source-audio.json'));refresh(current)
    r=compare(revisions)
    assert r['technical_non_regression'],r
    assert not r['upward_confirmed']


def test_motion_report_cannot_omit_applicable_screenshot_cut(revisions):
    current=revisions[1];capture=current/'post.png';capture.write_bytes(b'post image fixture')
    cap=dict(path=str(capture),sha256=digest(capture))
    def mutate(t):
        t['shots']=[dict(kind='document',community_capture=cap,motion_group_id=1,start_frame=0,end_frame=60,duration=2),
                    dict(kind='document',community_capture=cap,motion_group_id=1,start_frame=60,end_frame=120,duration=2)]
    change(current/'rendered/timeline.json',mutate);refresh(current)
    r=compare(revisions)
    assert not r['technical_non_regression'] and 'omitted' in r['error']


def test_unchanged_technical_pass_still_needs_declared_objectives(revisions):
    r=gate.compare_revision(*revisions,[])
    assert r['technical_non_regression'] and r['editorial_review_required']


def test_media_facts_runs_real_decode(tmp_path):
    movie=tmp_path/'real.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=green:s=64x64:r=30:d=1',
        '-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','libx264','-preset','ultrafast','-c:a','aac','-shortest',str(movie)],check=True,capture_output=True)
    facts=gate._media_facts(movie)
    assert abs(facts['duration']-1)<.1 and facts['width']==64


def test_error_page_cannot_masquerade_as_movie(tmp_path):
    movie=tmp_path/'error.mp4';movie.write_text('<html>unavailable</html>')
    with pytest.raises(subprocess.CalledProcessError):gate._media_facts(movie)


def test_non_image_cannot_be_claimed_as_host_visual_evidence(revisions):
    (revisions[1]/'rendered/review/contact.jpg').write_text('not a screenshot')
    refresh(revisions[1])
    assert not compare(revisions)['technical_non_regression']


def test_current_timeline_must_be_bound_in_host_review(revisions):
    current=revisions[1]
    change(current/'flow/jobs/001-result.json',lambda r:r['artifacts'].remove('rendered/timeline.json'));refresh(current)
    assert not compare(revisions)['technical_non_regression']


def test_screenshot_source_hash_is_checked(revisions):
    current=revisions[1];path=current/'capture.png';Image.new('RGB',(8,8)).save(path)
    def mutate(t):t['shots'][0]['community_capture']=dict(path=str(path),sha256='stale')
    change(current/'rendered/timeline.json',mutate);refresh(current)
    r=compare(revisions)
    assert not r['technical_non_regression'] and 'Screenshot hash changed' in r['error']
