"""Cut-point review includes sparse movement and retained real production frames.

The six original-source checks run when the local Carbon/Blender investigation
artifacts exist. Those third-party screenshots are intentionally not in Git.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import pytest

from real_video_agent.review_evidence import boundary_score

ROOT=Path(__file__).resolve().parents[1]
EVIDENCE=ROOT/'runs/blender-cinematic/research/motion-repro'


def sparse_post(offset=0):
    # Explicit test artwork, not a purported screenshot or third-party quote.
    im=Image.new('RGB',(800,500),(245,247,241));d=ImageDraw.Draw(im)
    d.rectangle((100+offset,150,119+offset,249),fill=(21,32,46))
    return np.asarray(im)


def test_sparse_ten_pixel_reset_is_not_diluted_by_blank_post():
    before=sparse_post();after=sparse_post(10)
    result=boundary_score([before,before,after,after])
    assert result['mean_passed'], 'This is the counterexample the old mean-only detector misses'
    assert not result['sparse_edge_passed']
    assert not result['passed']
    assert result['failure_reasons']==['sparse_edge_boundary_change']


def test_steady_motion_is_not_a_boundary_reset():
    result=boundary_score([sparse_post(x) for x in (0,1,2,3)])
    assert result['passed']


def test_small_codec_noise_and_single_pixel_speckle_do_not_trigger():
    rng=np.random.default_rng(9);base=sparse_post().astype(np.int16)
    frames=[np.clip(base+rng.integers(-2,3,base.shape),0,255).astype(np.uint8) for _ in range(4)]
    frames[2][20,20]=255
    assert boundary_score(frames)['passed']


@pytest.mark.parametrize('boundary,size',[(450,(582,444)),(497,(582,444)),(1258,(1600,350))])
def test_actual_old_carbon_screenshot_jump_is_rejected(boundary,size):
    paths=[EVIDENCE/f'{n}.png' for n in range(boundary-2,boundary+2)]
    if not all(p.exists() for p in paths):pytest.skip('Retained local production screenshots unavailable')
    w,h=size
    arrays=[np.asarray(Image.open(p).convert('RGB').crop((60,330,60+w,330+h))) for p in paths]
    report=boundary_score(arrays)
    assert not report['passed']
    assert report['boundary_top_mad']>190
    assert report['boundary_mad']>15


@pytest.mark.parametrize('boundary',[450,497,1258])
def test_actual_corrected_compressed_screenshot_motion_passes(boundary):
    paths=[EVIDENCE/f'smooth-{boundary}-{i}.png' for i in range(4)]
    if not all(p.exists() for p in paths):pytest.skip('Retained local production screenshots unavailable')
    report=boundary_score([np.asarray(Image.open(p).convert('RGB')) for p in paths])
    assert report['passed'],report
    assert report['boundary_mad']<1.0


@pytest.mark.parametrize('arrays',[[np.zeros((10,10))]*3,[np.zeros((0,10))]*4,[np.full((10,10),np.nan)]*4,
                                  [np.zeros((10,10))]*3+[np.zeros((10,11))]])
def test_invalid_frames_do_not_receive_pass(arrays):
    with pytest.raises(ValueError):boundary_score(arrays)
