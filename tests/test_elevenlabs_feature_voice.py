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
