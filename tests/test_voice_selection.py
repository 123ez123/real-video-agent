import json

import pytest

from real_video_agent.voice_selection import selected_voice_config


def selection(**changes):
    data=dict(voice_provider='fish', fish_model='s2.1-pro-free',
              fish_voice_id='41aafb356afe4d46925ab37fbb588c79', speed=1.0)
    data.update(changes)
    return data


def test_selected_voice_config_returns_current_free_fish_voice():
    config=selected_voice_config()
    assert config==dict(voice_provider='fish', fish_model='s2.1-pro-free',
                        fish_voice_id='41aafb356afe4d46925ab37fbb588c79',
                        voice_profile='expressive_natural')


@pytest.mark.parametrize('data', [
    selection(voice_provider='edge-tts'),
    selection(fish_model='s2.1-pro'),
    selection(fish_voice_id='not-a-fish-voice'),
    selection(speed=1.01),
    selection(speed=True),
    dict(voice_provider='fish', fish_voice_id='41aafb356afe4d46925ab37fbb588c79', speed=1.0),
    dict(voice_provider='fish', fish_model='s2.1-pro-free', speed=1.0),
    dict(voice_provider='fish', fish_model='s2.1-pro-free', fish_voice_id='41aafb356afe4d46925ab37fbb588c79'),
])
def test_invalid_current_selection_fails_closed(tmp_path, data):
    path=tmp_path/'selected-narrator.json'
    path.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError,match='selected narrator'):
        selected_voice_config(path)


def test_missing_selection_fails_clearly_without_edge_fallback(tmp_path):
    with pytest.raises(ValueError,match='selected narrator'):
        selected_voice_config(tmp_path/'missing.json')


def test_malformed_selection_fails_clearly(tmp_path):
    path=tmp_path/'selected-narrator.json'
    path.write_text('{broken',encoding='utf-8')
    with pytest.raises(ValueError,match='selected narrator'):
        selected_voice_config(path)
