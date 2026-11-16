"""Offline checks for the timestamped free Fish synthesis route."""

import asyncio
import base64
import io
import json
from pathlib import Path
import wave

import pytest

from real_video_agent import fish_voice, minute_voice
from real_video_agent.download_support import write_json
from real_video_agent.episode import compile_brief, read


VOICE_ID = '1' * 32


def fish_script(**overrides):
    script = dict(voice_provider='fish', fish_voice_id=VOICE_ID, timing_mode='natural',
                  clauses=['AI 演示。', '看见了。'], prosody=['hook', 'verdict'])
    script.update(overrides)
    return script


def wav_bytes(seconds):
    audio = io.BytesIO()
    with wave.open(audio, 'wb') as stream:
        stream.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x12\x12' * round(seconds * 48000))
    return audio.getvalue()


def sse(audio, seq, offset, duration, words):
    alignment = None if words is None else dict(audio_duration=duration, segments=[
        dict(text=text, start=start, end=end) for text, start, end in words])
    event = dict(audio_base64=base64.b64encode(audio).decode(), chunk_seq=seq,
                 chunk_audio_offset_sec=offset, alignment=alignment)
    return b'event: message\ndata: ' + json.dumps(event).encode() + b'\n\n'


def test_timestamp_stream_keeps_latest_snapshot_and_measured_split_offsets():
    audio = wav_bytes(2)
    stream = io.BytesIO(
        sse(audio[:4096], 0, 0, 0, None)
        + sse(audio[4096:8192], 0, 0, .2, [('AI', .04, .18)])
        + sse(audio[8192:65536], 0, 0, .9, [('ai', .04, .34), ('先', .5, .72)])
        + sse(audio[65536:], 1, .9, 1.1, [('看', .11, .45), ('完', .45, .94)]))
    returned, words = fish_voice._read_stream(stream, 'AI 先。看完！')
    assert returned == audio
    assert [(w['text'], w['char_start'], w['char_end']) for w in words] == [
        ('AI', 0, 2), ('先', 3, 4), ('看', 5, 6), ('完', 6, 7)]
    assert [w['offset'] for w in words] == [400000, 5000000, 10100000, 13500000]
    assert [w['duration'] for w in words] == [3000000, 2200000, 3400000, 4900000]


@pytest.mark.parametrize('suffix', ['儿', '兒'])
def test_erhua_suffix_extends_the_text_of_the_measured_syllable(suffix):
    audio = wav_bytes(1)
    stream = io.BytesIO(sse(audio, 0, 0, 1, [('玩', .08, .32), (suffix, .32, .32), ('吧', .40, .72)]))
    _, words = fish_voice._read_stream(stream, f'玩{suffix}，吧。')
    assert [(w['text'], w['char_start'], w['char_end'], w['offset'], w['duration']) for w in words] == [
        (f'玩{suffix}', 0, 2, 800000, 2400000), ('吧', 3, 4, 4000000, 3200000)]
    assert words[0]['attached_suffix']['offset'] == 3200000


@pytest.mark.parametrize(('text', 'segments'), [
    ('儿时', [('儿', 0, 0), ('时', 0, .5)]),
    ('玩、儿', [('玩', .08, .32), ('儿', .32, .32)]),
    ('玩儿', [('玩', .08, .32), ('儿', .56, .56)]),
    ('玩吧', [('玩', .08, .32), ('吧', .32, .32)]),
    ('玩儿儿', [('玩', .08, .32), ('儿', .32, .32), ('儿', .32, .32)]),
])
def test_detached_or_unrelated_zero_length_timestamp_still_fails(text, segments):
    with pytest.raises(fish_voice.FishVoiceError, match='alignment'):
        fish_voice._read_stream(io.BytesIO(sse(wav_bytes(1), 0, 0, 1, segments)), text)


@pytest.mark.parametrize('collapsed', ['一', '一两'])
def test_collapsed_interior_characters_keep_both_measured_neighbors(collapsed):
    segments = [('第', .08, .32), *((char, .32, .32) for char in collapsed), ('个', .32, .56), ('人', .64, .88)]
    _, words = fish_voice._read_stream(io.BytesIO(sse(wav_bytes(1), 0, 0, 1, segments)), f'第{collapsed}个人。')
    assert [(w['text'], w['offset'], w['duration']) for w in words] == [
        (f'第{collapsed}个', 800000, 4800000), ('人', 6400000, 2400000)]
    assert [w['text'] for w in words[0]['collapsed_segments']] == list(collapsed)
    assert all(w['offset'] == 3200000 for w in words[0]['collapsed_segments'])


@pytest.mark.parametrize(('text', 'next_start'), [('第、一个', .32), ('第一个', .40)])
def test_collapsed_character_without_two_contiguous_neighbors_still_fails(text, next_start):
    segments = [('第', .08, .32), ('一', .32, .32), ('个', next_start, .60)]
    with pytest.raises(fish_voice.FishVoiceError, match='alignment'):
        fish_voice._read_stream(io.BytesIO(sse(wav_bytes(1), 0, 0, 1, segments)), text)


def test_ordinal_zero_length_before_comma_is_not_assumed_spoken():
    # Regression for a real provider response: 第 0-.16, 一 .16-.16,
    # 腾 .16-.40 in "第一，腾讯". Its clock is contiguous, but the
    # punctuation breaks the two-neighbor text contract. Do not invent time
    # for 一 or silently accept a possibly missing spoken ordinal.
    segments = [('第', 0., .16), ('一', .16, .16), ('腾', .16, .40), ('讯', .40, .56)]
    with pytest.raises(fish_voice.FishVoiceError, match='second adjacent measured neighbor') as error:
        fish_voice._read_stream(io.BytesIO(sse(wav_bytes(1), 0, 0, 1, segments)), '第一，腾讯。')
    assert error.value.category == 'alignment'
    assert error.value.retryable is False
    assert error.value.diagnostic['chunks'][0]['segments'][1] == {
        'text': '一', 'start': .16, 'end': .16}


@pytest.mark.parametrize('zero_in_previous_chunk',[False,True])
def test_collapsed_character_can_share_measured_neighbors_across_sse_chunks(zero_in_previous_chunk):
    audio=wav_bytes(1)
    first=[('第',.08,.32)]
    second=[('个',0,.24),('人',.32,.56)]
    if zero_in_previous_chunk:first.append(('一',.32,.32))
    else:second.insert(0,('一',0,0))
    stream=io.BytesIO(sse(audio[:4096],0,0,.32,first)+sse(audio[4096:],1,.32,.68,second))
    returned,words=fish_voice._read_stream(stream,'第一个人。')
    assert returned==audio
    assert [(w['text'],w['offset'],w['duration']) for w in words]==[
        ('第一个',800000,4800000),('人',6400000,2400000)]
    assert words[0]['collapsed_segments'][0]['offset']==3200000
    # Moving the next measured segment away from that boundary still fails;
    # crossing an SSE chunk is not permission to invent a duration or close gaps.
    bad=[(text,.01 if text=='个' else start,end) for text,start,end in second]
    with pytest.raises(fish_voice.FishVoiceError,match='alignment'):
        fish_voice._read_stream(io.BytesIO(sse(audio[:4096],0,0,.32,first)+
            sse(audio[4096:],1,.32,.68,bad)),'第一个人。')


def test_alignment_failure_preserves_consumed_timestamps_without_secrets_or_audio_and_never_overwrites(tmp_path,monkeypatch):
    audio=wav_bytes(1)
    segments=[('第',.08,.32),('一',.4,.4),('个',.4,.6),('人',.65,.9)]
    event=json.loads(sse(audio,0,0,1,segments).split(b'data: ',1)[1])
    event.update(headers={'Authorization':'Bearer synthetic-secret'},token='synthetic-secret')
    raw=b'event: message\ndata: '+json.dumps(event).encode()+b'\n\n'
    def synthesize(config):
        return fish_voice._read_stream(io.BytesIO(raw),config['text'])
    monkeypatch.setattr(fish_voice,'synthesize',synthesize)
    monkeypatch.setattr(minute_voice,'command',lambda *args:pytest.fail('Failed alignment must not assemble audio'))
    write_json(tmp_path/'script.json',fish_script(clauses=['第一个人。'],prosody=['evidence']))
    with pytest.raises(fish_voice.FishVoiceError,match='Clause 1: Zero-duration') as captured:
        asyncio.run(minute_voice.prepare(tmp_path,allow_free_online=True,retry_complete_alignment=False))
    files=list((tmp_path/'voice').glob('000-fish-alignment-failure-*.json'))
    assert len(files)==1
    original=files[0].read_bytes();doc=json.loads(original)
    assert doc['category']=='alignment' and doc['audio_duration_seconds']==1
    assert doc['clause_number']==1 and doc['narration_text']=='第一个人。'
    assert doc['chunks'][0]['segments']==[{'text':t,'start':s,'end':e} for t,s,e in segments]
    assert doc['chunks'][0]['chunk_audio_offset_sec']==0
    assert all(value not in original.decode('utf-8') for value in ('synthetic-secret','Authorization','headers','audio_base64'))
    snapshot=captured.value.diagnostic;snapshot['chunks'].clear()
    assert captured.value.diagnostic['chunks']  # external edits cannot change the exception snapshot
    with pytest.raises(AttributeError):captured.value.diagnostic={}
    with pytest.raises(fish_voice.FishVoiceError,match='alignment'):
        asyncio.run(minute_voice.prepare(tmp_path,allow_free_online=True,retry_complete_alignment=False))
    assert len(list((tmp_path/'voice').glob('000-fish-alignment-failure-*.json')))==2
    assert files[0].read_bytes()==original
    assert not (tmp_path/'voice/000-fish.wav').exists() and not (tmp_path/'voice/000.json').exists()


@pytest.mark.parametrize('words', [None, [], [('甲', .2, .6)], [('甲', 0, .4), ('乙', .3, .5)],
                                  [('甲', 0, .2), ('丙', .2, .6)], [('甲', 0, .2), ('乙', .2, 1.1)]])
def test_absent_partial_misaligned_and_out_of_order_timing_fails(words):
    audio = wav_bytes(1)
    with pytest.raises(fish_voice.FishVoiceError, match='alignment'):
        fish_voice._read_stream(io.BytesIO(sse(audio, 0, 0, 1, words)), '甲乙。')


def test_split_chunk_without_timestamps_fails_even_with_full_script_in_first_chunk():
    audio = wav_bytes(2)
    stream = io.BytesIO(sse(audio[:4096], 0, 0, 1, [('甲乙', .1, .9)])
                        + sse(audio[4096:], 1, 1, 1, None))
    with pytest.raises(fish_voice.FishVoiceError, match='missing'):
        fish_voice._read_stream(stream, '甲乙。')


@pytest.mark.parametrize(('status', 'category', 'attempts'), [
    (401, 'credentials', 1), (402, 'free_unavailable', 1), (403, 'access', 1),
    (404, 'not_found', 1), (422, 'request', 1), (429, 'rate_limit', 3), (503, 'service', 1), (500, 'service', 1), (408, 'service', 1), (425, 'service', 1)])
def test_retry_is_bounded_and_never_changes_model(monkeypatch, status, category, attempts):
    config = fish_voice.synthesis_config(fish_script(), '文字', {'intent': 'turn'})
    calls, waits = [], []

    def rejected(request_config, key):
        calls.append(request_config['model'])
        raise fish_voice._http_failure(status, '2' if status == 429 else None)

    monkeypatch.setattr(fish_voice, 'api_key', lambda: 'offline-key')
    monkeypatch.setattr(fish_voice, '_request', rejected)
    monkeypatch.setattr(fish_voice.time, 'sleep', waits.append)
    with pytest.raises(fish_voice.FishVoiceError, match=category):
        fish_voice.synthesize(config)
    assert calls == [fish_voice.FREE_MODEL] * attempts
    assert len(waits) == attempts - 1
    if status == 429:
        assert waits == [2, 2]


@pytest.mark.parametrize('overrides', [dict(voice_provider='automatic'), dict(fish_model='s2.1-pro'),
                                      dict(fish_voice_id=''), dict(prosody=['hook', {'intent':'turn', 'rate':'+10%'}]),
                                      dict(prosody=['hook', {'intent':'turn', 'emphasis':'无此短语'}])])
def test_invalid_fish_configuration_fails_before_network(tmp_path, monkeypatch, overrides):
    write_json(tmp_path/'script.json', fish_script(**overrides))
    monkeypatch.setattr(fish_voice, 'synthesize', lambda config: pytest.fail('Unexpected synthesis request'))
    with pytest.raises(ValueError):
        asyncio.run(minute_voice.prepare(tmp_path, allow_free_online=True))


def test_prepare_uses_real_boundaries_and_binds_cache_to_voice_and_style(tmp_path, monkeypatch):
    audio = wav_bytes(3)
    calls = []

    def synthesize(config):
        calls.append(config)
        units, _ = fish_voice._text_units(config['text'])
        segments = [(units, .1, 2.8)]
        return fish_voice._read_stream(io.BytesIO(sse(audio, 0, 0, 3, segments)), config['text'])

    def decode(args):
        assert '-af' not in args
        Path(args[-1]).write_bytes(audio)

    monkeypatch.setattr(fish_voice, 'synthesize', synthesize)
    monkeypatch.setattr(minute_voice, 'command', decode)

    def prepare(script):
        write_json(tmp_path/'script.json', script)
        return asyncio.run(minute_voice.prepare(tmp_path, allow_free_online=True))

    first = prepare(fish_script(prosody=['hook', {'intent': 'verdict', 'emphasis': '见'}]))
    assert [c['request_text'] for c in calls] == ['[excited]AI 演示。', '[confident]看[emphasis]见了。']
    assert first['provider'] == 'fish' and first['tempo_ratio'] == 1.0
    assert first['clauses'][0]['words'][0]['start'] == pytest.approx(.45)
    assert first['clauses'][0]['words'][0]['end'] == pytest.approx(3.15)
    assert (tmp_path/'voice/narration.wav').read_bytes() == (tmp_path/'voice/narration-raw.wav').read_bytes()
    prepare(fish_script(prosody=[{'intent':'hook', 'gap_seconds':.22}, {'intent': 'verdict', 'emphasis': '见'}]))
    assert len(calls) == 2
    prepare(fish_script(prosody=['turn', {'intent': 'verdict', 'emphasis': '见'}]))
    assert len(calls) == 3 and calls[-1]['request_text'] == '[curious]AI 演示。'
    prepare(fish_script(fish_voice_id='2' * 32))
    assert len(calls) == 5 and all(call['voice'] == '2' * 32 for call in calls[-2:])
    cache = read(tmp_path/'voice/000.json')
    cache['boundaries'][0]['offset'] += 5
    write_json(tmp_path/'voice/000.json', cache)
    prepare(fish_script(fish_voice_id='2' * 32))
    assert len(calls) == 6


def test_fixed_fish_does_not_use_tempo_to_fit_requested_duration():
    data = fish_script(timing_mode='fixed')
    assert minute_voice.retiming_plan(data, 57)['tempo_ratio'] == 1
    with pytest.raises(ValueError, match='normal speed'):
        minute_voice.retiming_plan(data, 59)


def test_compile_brief_passes_fish_config_and_delivery_without_edge_keys(tmp_path):
    research = tmp_path/'research'
    research.mkdir()
    write_json(tmp_path/'episode.json', dict(voice_provider='fish', fish_voice_id=VOICE_ID, timing_mode='natural'))
    write_json(research/'evidence.json', dict(sources=[dict(id='source', url='https://example.org/evidence',
        author='Author', title='Title', kind='primary', summary='Summary', retrieved_at='2026-11-13',
        tool_reference='test fixture', original_page_read=True)]))
    write_json(research/'selection.json', dict(selected=dict(id='topic')))
    beats = [dict(text=f'第{i}段', tags=['source'], source_ids=['source']) for i in range(8)]
    beats[-1]['delivery'] = dict(intent='verdict', emphasis='7')
    write_json(tmp_path/'brief.json', dict(topic_id='topic', beats=beats, title='Title', editorial_note='Note'))
    compile_brief(tmp_path)
    script = read(tmp_path/'script.json')
    assert script['voice_provider'] == 'fish' and script['fish_voice_id'] == VOICE_ID
    assert script['fish_model'] == fish_voice.FREE_MODEL
    assert script['prosody'][0] == 'hook' and script['prosody'][-1] == beats[-1]['delivery']
    assert not {'voice', 'rate', 'pitch'} & set(script)


def complete_rejected_alignment():
    try:
        fish_voice._read_stream(io.BytesIO(sse(wav_bytes(1),0,0,1,
            [('第',.08,.32),('一',.4,.4),('个',.4,.6),('人',.65,.9)])), '第一个人。')
    except fish_voice.FishVoiceError as exc:
        return exc
    pytest.fail('Fixture must be rejected')


def test_bounded_alignment_retry_succeeds_and_preserves_evidence(tmp_path,monkeypatch):
    config={'text':'第一个人。'}
    calls=[]
    def synthesize(c):
        calls.append(c)
        if len(calls)==1:raise complete_rejected_alignment()
        return b'valid-result', ['validated-boundary']
    monkeypatch.setattr(fish_voice,'synthesize',synthesize)
    result=asyncio.run(minute_voice._fish_clause(config,tmp_path,0))
    assert result==(b'valid-result',['validated-boundary']) and len(calls)==2
    assert len(list(tmp_path.glob('*failure*.json')))==1
    assert len(list(tmp_path.glob('*retry*.json')))==1
    assert not (tmp_path/'000.json').exists()  # marker is not a successful cache


def test_bounded_alignment_retry_exhaustion_survives_restart(tmp_path,monkeypatch):
    calls=[]
    def synthesize(c):
        calls.append(c);raise complete_rejected_alignment()
    monkeypatch.setattr(fish_voice,'synthesize',synthesize)
    for _ in range(2):
        with pytest.raises(fish_voice.FishVoiceError):
            asyncio.run(minute_voice._fish_clause({'text':'第一个人。'},tmp_path,0))
    assert len(calls)==2
    assert len(list(tmp_path.glob('*failure*.json')))==2


def test_alignment_retry_crash_reservation_is_not_replayed(tmp_path,monkeypatch):
    calls=[]
    def synthesize(c):
        calls.append(c)
        if len(calls)==1:raise complete_rejected_alignment()
        raise RuntimeError('simulated crash with unknown outcome')
    monkeypatch.setattr(fish_voice,'synthesize',synthesize)
    with pytest.raises(RuntimeError):
        asyncio.run(minute_voice._fish_clause({'text':'第一个人。'},tmp_path,0))
    with pytest.raises(fish_voice.FishVoiceError,match='budget already reserved'):
        asyncio.run(minute_voice._fish_clause({'text':'第一个人。'},tmp_path,0))
    assert len(calls)==2


@pytest.mark.parametrize('kind',['credentials','network','missing','incomplete','mismatch'])
def test_alignment_retry_rejects_unsafe_or_incomplete_failures(tmp_path,monkeypatch,kind):
    error=complete_rejected_alignment();doc=error.diagnostic
    if kind in ('credentials','network'):error=fish_voice.FishVoiceError(kind,'Synthetic failure')
    elif kind=='missing':error=fish_voice.FishVoiceError('alignment','No diagnostic')
    else:
        if kind=='incomplete':doc['received_chunk_sequences'].append(1)
        if kind=='mismatch':doc['narration_text']='不同文本'
        error=fish_voice.FishVoiceError('alignment','Rejected',diagnostic=doc)
    calls=[]
    def synthesize(c):calls.append(c);raise error
    monkeypatch.setattr(fish_voice,'synthesize',synthesize)
    with pytest.raises(fish_voice.FishVoiceError):
        asyncio.run(minute_voice._fish_clause({'text':'第一个人。'},tmp_path,0))
    assert len(calls)==1 and not list(tmp_path.glob('*retry*.json'))


@pytest.mark.parametrize('category',['network','timeout','service'])
def test_unknown_outcome_never_retries_even_with_legacy_retryable_flag(monkeypatch, category):
    config=fish_voice.synthesis_config(fish_script(), '文字', {'intent':'turn'})
    calls=[]
    def uncertain(*args):
        calls.append(1)
        raise fish_voice.FishVoiceError(category,'Unknown outcome',retryable=True)
    monkeypatch.setattr(fish_voice,'api_key',lambda:'offline-key')
    monkeypatch.setattr(fish_voice,'_request',uncertain)
    monkeypatch.setattr(fish_voice.time,'sleep',lambda _:pytest.fail('Unknown outcome must not sleep/retry'))
    with pytest.raises(fish_voice.FishVoiceError):fish_voice.synthesize(config)
    assert calls==[1]


def test_streamed_rate_limit_is_not_a_safe_rejection():
    stream=[b'data: {"error":"limited","status_code":429}\n',b'\n']
    with pytest.raises(fish_voice.FishVoiceError) as error:
        fish_voice._read_stream(stream,'文字')
    assert not error.value.retryable
