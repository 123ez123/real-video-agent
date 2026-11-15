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
    assert ''.join(row['text'] for row in rows)=='看Seedance。'
    assert rows[-1]==dict(text='Seedance。',start=1.4,end=4.6)
    assert rows[0]['start']==.4 and rows[0]['end']==1.2


@pytest.mark.parametrize('words',[[],[dict(char_start=0,char_end=1,start=.4,end=1.2)],
                                  [dict(char_start=0,char_end=2,start=1.2,end=.4)]])
def test_fish_subtitles_reject_missing_or_invalid_spoken_timestamps(tmp_path,words):
    timing=dict(provider='fish',clauses=[dict(text='先看。',start=0,end=5,words=words)])
    with pytest.raises(ValueError,match='Fish subtitle .*timestamps'):
        subtitles(timing,tmp_path)
    assert not (tmp_path/'subtitles.srt').exists()


def test_video_headline_has_local_contrast_on_white_footage(tmp_path):
    from PIL import Image
    from real_video_agent.minute_pipeline import headline_graphic
    target=tmp_path/'title.png'
    headline_graphic(dict(kind='video',headline='明亮办公界面',theme='electric_lime'),target)
    overlay=Image.open(target)
    composed=Image.alpha_composite(Image.new('RGBA',overlay.size,'white'),overlay)
    assert max(composed.getpixel((62,125))[:3])<50
    assert composed.getpixel((1000,400))[:3]==(255,255,255)


def test_caption_wrap_keeps_quantities_and_units_together():
    from real_video_agent.minute_pipeline import caption_chunks
    original='七千多名知识工作者参加的六个月实验发现，邮件时间减少。'
    rows=caption_chunks(original,14)
    assert ''.join(rows)==original
    assert any('六个月' in row for row in rows)
    assert not any(row.startswith('月') for row in rows)


def test_lexical_captions_keep_chinese_words_and_short_tails():
    from real_video_agent.minute_pipeline import caption_chunks
    for original,unit in [('研究的是早期工具和特定办公人群，','人群'),('不能只看生成按钮按下去的那一刻。','那一刻'),('不是AI一定让人过劳的因果证明。','证明'),('但不会自动让上班族更轻松。','轻松')]:
        rows=caption_chunks(original,14,lexical=True)
        assert ''.join(rows)==original
        assert any(unit in row for row in rows)


def test_takeaway_footage_stays_below_text_without_crop():
    from real_video_agent.minute_pipeline import source_video_filter
    graph=source_video_filter(dict(kind='video',takeaway=['净时间','验收']))
    assert 'scale=1760:610' in graph and ':260:color=' in graph
    assert 'crop=' not in graph
def test_source_background_blur_alias_and_unknown_style():
    from real_video_agent.minute_pipeline import source_video_filter
    import pytest
    assert source_video_filter({'background_style': 'blur'}) == source_video_filter({'background_style': 'blurred_source'})
    assert 'boxblur=' in source_video_filter({'background_style': 'blur'})
    assert 'boxblur=' not in source_video_filter({'background_style': 'black'})
    with pytest.raises(ValueError, match='Unknown source background'):
        source_video_filter({'background_style': 'blurred_typo'})
