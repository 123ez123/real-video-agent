import numpy as np
from real_video_agent.briefing_motion_style import metrics


def test_static_and_subtitle_only_are_not_visual_motion():
    data=np.zeros((24,40,60,3),dtype=np.uint8)
    assert 'long_freeze' in metrics(data)['errors']
    for i in range(24):data[i,36:,:,0]=i*10
    result=metrics(data)
    assert result['subtitle_region_excluded'] and 'long_freeze' in result['errors']


def test_obvious_repeated_animation_and_flash_alarm():
    cycle=np.zeros((4,40,60,3),dtype=np.uint8)
    for i in range(4):cycle[i,:,i*10:i*10+5,:]=80
    result=metrics(np.tile(cycle,(6,1,1,1)))
    assert 'obvious_short_loop' in result['errors']
    flash=np.zeros((20,40,60,3),dtype=np.uint8);flash[::2]=255
    assert 'repeated_high_contrast_flashes' in metrics(flash)['errors']


def test_motion_numbers_are_never_aesthetic_approval():
    a=np.zeros((24,40,60,3),dtype=np.uint8)
    for i in range(24):a[i,:,i:i+5,:]=100
    result=metrics(a)
    assert not result['errors']
    assert result['aesthetic_review_passed'] is False and result['semantic_motion_verified'] is False


def test_new_policy_rejects_missing_pending_static_and_declaration_only():
    import pytest
    from real_video_agent.briefing_film import require_continuous_motion
    plan={'shots':[]}
    require_continuous_motion(plan)  # historical project compatibility
    with pytest.raises(ValueError):require_continuous_motion(plan,required=True)
    plan.update(dynamic_policy={'max_static_ratio':.2},continuous_motion_policy={'scope':'continuous-narrative-motion','independent_visual_review':'required','style_status':'pending','style_confirmation_note':'test'})
    with pytest.raises(ValueError):require_continuous_motion(plan,required=True)
    plan['continuous_motion_policy']['style_status']='user_confirmed'
    plan['shots']=[{'kind':'screenshot','motion_observation':'particles elsewhere'}]
    with pytest.raises(ValueError):require_continuous_motion(plan,required=True)
    plan['shots']=[{'kind':'video'}]
    with pytest.raises(ValueError):require_continuous_motion(plan,required=True)
    plan['shots'][0]['motion_observation']='Observed request progressing into a confirmation panel'
    require_continuous_motion(plan,required=True)


def test_fallback_fixed_seed_real_frame_motion_and_title_readability():
    from real_video_agent.briefing_style_fallback import frame
    a=np.asarray(frame(2.5));b=np.asarray(frame(3.0))
    assert np.array_equal(a,np.asarray(frame(2.5)))
    assert np.abs(a.astype(float)-b).mean()>.1
    initial=np.asarray(frame(0));settled=np.asarray(frame(1.5))
    assert (initial.min(axis=2)>200).sum()<(settled.min(axis=2)>200).sum()


def test_fallback_source_is_not_modified_and_hash_mismatch_stops(tmp_path):
    import pytest
    from PIL import Image
    from real_video_agent.briefing_style_fallback import frame,render
    source=Image.new('RGB',(960,540),'blue');before=source.tobytes()
    assert frame(6,source).size==(1280,720)
    assert source.tobytes()==before
    path=tmp_path/'source';path.write_bytes(b'not-media')
    with pytest.raises(ValueError,match='Source changed'):render(path,'bad',tmp_path/'out')


def test_source_panel_and_label_fade_in_without_first_frame_white_jump():
    from PIL import Image
    from real_video_agent.briefing_style_fallback import frame
    source=Image.new('RGB',(960,540),'white')
    frames=[np.asarray(frame(n/25,source if n>=100 else None),dtype=float) for n in range(96,109)]
    luma=np.array([x.mean() for x in frames])
    # 3.96 -> 4.00 remains background-only at alpha 0, instead of a white rectangle.
    assert abs(luma[4]-luma[3])<2
    assert np.abs(np.diff(luma)).max()<12
    # The evidence panel becomes fully visible after its 0.28-second entrance.
    assert frames[11][250:400,550:750].mean()>240
