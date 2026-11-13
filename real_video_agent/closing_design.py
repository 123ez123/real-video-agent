"""Small evidence-bound closing keywords, independent of topic or episode."""
import math

from PIL import Image, ImageColor, ImageDraw


ORIGINAL_MODES={'original','immersive','quote','silent_demo'}


def draw_takeaway(image,shot,font_factory,palette):
    """Draw optional keywords in the existing upper title band; return layout.

    ``font_factory(size, bold)`` supplies the renderer's real font. The image is
    modified only after all content, measured glyphs and bounds are validated.
    Bounds describe the overlay, not a claim that source subjects were detected.
    Original-sound windows remain unobstructed by this commentary overlay.
    """
    if shot.get('mode') in ORIGINAL_MODES:
        return dict(enabled=False,bounds=None,items=[],reason='original_sound_window')
    values=shot.get('takeaway')
    if values is None or values==[]:
        return dict(enabled=False,bounds=None,items=[],reason='no_takeaway')
    if not isinstance(values,list) or not 1<=len(values)<=3:
        raise ValueError('Takeaway must be a list of one to three short keywords')
    if any(not isinstance(value,str) or not value.strip() or len(value.strip())>8 or not value.isprintable() for value in values):
        raise ValueError('Each takeaway must be printable, nonempty and at most 8 characters')
    if image.mode not in ('RGB','RGBA'):
        raise ValueError('Takeaway requires an RGB or RGBA image')
    width,height=image.size;left=70;top=185;bottom=239;right=width-70
    if height<=bottom or right<=left:
        raise ValueError('Takeaway title band is outside the image bounds')
    measure=ImageDraw.Draw(image);number_font=font_factory(20,True);label_font=font_factory(30,True)
    items=[];x=left
    for index,value in enumerate(values,1):
        label=value.strip();number=f'{index:02d}'
        nb=measure.textbbox((0,0),number,font=number_font)
        lb=measure.textbbox((0,0),label,font=label_font)
        nw,nh=math.ceil(nb[2]-nb[0]),math.ceil(nb[3]-nb[1])
        lw,lh=math.ceil(lb[2]-lb[0]),math.ceil(lb[3]-lb[1])
        if nw<=0 or lw<=0 or min(nh,lh)<=0 or max(nh,lh)>bottom-top-12:
            raise ValueError('Takeaway measured glyph height exceeds the reserved title band')
        item_width=18+nw+12+lw+18
        if x+item_width>right:
            raise ValueError(f'Takeaway row exceeds available measured width ({right-left}px); shorten the keywords')
        number_x=x+18;label_x=number_x+nw+12
        number_y=top+(bottom-top-nh)//2;label_y=top+(bottom-top-lh)//2
        items.append(dict(number=number,label=label,bounds=[x,top,x+item_width,bottom],
                          number_bounds=[number_x,number_y,number_x+nw,number_y+nh],
                          label_bounds=[label_x,label_y,label_x+lw,label_y+lh],
                          number_origin=[number_x-nb[0],number_y-nb[1]],
                          label_origin=[label_x-lb[0],label_y-lb[1]]))
        x+=item_width+18
    # Parse all colors before drawing too, so malformed themes leave no partial
    # keywords on the supplied image.
    try:
        accent=ImageColor.getcolor(palette['accent'],'RGBA')
        white=ImageColor.getcolor(palette['white'],'RGBA')
        background=ImageColor.getcolor(palette.get('bg','#101113'),'RGBA')[:3]+(176,)
    except (KeyError,TypeError,ValueError) as exc:
        raise ValueError('Takeaway palette needs valid accent and white colors') from exc
    layer=Image.new('RGBA',image.size,(0,0,0,0));draw=ImageDraw.Draw(layer)
    for item in items:
        draw.rounded_rectangle(item['bounds'],radius=9,fill=background)
        draw.text(item['number_origin'],item['number'],font=number_font,fill=accent)
        draw.text(item['label_origin'],item['label'],font=label_font,fill=white)
    composed=Image.alpha_composite(image.convert('RGBA'),layer)
    image.paste(composed if image.mode=='RGBA' else composed.convert('RGB'))
    return dict(enabled=True,bounds=[left,top,items[-1]['bounds'][2],bottom],items=items,
                safe_region=[left,top,right,240],label_font_size=30,number_font_size=20,
                note='Measured overlay bounds in the upper title band; source-subject visibility still needs visual review')
