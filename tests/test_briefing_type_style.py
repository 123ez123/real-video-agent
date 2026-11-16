import numpy as np
import pytest
from PIL import Image
from real_video_agent.briefing_type_style import frame, render


def test_deterministic_supersampled_typography():
    a = frame(3.9)
    assert a.size == (1280,720)
    assert a.tobytes() == frame(3.9).tobytes()
    assert a.tobytes() != frame(2.1).tobytes()


def test_source_is_immutable_and_reading_plane_stable():
    source = Image.new('RGB',(1040,585),(221,121,75))
    before = source.tobytes()
    a, b = frame(7,source), frame(12,source)
    assert source.tobytes() == before
    assert a.crop((130,100,1150,660)).tobytes() == b.crop((130,100,1150,660)).tobytes()


def test_entry_source_fades_during_expansion_not_white_jump():
    source = Image.new('RGB',(1040,585),'white')
    # Source alpha begins at zero, before full-size blue panel can hold.
    assert frame(4.85,source,'legacy','classic').tobytes() == frame(4.85,palette='legacy',motion='classic').tobytes()
    frames = [np.asarray(frame(t,source),dtype=float) for t in (4.84,4.88,4.92,4.96,5.0,5.04,5.08,5.12,5.16,5.2)]
    assert max(abs(b.mean()-a.mean()) for a,b in zip(frames,frames[1:])) < 25
    assert frame(6,source).getpixel((640,360)) == (255,255,255)


def test_source_sha_mismatch_rejected_before_output(tmp_path):
    path=tmp_path/'source.mp4';path.write_bytes(b'not video')
    with pytest.raises(ValueError,match='Source changed'):
        render(path,'bad',tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_old_label_clears_before_new_glyph_reveal():
    # Old blue label is absent when black glyph reveal starts.
    a=np.asarray(frame(2.85))
    region=a[270:398,300:980]
    assert not ((region[:,:,2]>150)&(region[:,:,0]<100)&(region[:,:,1]<140)).any()
    assert frame(3.5).tobytes()!=frame(2.85).tobytes()


@pytest.mark.parametrize('palette',['cobalt','ice','olive','electric_lime'])
def test_palette_only_changes_packaging_not_stable_source(palette):
    source=Image.new('RGB',(1040,585),(211,88,47))
    a=frame(8,source,palette)
    b=frame(8,source,'legacy')
    assert a.crop((128,96,1152,664)).tobytes()==b.crop((128,96,1152,664)).tobytes()
    assert a.getpixel((20,400))!=b.getpixel((20,400))


def test_palette_default_uses_confirmed_lime_and_unknown_rejected(tmp_path):
    assert frame(3.9).tobytes()==frame(3.9,palette='electric_lime').tobytes()
    with pytest.raises(ValueError,match='Unknown palette'):
        render(tmp_path/'missing','bad',tmp_path/'out','unknown')
    assert not (tmp_path/'out').exists()


def test_palette_secondary_text_contrast():
    from real_video_agent.briefing_type_style import palette_colors
    def luminance(rgb):
        rgb=[v/255 for v in rgb]
        v=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in rgb]
        return .2126*v[0]+.7152*v[1]+.0722*v[2]
    for palette in ['cobalt','ice','olive','electric_lime']:
        p=palette_colors(palette);bg=luminance(p['background'])
        for key in ['ink','accent','meta','note','subtitle','footer']:
            fg=luminance(p[key]);ratio=(max(bg,fg)+.05)/(min(bg,fg)+.05)
            assert ratio>=4.5, (palette,key,ratio)



def test_higgsfield_reference_lime_exact_accent():
    from real_video_agent.briefing_type_style import palette_colors
    assert palette_colors("electric_lime")["accent"] == (209,254,23)
    assert palette_colors("electric_lime")["background"] == (19,21,23)


def test_lime_translucent_source_has_neutral_matte_not_green_bleed():
    source=Image.new('RGB',(1040,585),(220,220,220))
    for t in (4.95,17.2,17.5,17.7):
        pixel=frame(t,source,'electric_lime').getpixel((640,500 if t<6 else 360))
        assert max(pixel)-min(pixel)<=5, (t,pixel)


def test_lively_variant_is_confirmed_default_and_classic_remains_available():
    assert frame(1.6,palette='electric_lime').tobytes()==frame(1.6,palette='electric_lime',motion='lively').tobytes()
    assert frame(1.6,palette='electric_lime').tobytes()!=frame(1.6,palette='electric_lime',motion='classic').tobytes()


def test_lively_phone_section_unchanged():
    source=Image.new('RGB',(1040,585),(211,88,47))
    for t in (6,8,12,17.5):
        assert frame(t,source,'electric_lime','lively').tobytes()==frame(t,source,'electric_lime','classic').tobytes()


def test_lively_title_has_reading_hold():
    assert frame(3.9,palette='electric_lime',motion='lively').tobytes()==frame(4.3,palette='electric_lime',motion='lively').tobytes()


def test_lively_rejects_unknown_motion(tmp_path):
    with pytest.raises(ValueError,match='Unknown motion'):
        render(tmp_path/'missing','bad',tmp_path/'out','electric_lime','random')



def test_confirmed_defaults_are_exact_accepted_parameters():
    import inspect
    from real_video_agent.briefing_type_style import DEFAULT_PALETTE, DEFAULT_MOTION
    assert (DEFAULT_PALETTE, DEFAULT_MOTION) == ('electric_lime', 'lively')
    for fn in (frame, render):
        assert inspect.signature(fn).parameters['palette'].default == DEFAULT_PALETTE
        assert inspect.signature(fn).parameters['motion'].default == DEFAULT_MOTION
    for t in (0.4, 1.6, 2.85, 3.9, 5.1, 8, 17.5):
        assert frame(t).tobytes() == frame(t,palette='electric_lime',motion='lively').tobytes()

def test_reference_manifest_is_pinned_not_a_new_film_approval():
    import json
    from pathlib import Path
    m=json.loads((Path(__file__).parents[1]/'docs/approved-mg-reference.json').read_text())
    assert m['output_sha256']=='85bfc37a6caca6e92f6be3e33eb80cb4a9e807c8b094f9dc9b04bf8ef325289b'
    assert m['library']['version']==4
    assert m['approval_scope']=='visual_style_baseline_only'
    assert m['new_output_review_required'] is True
