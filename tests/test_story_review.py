import pytest
from real_video_agent.story_review import validate,fingerprint


def project(products, second, question, closing):
    first_kind='preference_vote' if len(products)>1 else 'observation'
    one=dict(subjects=products,kind=first_kind)
    two=dict(subjects=second,kind='training_pair' if len(second)>1 else 'observation')
    sources={'A':{'url':'https://example.org/a'},'B':{'url':'https://example.org/b'}}
    rows=[(question,['A']),(closing,['B'])]
    doc={'story_outline':dict(question=question,opening=question,answer=closing,observations={
        'first':dict(**one,locator='投票表或演示开头',source='A'),
        'second':dict(**two,locator='第二组测试',source='B')},sections=[
        dict(end=1,quote=question,adds='确定当前测试的范围',observation='first',**one),
        dict(end=2,quote=closing,adds='明确适用条件',why_next='复核更具体的用法',
             relation='qualification',observation='second',**two)])}
    return doc,sources,rows


def sign(doc,sources):
    doc['story_signoff']=dict(verdict='pass',sha256=fingerprint(doc,sources),editor_note='已对照首尾及引用的原始测试')


@pytest.mark.parametrize('products,second,q,a',[
    (['MAGI-2','Seedance 2.5'],['MAGI-2 before RL','MAGI-2 after RL'],'盲投能说明什么？','月洞两版只能说明模型自身的差异。'),
    (['识音模型'],['识音模型'],'长录音能区分说话人吗？','这份双人录音里，两人抢话时仍有错位。'),
    (['游戏代理'],['游戏代理'],'代理能完成这一关吗？','这个关卡仍需要人修复骨架。')])
def test_current_scoped_story_passes(products,second,q,a):
    doc,sources,rows=project(products,second,q,a)
    sign(doc,sources)
    validate(doc,sources,rows)


@pytest.mark.parametrize('relation',['explanation','qualification'])
def test_actual_magi_false_bridge_rejected_even_with_current_signature(relation):
    doc,sources,rows=project(['MAGI-2','Seedance 2.5'],['MAGI-2 before RL','MAGI-2 after RL'],
        '盲投里，谁赢了谁？','要弄明白“更喜欢”可能是在喜欢什么，我们看三组公开对照。')
    doc['story_outline']['sections'][1]['relation']=relation
    sign(doc,sources)
    with pytest.raises(ValueError,match='causal evidence'):
        validate(doc,sources,rows)


@pytest.mark.parametrize('defect,error',[('subjects','different things'),('scope','different things'),
        ('trailing','trailing'),('duplicate','repeated finding'),('stale','stale'),('revise','rejected')])
def test_reject_invalid_review(defect,error):
    doc,sources,rows=project(['A','B'],['A','C'],'原来的范围？','新测试能说明什么？')
    blocks=doc['story_outline']['sections']
    if defect=='subjects':blocks[1]['subjects']=['A','B']
    if defect=='scope':blocks[1]['kind']='preference_vote'
    if defect=='duplicate':blocks[1]['adds']=blocks[0]['adds']
    if defect=='trailing':rows.append(('另一个话题',['A']))
    sign(doc,sources)
    if defect=='stale':sources['A']['url']+='-changed'
    if defect=='revise':doc['story_signoff']['verdict']='revise'
    with pytest.raises(ValueError,match=error):validate(doc,sources,rows)


def test_source_feature_rejects_unreviewed_script_before_media_io(tmp_path):
    import json
    from real_video_agent.source_feature import render
    (tmp_path/'feature.json').write_text(json.dumps(dict(scope='private-source-feature',
        shots=[dict(text='这段解释投票原因',evidence_url='https://example.org/news')])))
    with pytest.raises(ValueError,match='viewer question'):
        render(tmp_path)
    assert not list(tmp_path.glob('source-feature-*'))


def test_audio_provider_is_not_called_for_unreviewed_single_topic(tmp_path,monkeypatch):
    import asyncio
    from test_audio_workflow import project
    from real_video_agent import audio_workflow as flow
    root=project(tmp_path)
    config=flow.read(root/'episode.json')
    config['require_story_review']=True
    flow.write_json(root/'episode.json',config)
    flow.record_text_review(root)
    async def forbidden(*args,**kwargs):
        pytest.fail('Editorial failure reached the TTS provider')
    monkeypatch.setattr(flow,'prepare',forbidden)
    with pytest.raises(ValueError,match='viewer question'):
        asyncio.run(flow.generate(root,allow_free_online=True))
    assert not (root/'voice').exists()
