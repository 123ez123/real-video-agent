import pytest

from real_video_agent.elevenlabs_feature_voice import boundaries


def test_character_timestamps_bind_to_source_text():
    raw = dict(characters=["慢", " " , "走"], character_start_times_seconds=[0, .1, .2],
               character_end_times_seconds=[.1, .2, .35])
    assert boundaries("慢 走", raw) == [
        dict(text="慢", offset=0, duration=1000000),
        dict(text="走", offset=2000000, duration=1500000),
    ]
    with pytest.raises(ValueError):
        boundaries("慢跑", raw)
    raw["character_start_times_seconds"][-1] = 0
    with pytest.raises(ValueError):
        boundaries("慢 走", raw)


def test_clone_profiles_preserve_legacy_payload_and_channel_mandarin_settings():
    from real_video_agent.elevenlabs_feature_voice import request_payload
    assert request_payload('测试', 'eleven_v4', 'my-voice') == dict(
        inputs=[dict(text='测试', voice_id='my-voice')], model_id='eleven_v4', language_code='zh')
    timing = dict(characters=['字'], character_start_times_seconds=[1.2], character_end_times_seconds=[2.4])
    assert boundaries('字', timing, 1.2) == [dict(text='字', offset=10_000_000, duration=10_000_000)]
    legacy = request_payload('测试', 'eleven_multilingual_v2')
    assert 'language_code' not in legacy and legacy['voice_settings']['speed'] == 1.0
    with pytest.raises(ValueError):
        request_payload('测试', 'unknown')
