import json

import pytest

from real_video_agent.download_support import digest, write_json
from real_video_agent.episode import match
from real_video_agent.minute_pipeline import validate_ranges


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def fixture(root, scenes=None, total=12, continuity=True, preferred=None, required=None):
    (root/'research').mkdir();(root/'voice').mkdir()
    (root/'frame.bin').write_bytes(b'Review fixture, not real codec evidence')
    assets={};records={};sources=[]
    for name in ['a','b']:
        media=root/f'{name}.bin';media.write_bytes(name.encode())
        records[name]=dict(status='downloaded_and_decode_verified',file=str(media),sha256=digest(media),duration_seconds=120)
        write_json(root/f'{name}.json',records[name]);assets[name]=f'{name}.json'
        sources.append(dict(id=name,url=f'https://example.org/{name}',author=name,title=name,kind='primary',
                            summary='Source fixture',retrieved_at='2026-11-13',tool_reference='fixture',original_page_read=True))
    scenes=scenes or [('one','a',0,60,['scene']),('two','b',0,60,['scene'])]
    bank=dict(assets=assets,scenes=[dict(id=sid,asset=asset,source_id=asset,source_sha256=records[asset]['sha256'],
              start=start,end=end,tags=tags,review_note='Reviewed fixture',frame_evidence=['frame.bin'],credit=asset)
              for sid,asset,start,end,tags in scenes])
    beat=dict(text='Narration',phase='evidence',headline='Evidence',source_ids=['a','b'],visual_source_ids=['a','b'],tags=['scene'])
    if preferred is not None:beat['preferred_scene_ids']=preferred
    if required is not None:beat['must_show_tags']=required
    write_json(root/'brief.json',dict(search_name='Independent new topic',label='fixture',beats=[beat]))
    write_json(root/'episode.json',dict(max_shot_seconds=2.2,max_card_seconds=2.4,max_source_seconds=60,continuity_edit=continuity))
    write_json(root/'voice/timing.json',dict(total_duration_seconds=total,clauses=[dict(start=.35,end=total-.5)]))
    write_json(root/'shot-bank.json',bank);write_json(root/'research/evidence.json',dict(sources=sources))
    return records


def shots(root):
    return [s for section in read(root/'edit-plan.json')['sections'] for s in section['shots']]


def test_continuity_prefers_one_reviewed_moment_over_unnecessary_asset_alternation(tmp_path):
    records=fixture(tmp_path)
    result=match(tmp_path)
    actual=shots(tmp_path)
    assert result['shots']==1 and result['matches']>1
    assert actual[0]['scene_id']=='one' and actual[0]['source_start']==0
    assert actual[0]['weight']==360 and actual[0]['duration']==12
    validate_ranges(actual,records)
    report=read(tmp_path/'research/matching.json')
    assert report['continuity_edit'] is True
    assert report['uncoalesced_render_segments']>report['render_segments']==1


def test_default_legacy_matching_retains_diversity_and_separate_jobs(tmp_path):
    fixture(tmp_path,continuity=False)
    match(tmp_path)
    actual=shots(tmp_path)
    assert len(actual)>1 and len({s['asset'] for s in actual})==2
    assert all('coalesced_input_segments' not in s for s in actual)


def test_match_normalizes_inspection_asset_list_to_render_mapping(tmp_path):
    fixture(tmp_path)
    bank=read(tmp_path/'shot-bank.json')
    bank['assets']=[{'source_id':source_id,'record':record} for source_id,record in bank['assets'].items()]
    write_json(tmp_path/'shot-bank.json',bank)

    result=match(tmp_path)

    plan=read(tmp_path/'edit-plan.json')
    assert result['gaps']==0
    assert plan['assets']=={'a':'a.json','b':'b.json'}


def test_match_rejects_duplicate_asset_ids_in_inspection_asset_list(tmp_path):
    fixture(tmp_path)
    bank=read(tmp_path/'shot-bank.json')
    bank['assets']=[{'source_id':'a','record':'a.json'},{'source_id':'a','record':'b.json'}]
    write_json(tmp_path/'shot-bank.json',bank)
    with pytest.raises(ValueError,match='source_id values must be unique'):
        match(tmp_path)


def test_preferred_scene_order_is_stronger_than_bank_order_or_asset_diversity(tmp_path):
    records=fixture(tmp_path,total=7,preferred=['second','first'],scenes=[
        ('generic','b',0,80,['scene']),('first','a',10,14.04,['scene']),('second','a',30,33.04,['scene'])])
    match(tmp_path)
    actual=shots(tmp_path)
    assert [s['scene_id'] for s in actual]==['second','first']
    assert [s['weight'] for s in actual]==[90,120]
    validate_ranges([dict(s,duration=s['weight']/30) for s in actual],records)


def test_mandatory_detail_has_priority_over_preferred_generic_scene(tmp_path):
    fixture(tmp_path,total=6,preferred=['generic'],required=['critical-detail'],scenes=[
        ('generic','a',0,60,['scene']),('detail','b',0,2.04,['critical-detail'])])
    match(tmp_path)
    assert [s['scene_id'] for s in shots(tmp_path)]==['detail','generic']


def test_missing_mandatory_detail_is_not_hidden_by_scene_preference(tmp_path):
    fixture(tmp_path,total=6,preferred=['one'],required=['absent-detail'])
    with pytest.raises(ValueError,match='visual gaps'):match(tmp_path)
    assert not (tmp_path/'edit-plan.json').exists()


def test_short_clause_expands_for_ordered_must_show_tags_when_reviewed_clips_fit(tmp_path):
    fixture(tmp_path,total=5.2,continuity=False,required=['capture','process','result'],scenes=[
        ('capture','a',0,2.1,['scene','capture']),
        ('process','b',0,2.1,['scene','process']),
        ('result','a',4,6.1,['scene','result']),
    ])

    match(tmp_path)

    actual=shots(tmp_path)
    report=read(tmp_path/'research/matching.json')
    assert [shot['scene_id'] for shot in actual]==['capture','process','result']
    assert [row['required_tag'] for row in report['matches']]==['capture','process','result']
    assert all(row['matching_method'].startswith('ordered must_show_tags') for row in report['matches'])
    assert all(shot['weight']>=30 for shot in actual)


def test_short_clause_does_not_force_subsecond_required_tag_cuts(tmp_path):
    fixture(tmp_path,total=3.2,continuity=False,required=['capture','process','result'],scenes=[
        ('capture','a',0,2.1,['scene','capture']),
        ('process','b',0,2.1,['scene','process']),
        ('result','a',4,6.1,['scene','result']),
    ])
    brief=read(tmp_path/'brief.json')
    brief['beats'][0]['original_after']={'scene_id':'pause','source_start':20,'duration':2.4,
        'mode':'immersive','purpose':'fixture original-footage window'}
    write_json(tmp_path/'brief.json',brief)
    timing=read(tmp_path/'voice/timing.json')
    timing.update(total_duration_seconds=5.2,clauses=[{'start':.35,'end':2.65}],
        pause_windows=[{'clause_index':0,'start':2.8,'end':5.2,'duration':2.4,
                        'start_frame':84,'end_frame':156}])
    write_json(tmp_path/'voice/timing.json',timing)
    bank=read(tmp_path/'shot-bank.json')
    bank['scenes'].append({'id':'pause','asset':'b','source_id':'b','source_sha256':read(tmp_path/'b.json')['sha256'],
        'start':20,'end':24.5,'tags':['scene'],'review_note':'Reviewed original window',
        'frame_evidence':['frame.bin'],'credit':'b'})
    write_json(tmp_path/'shot-bank.json',bank)

    with pytest.raises(ValueError,match='visual gaps'):
        match(tmp_path)

    gaps=read(tmp_path/'research/gaps.json')['gaps']
    assert any(gap.get('reason')=='required_visual_not_shown' and gap.get('tags')==['result'] for gap in gaps)
    assert not (tmp_path/'edit-plan.json').exists()


def test_required_tag_expansion_needs_a_reviewed_scene_for_every_tag(tmp_path):
    scenes=[
        ('capture','a',0,2.1,['scene','capture']),
        ('process','b',0,2.1,['scene','process']),
        ('unreviewed-result','a',4,6.1,['scene','result']),
    ]
    fixture(tmp_path,total=5.2,continuity=False,required=['capture','process','result'],scenes=scenes)
    bank=read(tmp_path/'shot-bank.json')
    bank['scenes'][2].pop('review_note')
    write_json(tmp_path/'shot-bank.json',bank)

    with pytest.raises(ValueError,match='visual gaps'):
        match(tmp_path)

    gaps=read(tmp_path/'research/gaps.json')['gaps']
    assert any(gap.get('reason')=='required_visual_not_shown' and gap.get('tags')==['result'] for gap in gaps)
    assert not (tmp_path/'edit-plan.json').exists()


@pytest.mark.parametrize('tail_frames',[1,9,17,18,29])
def test_no_subsecond_tail_from_partial_reviewed_source_windows(tmp_path,tail_frames):
    # The first free scene supplies 48 frames, then only 48 frames remain in
    # each scene. A naive greedy fill creates a 1..29 frame final fragment.
    total_frames=192+tail_frames
    records=fixture(tmp_path,total=total_frames/30,scenes=[
        (str(i),'a',i*3,i*3+1.64,['scene']) for i in range(8)])
    match(tmp_path)
    actual=shots(tmp_path)
    assert sum(s['weight'] for s in actual)==total_frames
    assert all(s['weight']>=30 for s in actual)
    validate_ranges([dict(s,duration=s['weight']/30) for s in actual],records)


def test_insufficient_unique_source_ranges_emit_gap_instead_of_padding_or_reuse(tmp_path):
    fixture(tmp_path,total=6,scenes=[('one','a',0,2.04,['scene']),('two','a',10,12.04,['scene'])],preferred=['one','two'])
    with pytest.raises(ValueError,match='visual gaps'):match(tmp_path)
    gaps=read(tmp_path/'research/gaps.json')['gaps']
    assert any(g['reason']=='no_unused_matching_visual' and g['seconds']>=2 for g in gaps)
    assert not (tmp_path/'edit-plan.json').exists()


def test_continuity_and_preferences_do_not_bypass_source_duration_budget(tmp_path):
    fixture(tmp_path,total=6,scenes=[('one','a',0,60,['scene'])],preferred=['one'])
    config=read(tmp_path/'episode.json');config['max_source_seconds']=5
    write_json(tmp_path/'episode.json',config)
    with pytest.raises(ValueError,match='visual gaps'):match(tmp_path)
    assert not (tmp_path/'edit-plan.json').exists()


@pytest.mark.parametrize('mutate,error',[
    (lambda b,k:b.update(preferred_scene_ids=['missing']),'exactly one'),
    (lambda b,k:b.update(preferred_scene_ids=['one','one']),'unique list'),
    (lambda b,k:b.update(preferred_scene_ids='one'),'unique list'),
    (lambda b,k:b.update(source_ids=['b']),'allowed supporting'),
    (lambda b,k:b.update(visual_source_ids=['b']),'allowed supporting'),
    (lambda b,k:k['scenes'][0].update(review_note=''),'frame review'),
    (lambda b,k:k['scenes'][0].update(frame_evidence=[]),'frame review'),
    (lambda b,k:k['scenes'][0].update(frame_evidence=['missing.jpg']),'frame missing'),
    (lambda b,k:k['scenes'][0].update(source_sha256='changed'),'verified source bytes'),
    (lambda b,k:k['scenes'][0].update(end=121),'outside reviewed'),
    (lambda b,k:k['scenes'][0].update(start='NaN'),'outside reviewed'),
])
def test_invalid_preferred_scene_cannot_bypass_review_or_source_scope(tmp_path,mutate,error):
    fixture(tmp_path,preferred=['one'])
    brief=read(tmp_path/'brief.json');bank=read(tmp_path/'shot-bank.json')
    mutate(brief['beats'][0],bank)
    write_json(tmp_path/'brief.json',brief);write_json(tmp_path/'shot-bank.json',bank)
    with pytest.raises(ValueError,match=error):match(tmp_path)
    assert not (tmp_path/'edit-plan.json').exists()


def test_original_source_reservation_is_never_crossed_by_continuity(tmp_path):
    records=fixture(tmp_path,total=12,scenes=[('all','a',0,60,['scene']),('original','a',3,6,['moment'])])
    brief=read(tmp_path/'brief.json');beat=brief['beats'][0]
    beat['original_after']=dict(scene_id='original',source_start=3,duration=3,mode='immersive',purpose='Review full action')
    brief['beats'].append({k:v for k,v in beat.items() if k!='original_after'})
    write_json(tmp_path/'brief.json',brief)
    write_json(tmp_path/'voice/timing.json',dict(total_duration_seconds=12,
        clauses=[dict(start=.35,end=1.8),dict(start=5.1,end=11.5)],
        pause_windows=[dict(clause_index=0,start=2,end=5,duration=3,start_frame=60,end_frame=150)]))
    match(tmp_path)
    actual=shots(tmp_path)
    originals=[s for s in actual if s.get('mode')=='immersive']
    assert len(originals)==1 and originals[0]['source_start']==3 and originals[0]['duration']==3
    assert all(s['source_start']+s['weight']/30<=3.00001 or s['source_start']>=5.99999
               for s in actual if s.get('mode')!='immersive')
    validate_ranges([dict(s,duration=s['weight']/30) for s in actual],records)
