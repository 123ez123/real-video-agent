"""Real FFmpeg timing regression; compares rendered evidence pixels, not strings."""
import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image,ImageChops,ImageDraw
import pytest

from real_video_agent.minute_pipeline import still_motion_filter,video_composite_filter,intermediate_video_options


pytestmark=pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg timing integration requires ffmpeg and ffprobe')
SIZE=(256,144)
FRAMES=4


def run(args):
    result=subprocess.run([str(a) for a in args],capture_output=True,timeout=90)
    assert result.returncode==0,result.stderr.decode('utf-8','replace')[-3000:]
    return result.stdout


def assets(root,fps):
    source=root/'source.mp4'
    run(['ffmpeg','-v','error','-y','-f','lavfi','-i',f'testsrc2=size=320x180:rate={fps}',
         '-t','1.4','-an','-c:v','libx264','-preset','ultrafast','-threads','1',source])
    plane=Image.new('RGB',SIZE,'white');draw=ImageDraw.Draw(plane)
    # Dense static vertical edges expose even a one-frame phase advance.
    for x in range(3,SIZE[0]-3,5):draw.rectangle((x,10,x+1,SIZE[1]-10),fill='black')
    draw.rectangle((30,50,210,80),fill='#d1fe17');plane.save(root/'plane.png')
    Image.new('RGBA',(1920,1080),(0,0,0,0)).save(root/'chrome.png')
    return source


def reference(root,offset,count=FRAMES):
    dest=root/f'reference-{offset}';dest.mkdir()
    motion=still_motion_filter(31,offset_frames=offset,size=SIZE)
    run(['ffmpeg','-v','error','-y','-loop','1','-framerate','30','-i',root/'plane.png',
         '-vf',motion,'-frames:v',count,'-threads','1',dest/'%02d.png'])
    return [Image.open(p).convert('RGB') for p in sorted(dest.glob('*.png'))]


def composite(root,source,seek,offset, *, broken=False):
    dest=root/f'composite-{offset}-{int(broken)}';dest.mkdir()
    shot=dict(kind='video',community_capture={'source_id':'fixture'},headline_enter=False)
    motion=still_motion_filter(31,offset_frames=offset,size=SIZE)
    graph=video_composite_filter(shot,motion)
    if broken:
        # Re-introduce the known clock defect only inside this test's graph.
        graph=graph.replace(',setpts=PTS-STARTPTS[v]','[v]')
    graph+=f';[out]split=2[encoded][pixels];[pixels]crop={SIZE[0]}:{SIZE[1]}:60:330[roi]'
    movie=dest/'composite.mp4'
    run(['ffmpeg','-v','error','-y','-ss',seek,'-i',source,
         '-loop','1','-framerate','30','-i',root/'chrome.png',
         '-loop','1','-framerate','30','-i',root/'plane.png',
         '-loop','1','-framerate','30','-i',root/'chrome.png',
         '-filter_complex',graph,'-map','[encoded]','-frames:v',FRAMES,
         *intermediate_video_options(),movie,
         '-map','[roi]','-frames:v',FRAMES,'-fps_mode','passthrough','-threads','1',dest/'%02d.png'])
    metadata=json.loads(run(['ffprobe','-v','error','-show_streams','-of','json',movie]))
    images=[Image.open(p).convert('RGB') for p in sorted(dest.glob('*.png'))]
    decoded=dest/'decoded';decoded.mkdir()
    run(['ffmpeg','-v','error','-i',movie,'-vf',f'crop={SIZE[0]}:{SIZE[1]}:60:330',
         '-frames:v',FRAMES,'-fps_mode','passthrough','-threads','1',decoded/'%02d.png'])
    encoded_images=[Image.open(p).convert('RGB') for p in sorted(decoded.glob('*.png'))]
    return images,float(metadata['streams'][0]['start_time']),encoded_images


@pytest.mark.parametrize('fps,seek',[('24',.8),('30',.01),('30000/1001',.01)])
def test_seeked_source_fps_cannot_consume_the_evidence_plane_before_its_frame_clock(tmp_path,fps,seek):
    source=assets(tmp_path,fps)
    # Two separately rendered source clips must retain the same absolute
    # evidence clock as one uninterrupted reference, including their boundary.
    expected=reference(tmp_path,0,FRAMES*2)
    first,start_a,decoded_a=composite(tmp_path,source,seek,0)
    second,start_b,decoded_b=composite(tmp_path,source,seek,FRAMES)
    assert start_a==start_b==0
    assert len(first)==len(second)==FRAMES
    assert all(ImageChops.difference(a,b).getbbox() is None for a,b in zip(first+second,expected))
    # Production options must preserve the actual intermediate bitstream, not
    # just the pre-encoder PNG branch. A return to lossy CRF breaks this check.
    assert len(decoded_a)==len(decoded_b)==FRAMES
    assert all(ImageChops.difference(a,b).getbbox() is None for a,b in zip(decoded_a+decoded_b,expected))


def test_output_cfr_does_not_repair_missing_source_clock_reset(tmp_path):
    source=assets(tmp_path,'24');expected=reference(tmp_path,0)
    broken,start,decoded=composite(tmp_path,source,.8,0,broken=True)
    # Output CFR normalizes timestamps, but cannot undo evidence frames
    # already consumed by the source clock before compositing.
    assert start==0
    assert len(broken)==len(decoded)==FRAMES
    assert any(ImageChops.difference(a,b).getbbox() is not None for a,b in zip(broken,expected))
    assert any(ImageChops.difference(a,b).getbbox() is not None for a,b in zip(decoded,expected))
