import shutil
import wave

import numpy as np
import pytest


def _ffmpeg():
    ffmpeg = shutil.which('ffmpeg')
    ffprobe = shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('FFmpeg and ffprobe are required for media-clock regression')
    return ffmpeg, ffprobe


def _make_color(path, *, timescale, color):
    from real_video_agent.minute_pipeline import run, intermediate_video_options

    ffmpeg, _ = _ffmpeg()
    run([
        ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i',
        f'color=c={color}:s=160x90:r=30:d=0.3', '-vf', 'settb=1/90000,setpts=N*3000',
        '-an', *intermediate_video_options(), '-video_track_timescale', str(timescale), path,
    ])


def test_normalize_remotion_clock_before_concat(tmp_path):
    """A 1/90000 Remotion clock must remain 0.3s on the pipeline 1/15360 clock."""
    from real_video_agent.chapter_motion import normalize_clip
    from real_video_agent.minute_pipeline import run, probe, intermediate_video_options

    ffmpeg, _ = _ffmpeg()
    raw = tmp_path / 'remotion-90000.mp4'
    normalized = tmp_path / 'normalized.mp4'
    canonical = tmp_path / 'canonical-15360.mp4'
    concat_list = tmp_path / 'concat.txt'
    output = tmp_path / 'joined.mp4'
    _make_color(raw, timescale=90000, color='red')
    _make_color(canonical, timescale=15360, color='blue')

    normalize_clip(raw, normalized)
    assert probe(normalized)['streams'][0]['time_base'] == '1/15360'
    concat_list.write_text(
        f"file '{normalized.as_posix()}'\nfile '{canonical.as_posix()}'\n",
        encoding='utf-8',
    )
    run([ffmpeg, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', concat_list,
         *intermediate_video_options(), '-video_track_timescale', '15360', output])
    metadata = probe(output)
    assert metadata['streams'][0]['time_base'] == '1/15360'
    assert float(metadata['format']['duration']) == pytest.approx(0.6, abs=0.04)
    run([ffmpeg, '-v', 'error', '-i', output, '-f', 'null', '-'])


def _write_pcm16(path, samples):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(np.asarray(samples, dtype='<i2').tobytes())


def _title_fixture(tmp_path):
    return {
        'project': tmp_path,
        'timing': {'start_offset': 0, 'chapter_title_windows': [
            {'before_clause': 2, 'start': 1.0, 'end': 1.5, 'start_frame': 30, 'end_frame': 45},
        ]},
        'shots': [{'kind': 'chapter_title', 'clause': 2, 'start_frame': 30, 'end_frame': 45}],
    }


def test_title_audio_gate_rejects_pcm_during_card(tmp_path):
    from real_video_agent.chapter_motion import title_audio_checks

    fixture = _title_fixture(tmp_path)
    pcm = np.zeros(96000, dtype=np.int16)
    pcm[48000 + 100] = 1200
    _write_pcm16(tmp_path / 'voice' / 'narration.wav', pcm)
    checks = title_audio_checks(tmp_path, fixture['timing'], [], fixture['shots'])
    assert checks['chapter_titles_yield_narration'] is False


def test_title_audio_gate_rejects_frame_mismatch_and_caption_overlap(tmp_path):
    from real_video_agent.chapter_motion import title_audio_checks

    fixture = _title_fixture(tmp_path)
    _write_pcm16(tmp_path / 'voice' / 'narration.wav', np.zeros(96000, dtype=np.int16))
    wrong_shots = [{'kind': 'chapter_title', 'clause': 2, 'start_frame': 29, 'end_frame': 45}]
    checks = title_audio_checks(tmp_path, fixture['timing'], [], wrong_shots)
    assert checks['chapter_title_frames_bound'] is False
    overlap = [{'start': 1.25, 'end': 1.75}]
    checks = title_audio_checks(tmp_path, fixture['timing'], overlap, fixture['shots'])
    assert checks['chapter_titles_no_captions'] is False
