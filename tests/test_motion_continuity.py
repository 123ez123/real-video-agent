"""Real frame regressions: splitting a still must not alter its motion clock."""
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageDraw
import pytest

from real_video_agent.download_support import digest
from real_video_agent.minute_pipeline import assign_motion_groups, capture_plane, graphic, still_motion_filter


def render_pixels(image, frames, *, group_frames=None, offset=0):
    size=Image.open(image).size
    args=['ffmpeg','-v','error','-loop','1','-framerate','30','-i',str(image),
          '-vf',still_motion_filter(group_frames or frames,offset_frames=offset,size=size),
          '-frames:v',str(frames),'-f','rawvideo','-pix_fmt','rgb24','-threads','1','-']
    result=subprocess.run(args,capture_output=True,timeout=60,check=True)
    return np.frombuffer(result.stdout,dtype=np.uint8).reshape(frames,size[1],size[0],3)


@pytest.fixture
def poster(tmp_path):
    im=Image.new('RGB',(320,180),'#080e16');d=ImageDraw.Draw(im)
    d.rectangle((25,35,120,145),fill='white')
    for x in range(10,310,23):d.line((x,10,x,170),fill='#ff6244',width=2)
    p=tmp_path/'source.png';im.save(p);return p


@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='real FFmpeg integration requires ffmpeg')
@pytest.mark.parametrize('parts',[(1,29,31,30),(30,30,31),(7,)*13])
def test_segmented_render_equals_unbroken_render_every_frame(poster,parts):
    total=sum(parts);whole=render_pixels(poster,total);segments=[];offset=0
    for count in parts:
        segments.append(render_pixels(poster,count,group_frames=total,offset=offset));offset+=count
    combined=np.concatenate(segments)
    assert np.array_equal(whole,combined), 'A segmentation boundary changed the actual screenshot pixels'
    assert np.mean(np.abs(whole[0].astype(float)-whole[-1]))>1, 'Still must actually animate'
    # Check the smoothest and the largest changes, not just segment endpoints.
    deltas=np.abs(np.diff(whole.astype(float),axis=0)).mean(axis=(1,2,3))
    assert deltas.max()<5.0  # <2% of full pixel range, including dense colored edges


def make_shot(poster,start,stop,clause=0,kind='video',summary='原帖中文摘要'):
    return dict(kind=kind,start_frame=start,end_frame=stop,clause=clause,
                community_capture=dict(path=str(poster),sha256=digest(poster),summary=summary,
                    author='Original author',date='2026-11-13'))


def test_same_capture_crosses_clauses_without_reset_or_geometry_change(poster):
    shots=[make_shot(poster,0,29),make_shot(poster,29,60,1,summary='较长摘要'*10),make_shot(poster,60,91,2)]
    assign_motion_groups(shots)
    assert [s['motion_offset_frames'] for s in shots]==[0,29,60]
    assert {s['motion_group_frames'] for s in shots}=={91}
    assert len({capture_plane(s).size for s in shots})==1
    assert len({s['motion_group_id'] for s in shots})==1


def test_layout_change_and_noncontiguous_reappearance_start_new_motion(poster):
    shots=[make_shot(poster,0,30),make_shot(poster,30,60,kind='document'),make_shot(poster,70,100,kind='document')]
    assign_motion_groups(shots)
    assert [s['motion_offset_frames'] for s in shots]==[0,0,0]
    assert len({s['motion_group_id'] for s in shots})==3


def test_capture_tampering_rejected_before_render(poster):
    shot=make_shot(poster,0,30);Image.new('RGB',(320,180),'blue').save(poster)
    with pytest.raises(ValueError,match='changed'):assign_motion_groups([shot])


@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='real FFmpeg integration requires ffmpeg')
def test_push_in_preserves_all_original_edges(poster,tmp_path):
    im=Image.new('RGB',(320,180),'white');d=ImageDraw.Draw(im)
    d.rectangle((0,0,319,179),outline='#ff0000',width=10);im.save(poster)
    shot=make_shot(poster,0,31);assign_motion_groups([shot]);plane=capture_plane(shot)
    # Keep this test lightweight while exercising the production safe inset.
    plane.thumbnail((320,180));path=tmp_path/'plane.png';plane.save(path)
    frames=render_pixels(path,31)
    for frame in (frames[0],frames[-1]):
        red=(frame[:,:,0]>180)&(frame[:,:,1]<70)&(frame[:,:,2]<70)
        ys,xs=np.where(red)
        assert xs.min()>0 and xs.max()<frame.shape[1]-1
        assert ys.min()>0 and ys.max()<frame.shape[0]-1
        assert red[frame.shape[0]//2].sum()>4 and red[:,frame.shape[1]//2].sum()>4


def test_chrome_contains_no_embedded_capture_and_stays_same(poster,tmp_path):
    shot=make_shot(poster,0,30);shot.update(phase='证据',headline='测试',credit='来源：原作者')
    p=tmp_path/'chrome.png';graphic(shot,0,1,p,screenshot_layer=False)
    chrome=np.array(Image.open(p))
    # Entire screenshot plane is background, hence its animation cannot move title/credit.
    assert tuple(chrome[400,150])==(8,14,22,244)
    assert chrome[109:174,70:500,3].max()>0


@pytest.mark.parametrize('frames,offset',[(0,0),(-1,0),(30,-1),(30,30),(1.5,0),(30,.5)])
def test_invalid_motion_clock_fails(frames,offset):
    with pytest.raises(ValueError):still_motion_filter(frames,offset_frames=offset)


def test_legacy_dynamic_alpha_geometry_is_not_silently_used():
    with pytest.raises(ValueError,match='opaque'):still_motion_filter(30,alpha=True)


@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='real FFmpeg integration requires ffmpeg')
def test_title_entrance_does_not_fade_source_or_screenshot(poster,tmp_path):
    from real_video_agent.minute_pipeline import headline_graphic, video_composite_filter
    shot=make_shot(poster,0,60)
    shot.update(phase='证据',headline='原帖实测',headline_accent='实测',credit='来源：原作者',headline_enter=True)
    assign_motion_groups([shot])
    chrome=tmp_path/'chrome.png';title=tmp_path/'title.png';plane_path=tmp_path/'plane.png'
    graphic(shot,0,1,chrome,screenshot_layer=False,headline_layer=False)
    headline_graphic(shot,title);plane=capture_plane(shot);plane.save(plane_path)
    args=['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=1920x1080:r=30']
    for path in (chrome,plane_path,title):args+=['-loop','1','-framerate','30','-i',str(path)]
    args+=['-filter_complex',video_composite_filter(shot,still_motion_filter(60,size=plane.size)),
           '-map','[out]','-frames:v','5','-f','rawvideo','-pix_fmt','rgb24','-threads','1','-']
    result=subprocess.run(args,capture_output=True,timeout=60,check=True)
    frames=np.frombuffer(result.stdout,dtype=np.uint8).reshape(5,1080,1920,3)
    assert np.array_equal(frames[0,30:90,60:500],frames[-1,30:90,60:500]), 'Brand chrome must not flash'
    assert np.array_equal(frames[0,400:600,1200:1500],frames[-1,400:600,1200:1500]), 'Source must not fade'
    assert frames[0,400:500,200:400].mean()>30, 'Evidence is already visible on first frame'
    assert np.abs(frames[0,109:174,70:400].astype(float)-frames[-1,109:174,70:400]).mean()>2
