"""Independent negative tests; no media synthesis or subprocess execution."""
import json
import wave
import pytest
from real_video_agent import briefing_preview as p
from real_video_agent.editorial_gates import audio_packet


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


@pytest.fixture
def project(tmp_path):
    (tmp_path/'voice').mkdir()
    with wave.open(str(tmp_path/'voice/narration.wav'), 'wb') as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(8000)
        f.writeframes(b'\0\0'*8000)
    clause={'text':'测试','raw_start':0,'raw_end':1,'words':[
        {'text':'测','char_start':0,'char_end':1,'raw_start':0,'raw_end':.4},
        {'text':'试','char_start':1,'char_end':2,'raw_start':.4,'raw_end':1}]}
    save(tmp_path/'voice/timing.json',{'sha256':p.sha(tmp_path/'voice/narration.wav'),'tempo_ratio':1,'clauses':[clause]})
    save(tmp_path/'brief.json',{'beats':[{'text':'测试'}]})
    save(tmp_path/'script.json',{'clauses':['测试']})
    packet=audio_packet(tmp_path)
    save(tmp_path/'research/promotion.json',{'audio_packet_sha256':packet['sha256'],'audio_input_sha256':packet['inputs']})
    save(tmp_path/'research/audio-review.json',{'sha256':packet['sha256'],'reviewer':'user','verdict':'pass','issues':[], 'listening_method':'user_acceptance','user_acceptance':True,'approval_note':'Use this audio for a preview.'})
    save(tmp_path/'research/preview-plan.json',{'scope':'private-storyboard-preview','edition':'test','panels':[{'beat_index':0,'title':'测试','nodes':['测试'],'section':'test'}]})
    return tmp_path


def test_current_approved_inputs_validate(project):
    assert p.validate(project,p.read(project/'research/preview-plan.json'))[1]==1


@pytest.mark.parametrize('name', ['script.json','voice/timing.json'])
def test_changed_approved_packet_rejected(project,name):
    data=p.read(project/name);data['changed']=True;save(project/name,data)
    with pytest.raises(ValueError,match='stale'):
        p.validate(project,p.read(project/'research/preview-plan.json'))


def test_missing_acceptance_rejected(project):
    (project/'research/audio-review.json').unlink()
    with pytest.raises(ValueError,match='review is required'):
        p.validate(project,p.read(project/'research/preview-plan.json'))


@pytest.mark.parametrize('mutation', ['empty','negative','wrong','backwards'])
def test_invalid_character_binding_rejected(project,mutation):
    t=p.read(project/'voice/timing.json');words=t['clauses'][0]['words']
    if mutation=='empty':t['clauses'][0]['words']=[]
    if mutation=='negative':words[0]['char_start']=-1
    if mutation=='wrong':words[0]['text']='假'
    if mutation=='backwards':words.reverse()
    with pytest.raises(ValueError):p.captions(t,1)


def test_output_symlink_rejected(project,tmp_path):
    other=tmp_path/'outside';other.mkdir()
    (project/'engineering-preview').symlink_to(other,target_is_directory=True)
    with pytest.raises(ValueError,match='Unsafe'):p.render(project)


def test_change_during_validation_is_rejected(project,monkeypatch):
    original=p.validate
    def mutate(root,plan):
        result=original(root,plan)
        save(root/'research/preview-plan.json',dict(plan,edition='changed'))
        return result
    monkeypatch.setattr(p,'validate',mutate)
    with pytest.raises(ValueError,match='during validation'):p.render(project)
    assert not (project/'engineering-preview').exists()


def test_failed_runs_do_not_reuse_previous_success(project,monkeypatch):
    old=project/'engineering-preview/old';old.mkdir(parents=True)
    save(old/'preview-qa.json',{'status':'preview_ready_unreviewed','output_sha256':'old'})
    def fail(*args):raise RuntimeError('deliberate render failure')
    monkeypatch.setattr(p,'canvas',fail)
    for _ in range(2):
        with pytest.raises(RuntimeError,match='deliberate'):p.render(project)
    assert p.read(old/'preview-qa.json')['output_sha256']=='old'
    reports=list((project/'engineering-preview').glob('run-*/preview-qa.json'))
    assert len(reports)==2
    assert all(p.read(x)['status']=='rendering' and p.read(x)['formal_film_complete'] is False for x in reports)


def test_within_caption_time_backtracking_rejected(project):
    t=p.read(project/'voice/timing.json')
    words=t['clauses'][0]['words']
    words[0].update(raw_start=.6,raw_end=.9)
    words[1].update(raw_start=.1,raw_end=.4)
    with pytest.raises(ValueError,match='Non-monotonic'):p.captions(t,1)
