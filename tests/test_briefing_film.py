import copy
import json
import pytest
from PIL import Image
from real_video_agent import briefing_film as f
from test_briefing_preview_review import project,save

@pytest.fixture
def film(project):
    brief=json.loads((project/'brief.json').read_text());brief['beats'][0]['source_ids']=['s'];save(project/'brief.json',brief)
    Image.new('RGB',(100,100),'blue').save(project/'original.png')
    plan={'scope':'private-source-news-film','edition':'2026-11-16','sources':{'s':{'url':'https://example.org/source','author':'Example','title':'Release','published_at':'2026-11-15','rights_note':'Official source; private review only, no legal clearance inferred'}},'shots':[{'beat_index':0,'start':0,'end':1,'kind':'screenshot','source_id':'s','path':'original.png','sha256':f.sha(project/'original.png'),'label':'原文截图','headline':'新闻'}]}
    save(project/'research/film-plan.json',plan)
    return project,plan


def test_approved_complete_plan(film):
    root,plan=film
    assert f.validate(root)[3]==1

@pytest.mark.parametrize('change,match',[
    ({'start':.08},'exact order'),({'end':.8},'Incomplete'),({'source_id':'unknown'},'metadata'),
    ({'sha256':'bad'},'hash mismatch'),({'label':'已亲测'},'visual label'),
    ({'crop':[0,0,101,50]},'outside'),({'path':'../outside'},'Unsafe'),
    ({'beat_index':1},'interval')])
def test_bad_shot_rejected(film,change,match):
    root,plan=film;plan['shots'][0].update(change);save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match=match):f.validate(root)


def test_source_must_belong_to_beat(film):
    root,plan=film;plan['sources']['other']=plan['sources']['s'];plan['shots'][0]['source_id']='other';save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='bound to beat'):f.validate(root)


def test_official_image_and_summary_preserve_original(film,tmp_path):
    root,plan=film;shot=plan['shots'][0];shot.update(kind='image',label='官方配图（非实测）',summary=['官方发布信息','尚无独立实测'])
    save(root/'research/film-plan.json',plan);before=f.sha(root/'original.png')
    f.validate(root);f.board(shot,plan['sources']['s'],tmp_path/'board.png',plan['edition'],root)
    assert f.sha(root/'original.png')==before
    assert Image.open(tmp_path/'board.png').size==(1280,720)


def test_source_video_bounds_and_reuse(film,monkeypatch):
    root,plan=film;monkeypatch.setattr(f,'probe',lambda _:2)
    shot=plan['shots'][0];shot.update(kind='video',label='官方演示',source_start=1.5)
    save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='outside original'):f.validate(root)
    shot.update(end=.5,source_start=0)
    plan['shots'].append(dict(shot,start=.5,end=1))
    save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='reuse/loop'):f.validate(root)


def test_output_escape_no_render(film,monkeypatch,tmp_path):
    root,_=film;other=tmp_path/'outside';other.mkdir()
    (root/'source-film').symlink_to(other,target_is_directory=True)
    monkeypatch.setattr(f,'command',lambda _:pytest.fail('No rendering permitted'))
    with pytest.raises(ValueError,match='Symlink'):f.render(root)


def test_approval_tamper_rejected(film):
    root,_=film;save(root/'script.json',{'clauses':['changed']})
    with pytest.raises(ValueError,match='stale'):f.validate(root)


def test_real_short_mixed_render_stays_unreviewed(film):
    root,plan=film
    clip=root/'demo.mp4'
    f.command(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=320x240:r=25','-t','1','-c:v','libx264','-threads','1',clip])
    plan['shots'][0]['end']=.4
    plan['shots'].append(dict(plan['shots'][0],start=.4,end=1,kind='video',label='官方演示',path='demo.mp4',sha256=f.sha(clip),source_start=0,summary=['官方演示非独立实测']))
    save(root/'research/film-plan.json',plan)
    report=f.render(root)
    assert report['status']=='awaiting_independent_visual_review'
    assert report['full_decode'] is True
    assert report['formal_film_complete'] is False
    assert report['actual_listening_verified'] is False
    assert report['rights_clearance_verified'] is False
    assert report['published'] is False
    assert f.sha(root/report['output_file'])==report['output_sha256']
    assert not (root/'flow').exists()


def test_machine_translation_explicit_label_and_actual_url(film):
    root,plan=film;shot=plan['shots'][0]
    shot.update(label='官网机器译文',source_url='https://example.org/zh-hans-cn/article')
    save(root/'research/film-plan.json',plan);f.validate(root)
    shot['source_url']='file:///private';save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='HTTPS'):f.validate(root)


def multisource_plan(root,plan):
    plan['sources']['second']=dict(plan['sources']['s'],url='https://second.example/news',author='Second')
    brief=json.loads((root/'brief.json').read_text());brief['beats'][0]['source_ids']=['s','second'];save(root/'brief.json',brief)
    plan['shots'][0].update(kind='editorial',label='中文摘要',summary='编辑归纳',source_ids=['s','second'])
    return plan


def test_multi_source_editorial_accepted_and_drawn(film,tmp_path):
    root,plan=film;multisource_plan(root,plan);save(root/'research/film-plan.json',plan)
    f.validate(root)
    f.board(plan['shots'][0],plan['sources']['s'],tmp_path/'multi.png',plan['edition'],root)
    assert (tmp_path/'multi.png').is_file()


@pytest.mark.parametrize('case',['unbound','noneditorial','missing_primary','duplicate','unknown','same_url'])
def test_invalid_multi_source_rejected(film,case):
    root,plan=film;multisource_plan(root,plan);shot=plan['shots'][0]
    if case=='unbound':
        brief=json.loads((root/'brief.json').read_text());brief['beats'][0]['source_ids']=['s'];save(root/'brief.json',brief)
    elif case=='noneditorial':shot.update(kind='screenshot',label='原文截图')
    elif case=='missing_primary':shot['source_ids']=['second','third']
    elif case=='duplicate':shot['source_ids']=['s','s']
    elif case=='unknown':shot['source_ids']=['s','unknown']
    elif case=='same_url':plan['sources']['second']['url']=plan['sources']['s']['url']
    save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='Multi-source'):f.validate(root)


def test_dynamic_plan_rejects_static_filler(film):
    root,plan=film;plan['dynamic_policy']={'max_static_ratio':.2};save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='Static coverage'):f.validate(root)


def test_source_video_ratio_excludes_animated_fill():
    policy={'max_static_ratio':.2,'min_source_video_ratio':.8}
    demo=dict(start=0,end=5,kind='video',motion_class='official_demo',motion_observation='robot completes the task')
    capture=dict(start=5,end=8,kind='video',motion_class='screen_recording',motion_observation='user submits the prompt')
    animation=dict(start=8,end=10,kind='video',motion_class='official_animation',motion_observation='arrows move')
    plan=dict(shots=[demo,capture,animation],dynamic_policy=policy)
    assert f.coverage(plan,10)['source_video_ratio']==.8
    capture['kind']='motion_graphic'
    with pytest.raises(ValueError,match='Source video coverage'):
        f.coverage(plan,10)


def test_video_container_does_not_prove_motion():
    shot={'kind':'video','start':0,'end':10}
    plan={'shots':[shot],'dynamic_policy':{'max_static_ratio':.2}}
    with pytest.raises(ValueError,match='motion observation'):f.coverage(plan,10)
    shot.update(motion_class='official_animation',motion_observation='Inspected graph: server nodes and request paths change over the clip.')
    report=f.coverage(plan,10)
    assert report['seconds_by_type']['official_animation']==10
    assert report['seconds_by_type']['official_demo']==0
    assert report['motion_verified_by_renderer'] is False


def test_motion_graphic_validation_and_classification(film):
    root,plan=film;plan['dynamic_policy']={'max_static_ratio':.2}
    plan['shots'][0].update(kind='motion_graphic',label='原创机制示意',motion={'mechanism':'flow_check'})
    save(root/'research/film-plan.json',plan);f.validate(root)
    assert f.coverage(plan,1)['seconds_by_type']['mechanism_animation']==1


def test_short_motion_graphic_real_render(film):
    root,plan=film;plan['dynamic_policy']={'max_static_ratio':.2}
    plan['shots'][0].update(kind='motion_graphic',label='原创机制示意',motion={'mechanism':'flow_check'})
    save(root/'research/film-plan.json',plan)
    report=f.render(root)
    assert report['motion_coverage']['seconds_by_type']['mechanism_animation']==1
    assert report['status']=='awaiting_independent_visual_review'


def test_multi_source_motion_graphic_is_editorial_attribution(film,tmp_path):
    root,plan=film;multisource_plan(root,plan)
    shot=plan['shots'][0];shot.update(kind='motion_graphic',label='原创机制示意',motion={'mechanism':'sequence'})
    save(root/'research/film-plan.json',plan);f.validate(root)
    f.board(shot,plan['sources']['s'],tmp_path/'multi-motion.png',plan['edition'],root,dynamic=True)
    assert (tmp_path/'multi-motion.png').is_file()


def test_real_video_cannot_claim_multi_source_editorial(film):
    root,plan=film;multisource_plan(root,plan)
    plan['shots'][0].update(kind='video',label='官方演示',source_start=0)
    save(root/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='Multi-source'):f.validate(root)

def test_continuous_policy_uses_real_moving_background(film,monkeypatch):
    from real_video_agent import briefing_continuous_motion as cm
    root,plan=film
    plan['dynamic_policy']={'max_static_ratio':0}
    plan['continuous_motion_policy']={'scope':'continuous-narrative-motion','independent_visual_review':'required',
        'style_status':'user_confirmed','style_confirmation_note':'Owner confirmed lime lively MG; future whole frame must keep moving.'}
    plan['shots'][0].update(kind='motion_graphic',label='原创机制示意',motion={'mechanism':'sequence'},
        motion_observation='Independent explanatory nodes progress, background light continues after text settles.')
    save(root/'research/film-plan.json',plan)
    seen=[];original=cm.render_board
    def observe(*args,**kwargs):seen.append(kwargs);return original(*args,**kwargs)
    monkeypatch.setattr(cm,'render_board',observe)
    report=f.render(root)
    assert seen[0]['absolute_start']==0 and seen[0]['program_duration']==1
    assert report['independent_visual_review_required'] and not report['actual_listening_verified']
