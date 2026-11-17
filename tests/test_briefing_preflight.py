"""Synthetic local probes never represent provider or output verification."""
import json
import pytest
from real_video_agent import briefing_preflight as p


@pytest.fixture
def passing(monkeypatch):
    for name in ('_dependencies', '_voice', '_credentials', '_font', '_ffmpeg'):
        monkeypatch.setattr(p, name, lambda: None)


def test_pass_is_not_production_or_provider_approval(passing):
    report=p.inspect()
    assert report['status']=='local_prerequisites_passed'
    for k in ('end_to_end_complete','provider_authentication_verified','network_verified',
              'sources_verified','actual_listening_verified','actual_visual_review_verified','scheduled','published'):
        assert report[k] is False


@pytest.mark.parametrize('name', ['_dependencies','_voice','_credentials','_font','_ffmpeg'])
def test_failure_is_bounded_sanitized_and_does_not_skip_remaining_checks(passing,monkeypatch,name):
    def fail():raise RuntimeError('secret-key-do-not-log')
    monkeypatch.setattr(p,name,fail)
    report=p.inspect()
    assert report['status']=='local_prerequisites_blocked' and len(report['checks'])==5
    assert len(report['blocked_checks'])==1
    assert 'secret-key-do-not-log' not in json.dumps(report)


def test_real_credential_check_does_not_call_synthesis(monkeypatch):
    from real_video_agent import fish_voice as f
    monkeypatch.setattr(f,'api_key',lambda:'synthetic-do-not-report')
    monkeypatch.setattr(f,'synthesize',lambda *a,**kw:pytest.fail('No external action'))
    assert p._credentials() is None


@pytest.mark.parametrize('missing', ['libx264','aac','libmp3lame','ass'])
def test_codec_and_filter_capabilities_not_just_binary_presence(monkeypatch,missing):
    enc='\n'.join(' V..... '+x+' description' for x in ('libx264','aac','libmp3lame') if x!=missing)
    filt='' if missing=='ass' else ' ... ass V->V subtitle filter'
    monkeypatch.setattr(p,'_command',lambda args:enc if args[-1]=='-encoders' else filt if args[-1]=='-filters' else 'version')
    with pytest.raises(ValueError):p._ffmpeg()


def test_all_media_capabilities_present(monkeypatch):
    monkeypatch.setattr(p,'_command',lambda args:' V..... libx264 description\n A..... aac description\n A..... libmp3lame description\n ... ass V->V subtitle filter')
    p._ffmpeg()


def test_checks_real_entry_modules_without_requiring_unused_edge_provider(monkeypatch):
    calls=[]
    def load(name):
        calls.append(name)
        if name=='edge_tts':raise ModuleNotFoundError('Unused provider')
    monkeypatch.setattr(p.importlib,'import_module',load)
    p._dependencies()
    assert 'edge_tts' not in calls
    assert {'real_video_agent.briefing_workflow','real_video_agent.audio_workflow',
            'real_video_agent.briefing_film','real_video_agent.briefing_continuous_motion'} <= set(calls)


def test_missing_entry_module_blocks_current_environment(passing,monkeypatch):
    def missing():raise ModuleNotFoundError('missing-source')
    monkeypatch.setattr(p,'_dependencies',missing)
    assert p.inspect()['blocked_checks']==['python_dependencies']
