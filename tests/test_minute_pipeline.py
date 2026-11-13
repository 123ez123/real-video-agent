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


def test_fish_subtitles_keep_punctuation_with_measured_words(tmp_path):
    text='「先看。」！？  再做。'
    timing=dict(provider='fish',clauses=[dict(text=text,start=0,end=5,words=[
        dict(char_start=1,char_end=3,start=.4,end=1.2),
        dict(char_start=9,char_end=11,start=3,end=4.6)]),
        dict(text='！？   ',start=5,end=6,words=[])])
    rows=subtitles(timing,tmp_path,limit=4)
    assert rows==[dict(text='「先看。」！？',start=.4,end=1.2),dict(text='再做。',start=3,end=4.6)]
    assert '00:00:03,000 --> 00:00:04,600\n再做。' in (tmp_path/'subtitles.srt').read_text(encoding='utf-8')


def test_fish_subtitles_never_split_a_measured_word_to_fit_caption_limit(tmp_path):
    timing=dict(provider='fish',clauses=[dict(text='看Seedance。',start=0,end=5,words=[
        dict(char_start=0,char_end=1,start=.4,end=1.2),
        dict(char_start=1,char_end=9,start=1.4,end=4.6)])])
    rows=subtitles(timing,tmp_path,limit=4)
    assert rows==[dict(text='看Seedance。',start=.4,end=4.6)]


@pytest.mark.parametrize('words',[[],[dict(char_start=0,char_end=1,start=.4,end=1.2)],
                                  [dict(char_start=0,char_end=2,start=1.2,end=.4)]])
def test_fish_subtitles_reject_missing_or_invalid_spoken_timestamps(tmp_path,words):
    timing=dict(provider='fish',clauses=[dict(text='先看。',start=0,end=5,words=words)])
    with pytest.raises(ValueError,match='Fish subtitle .*timestamps'):
        subtitles(timing,tmp_path)
    assert not (tmp_path/'subtitles.srt').exists()
