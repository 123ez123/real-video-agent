import pytest

from real_video_agent.minute_pipeline import subtitles, validate_ranges


def shot(start=0, duration=2, asset='a'):
    return dict(kind='video', asset=asset, source_start=start, duration=duration, review_note='sampled')


def test_same_content_under_another_asset_cannot_repeat():
    assets={k:dict(sha256='identical', duration_seconds=10) for k in ('a','alias')}
    with pytest.raises(ValueError, match='Repeated'):
        validate_ranges([shot(),shot(1,asset='alias')],assets)
    assert validate_ranges([shot(),shot(2,asset='alias')],assets)['identical']==[(0,2),(2,4)]


@pytest.mark.parametrize('start,duration', [(-1,2),(9,2),(0,0),(0,-1),(float('nan'),2),(0,float('inf'))])
def test_invalid_source_ranges_are_rejected(start,duration):
    with pytest.raises(ValueError):
        validate_ranges([shot(start,duration)],{'a':dict(sha256='x',duration_seconds=10)})


def test_subtitles_use_provider_word_times_after_silence(tmp_path):
    timing={'clauses':[{'text':'先看，再做。','start':0,'end':5,'words':[
        dict(char_start=0,char_end=2,start=.4,end=1.2),
        dict(char_start=3,char_end=5,start=3,end=4.6)]}]}
    rows=subtitles(timing,tmp_path)
    assert [(r['start'],r['end']) for r in rows]==[(.4,1.2),(3,4.6)]
    assert '00:00:03,000 --> 00:00:04,600' in (tmp_path/'subtitles.srt').read_text(encoding='utf-8')
