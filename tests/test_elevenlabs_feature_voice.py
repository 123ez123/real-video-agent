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


def test_video_preparation_uses_channel_voice_and_reuses_aligned_cache(tmp_path, monkeypatch):
    import asyncio
    import json
    import numpy as np
    from real_video_agent import channel_voice, minute_voice

    calls = []

    def synthesize(config, output):
        calls.append(config)
        samples = .12 * np.sin(2 * np.pi * 170 * np.arange(48_000 * 6) / 48_000)
        # Quiet sound before and after the reported word boundary must survive.
        samples[:9_600] *= .008
        samples[-9_600:] *= .008
        minute_voice.write_wav(output, samples)
        return [{'text': '测', 'offset': 2_400_000, 'duration': 54_000_000}]

    monkeypatch.setattr(channel_voice, 'synthesize', synthesize)
    script = dict(channel_voice.video_voice_config(), clauses=['测'], timing_mode='natural')
    (tmp_path / 'script.json').write_text(json.dumps(script))
    timing = asyncio.run(minute_voice.prepare(tmp_path))
    asyncio.run(minute_voice.prepare(tmp_path))
    assert len(calls) == 1
    assert calls[0]['voice'] == '13SIKAkwMEHYXyDYdGRl'
    assert calls[0]['model'] == 'eleven_v4'
    assert calls[0]['tempo'] == 1.2
    report = json.loads((tmp_path / 'voice' / 'delivery-review.json').read_text())
    assert report['provider'] == 'elevenlabs' and report['rate'] == 1.2
    narration = minute_voice.read_wav(tmp_path / 'voice' / 'narration.wav')
    decoded = minute_voice.read_wav(tmp_path / 'voice' / '000.wav')
    assert len(narration) == len(decoded) == 48_000 * 6
    np.testing.assert_allclose(narration, decoded, atol=1 / 32768)
    word = timing['clauses'][0]['words'][0]
    assert word['raw_start'] == pytest.approx(.24)
    assert word['raw_end'] == pytest.approx(5.64)
