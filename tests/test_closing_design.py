import pytest
from PIL import Image,ImageChops

from real_video_agent.closing_design import draw_takeaway
from real_video_agent.minute_pipeline import font


PALETTE=dict(accent='#d1fe17',white='#f1f2ed',bg='#101113')


def image():return Image.new('RGBA',(1920,1080),(0,0,0,0))


def test_three_measured_keywords_fit_only_inside_reserved_title_band():
    im=image();layout=draw_takeaway(im,dict(takeaway=['故事','连续性','细节']),font,PALETTE)
    assert layout['enabled'] is True and len(layout['items'])==3
    assert [item['number'] for item in layout['items']]==['01','02','03']
    assert [item['label'] for item in layout['items']]==['故事','连续性','细节']
    assert 185<=layout['bounds'][1]<layout['bounds'][3]<=240
    assert layout['bounds'][0]==70 and layout['bounds'][2]<=1850
    for item in layout['items']:
        x,y,right,bottom=item['bounds']
        for key in ('number_bounds','label_bounds'):
            a,b,c,d=item[key]
            assert x<a<c<right and y<b<d<bottom
    # All subtitle/credit/source pixels below the narrow title band are intact.
    assert im.crop((0,241,1920,1080)).getbbox() is None
    assert im.crop((0,0,1920,185)).getbbox() is None
    assert 0<im.getpixel((80,205))[3]<255
    colors=im.getcolors(1920*1080)
    assert any(color==(209,254,23,255) for count,color in colors)


def test_layout_uses_actual_glyph_width_instead_of_equal_size_cards():
    im=image();layout=draw_takeaway(im,dict(takeaway=['短','长关键词']),font,PALETTE)
    first,second=layout['items']
    assert second['bounds'][2]-second['bounds'][0]>first['bounds'][2]-first['bounds'][0]
    assert second['bounds'][0]-first['bounds'][2]==18


@pytest.mark.parametrize('shot',[{},dict(takeaway=None),dict(takeaway=[])])
def test_no_takeaway_does_not_call_fonts_or_change_image(shot):
    im=image();before=im.tobytes()
    def never(*args):raise AssertionError('Unused overlay must not request fonts')
    layout=draw_takeaway(im,shot,never,{})
    assert layout['enabled'] is False and layout['bounds'] is None
    assert im.tobytes()==before


@pytest.mark.parametrize('mode',['original','immersive','quote'])
def test_original_sound_has_no_takeaway_overlay(mode):
    im=image();before=im.tobytes()
    layout=draw_takeaway(im,dict(mode=mode,takeaway=['完整台词','原声']),font,PALETTE)
    assert layout['enabled'] is False and layout['reason']=='original_sound_window'
    assert im.tobytes()==before


@pytest.mark.parametrize('values',[
    'Not a list',(),[''],['   '],['123456789'],['a\nb'],['a\tb'],['a',None],['1','2','3','4'],
])
def test_invalid_keyword_content_is_rejected_before_painting(values):
    im=image();before=im.tobytes()
    with pytest.raises(ValueError,match='Takeaway|takeaway'):
        draw_takeaway(im,dict(takeaway=values),font,PALETTE)
    assert im.tobytes()==before


def test_valid_eight_character_labels_that_exceed_actual_width_are_not_clipped():
    im=Image.new('RGBA',(640,1080),(0,0,0,0));before=im.tobytes()
    with pytest.raises(ValueError,match='exceeds available measured width'):
        draw_takeaway(im,dict(takeaway=['一二三四五六七八']*3),font,PALETTE)
    assert im.tobytes()==before


def test_unexpected_font_metrics_are_rejected_before_painting():
    im=image();before=im.tobytes()
    with pytest.raises(ValueError,match='glyph height exceeds'):
        draw_takeaway(im,dict(takeaway=['结论']),lambda size,bold:font(100,bold),PALETTE)
    assert im.tobytes()==before


def test_malformed_palette_leaves_image_unchanged():
    im=image();before=im.tobytes()
    with pytest.raises(ValueError,match='palette'):
        draw_takeaway(im,dict(takeaway=['结论']),font,dict(accent='invalid',white='#fff'))
    assert im.tobytes()==before


def test_rgb_compositing_preserves_every_pixel_outside_overlay():
    im=Image.new('RGB',(1920,1080),'#607080');before=im.copy()
    layout=draw_takeaway(im,dict(takeaway=['可验证','有限度']),font,PALETTE)
    changed=ImageChops.difference(before,im).getbbox()
    assert changed and changed[0]>=layout['bounds'][0] and changed[1]>=185 and changed[3]<=240
    assert im.crop((0,241,1920,1080)).tobytes()==before.crop((0,241,1920,1080)).tobytes()
