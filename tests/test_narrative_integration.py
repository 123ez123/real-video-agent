"""Pre-TTS narrative gate integration; synthetic rows are fixtures, not real review."""
import pytest

from real_video_agent import autopilot
from real_video_agent.download_support import write_json
from real_video_agent.narrative_quality import REVIEW_ASPECTS, narrative_review_sha256


def inputs(root, mode):
    state=autopilot.start(root,'Synthetic integration fixture','2026-11-14',
                          model_review=False,free_online=True)
    state.update(stage='compile',pending=None,status='running')
    write_json(root/'flow/state.json',state)
    config=autopilot.read(root/'episode.json')
    config.update(require_narrative_review=True,voice='zh-CN-YunxiNeural',
        rate='+10%',pitch='+1Hz',gap_seconds=.12)
    write_json(root/'episode.json',config)
    (root/'research').mkdir(exist_ok=True)
    evidence={'demo':dict(id='demo',url='https://example.org/demo',author='Fixture',title='Synthetic fixture',
        kind='primary',summary='Synthetic integration fixture',retrieved_at='2026-11-14',
        tool_reference='offline test',original_page_read=True)}
    write_json(root/'research/evidence.json',dict(sources=list(evidence.values())))
    write_json(root/'research/selection.json',dict(selected=dict(id='fixture-topic')))
    brief=dict(topic_id='fixture-topic',title='Synthetic fixture',editorial_note='Test only',beats=[
        dict(text='先明确这个虚构问题。',tags=['fixture'],source_ids=['demo']),
        dict(text='再用这条虚构证据回答问题。',tags=['fixture'],source_ids=['demo']),
    ])
    if mode=='stale':
        brief['narrative_plan']={
            'audience':dict(description='Test readers',basis='assumed',basis_note='Synthetic test assumption.'),
            'situation':'Reviewing a synthetic example.', 'main_method':'value_relevance',
            'main_promise':'Explain how the fixture answers its question.',
            'payoffs':[dict(question='What is the point?',setup_beat=0,answer_beats=[1],source_ids=['demo'])],
        }
        current_hash=narrative_review_sha256(brief,evidence)
        brief['narrative_review']={
            'sha256':current_hash,'reviewer':'synthetic_test_fixture','verdict':'pass','issues':[],
            'observations':[dict(aspect=aspect,beat_indices=[0,1],
                observation='Synthetic binding fixture; not an editorial assessment.')
                for aspect in sorted(REVIEW_ASPECTS)],
        }
        brief['beats'][1]['text']+='已在审核后修改。'
    write_json(root/'brief.json',brief)
    return state


@pytest.mark.parametrize(('mode','expected'),[
    ('missing_plan','plan is required'),('stale','review is stale'),
])
def test_missing_or_stale_narrative_review_stops_before_tts(tmp_path,monkeypatch,mode,expected):
    state=inputs(tmp_path,mode)
    calls=[]
    monkeypatch.setattr(autopilot,'prepare',lambda *args,**kwargs:calls.append((args,kwargs)))

    result=autopilot.advance(tmp_path)

    assert result['stage']=='repair'
    assert result['status']=='awaiting_agent_tools'
    assert expected in result['pending']['payload']['issues'][0]['message']
    assert calls==[]
    assert not (tmp_path/'script.json').exists()
    assert not (tmp_path/'research/narrative-check.json').exists()
