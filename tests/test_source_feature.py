import json
import subprocess
import wave

import numpy as np
import pytest

from real_video_agent.briefing_preview import sha
from real_video_agent.source_callouts import events
from real_video_agent.source_feature import render


def test_callouts_keep_global_clock_and_reject_overlap():
    note = dict(start=.5, end=1.9, title="测量结果", detail="原片保持播放")
    assert "0:05:00.50,0:05:01.90" in events([note], 2, offset=300)[0]
    with pytest.raises(ValueError, match="intervals"):
        events([note, note], 3)


def test_source_cut_comparison_and_mono_downmix(tmp_path):
    shots = []
    for name, color in [("before", "red"), ("after", "blue")]:
        path = tmp_path/f"{name}.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color={color}:s=120x80:r=25",
                        "-f","lavfi","-i","sine=f=550:r=48000","-t","2","-c:v","libx264","-c:a","aac",path],check=True)
        shots.append(dict(media=path.name,sha256=sha(path),url=f"https://example.com/{name}"))
    base = dict(title="样片", credit="来源", evidence_url="https://example.com/news")
    narration = np.sin(np.arange(72000)*2*np.pi*300/48000)*1500
    with wave.open(str(tmp_path/"voice.wav"),"wb") as f:
        f.setparams((1,2,48000,0,"NONE","not compressed"))
        f.writeframes(narration.astype("<i2").tobytes())
    text = "镜头"
    (tmp_path/"word.json").write_text(json.dumps(dict(text=text,words=[dict(text=text,offset=0,duration=5_000_000)])))
    plan=dict(scope="private-source-feature", brand="AI", shots=[
        dict(**base,**shots[0],kind="native",duration=.32,key="open"),
        dict(**base,**shots[1],kind="footage",key="pair",voice="voice.wav",alignment="word.json",text=text,
             comparison=dict(**shots[0],labels=["前","后"],**{"from":.6}))])
    from real_video_agent.story_review import feature_inputs, fingerprint
    subject = dict(kind='observation', subjects=['测试镜头'])
    plan['story_outline'] = dict(question='原片保留了什么？',opening=text,answer=text,
        observations={'clip':dict(**subject, source=base['evidence_url'],locator='镜头后一秒')},
        sections=[dict(**subject,end=2,quote=text,observation='clip',adds='同期声转旁白')])
    plan['story_signoff'] = dict(verdict='pass',editor_note='测试镜头覆盖原声切换',
                                 sha256=fingerprint(plan,feature_inputs(plan)[0]))
    (tmp_path/"feature.json").write_text(json.dumps(plan))
    target=render(tmp_path)
    report=json.loads((target.parent/"review.json").read_text())
    assert report["streams"]["video_frames"]==48
    assert report["output_sha256"]==sha(target)
    audio=subprocess.check_output(["ffmpeg","-v","error","-i",target,"-vn","-ac","1","-f","f32le","-"])
    assert np.mean(np.frombuffer(audio,dtype="<f4")**2) > .001
    # The shot fade runs before the voice starts, without changing the cut length.
    with wave.open(str(target.parent/"audio.wav"),"rb") as master:
        master.setpos(round(.32 * 48_000))
        beginning=np.frombuffer(master.readframes(1_200),dtype="<i2").reshape(-1,2) / 32768
    assert np.max(np.abs(beginning[:960])) < .025
    assert np.sqrt(np.mean(beginning[960:]**2)) > .08


def test_packaging_warning_counts_adjacent_cards_and_resets_at_footage():
    from real_video_agent.source_feature import FPS, long_packaging_runs
    def shot(key, kind, seconds):
        return dict(key=key, kind=kind, frames=seconds * FPS)
    shots = [shot("a", "chart", 5), shot("demo", "footage", 2),
             shot("b", "chart", 3), shot("c", "chart", 3)]
    assert long_packaging_runs(shots) == [{"shots": ["b", "c"], "seconds": 6}]
