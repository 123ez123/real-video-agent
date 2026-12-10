import pytest
from real_video_agent.briefing_recut import validate

def plan():
    return dict(channel='EZ', script='大家好，我是 EZ', captions='EZ', frames=240,
        shots=[dict(story=1,end_frame=240,kind='footage',observation='camera follows presenter',
                    source_url='https://example.org/launch')])

def test_source_footage_is_counted():
    assert validate(plan())['static_ratio'] == 0

@pytest.mark.parametrize('location',['script','captions','channel'])
def test_misnamed_host_is_rejected(location):
    p=plan()
    p[location]='我是 EJ' if location == 'script' else 'EJ'
    with pytest.raises(ValueError,match='identity'):validate(p)

def test_switching_cards_does_not_reset_static_hold():
    p=plan()
    shot=p['shots'][0]
    p['shots']=[dict(shot,end_frame=80,kind='still'),dict(shot,end_frame=150,kind='plate'),shot]
    with pytest.raises(ValueError,match='five'):validate(p)

def test_delivery_rejects_unreviewed_or_changed_export(tmp_path):
    from real_video_agent.briefing_recut import verify
    from real_video_agent.briefing_preview import sha, write
    cut=tmp_path/'cut.mp4'
    cut.write_bytes(b'example')
    write(tmp_path/'cut.json',plan())
    receipt=dict(renderer='real_video_agent.briefing_recut',output_sha256=sha(cut),
                 plan_sha256=sha(tmp_path/'cut.json'))
    write(tmp_path/'cut-receipt.json',receipt)
    review=dict(verdict='fail',reviewer='independent editor',output_sha256=sha(cut),
                branding_observation='title checked',footage_observation='action checked',
                audio_observation='final mix checked')
    write(tmp_path/'cut-review.json',review)
    with pytest.raises(ValueError,match='independent'):verify(tmp_path,cut)
    review['verdict']='pass'
    write(tmp_path/'cut-review.json',review)
    assert verify(tmp_path,cut)['status']=='reviewed_private_cut'
    receipt['viewer_review_required'] = True
    write(tmp_path/'cut-receipt.json',receipt)
    with pytest.raises(ValueError,match='full playback with sound'):verify(tmp_path,cut)
    review['viewer_review'] = dict(watched_with_sound=True,
        opening_observation='00:01 identifies the launch',
        audiovisual_observation='00:02 shows the feature described in the narration',
        logic_observation='00:04 distinguishes the demo from availability',
        ending_observation='00:07 states the impact on editing')
    write(tmp_path/'cut-review.json',review)
    assert verify(tmp_path,cut)['status']=='reviewed_private_cut'
    cut.write_bytes(b'changed file')
    with pytest.raises(ValueError,match='must match'):verify(tmp_path,cut)
