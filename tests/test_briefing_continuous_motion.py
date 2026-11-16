import numpy as np
import pytest
from PIL import Image,ImageDraw
from real_video_agent.briefing_continuous_motion import background,decorate_board,render_board


def test_invalid_clock():
    for t in (-1,float('nan'),float('inf'),200):
        with pytest.raises(ValueError):background(t,100)


def test_unmodified_text_and_source_overlay():
    board=Image.new('RGB',(1280,720),(17,22,28));d=ImageDraw.Draw(board)
    d.rectangle((50,20,400,50),fill=(209,254,23))
    first=decorate_board(board,5,120);last=decorate_board(board,6,120)
    assert np.array_equal(np.asarray(first)[20:51,50:401],np.asarray(board)[20:51,50:401])
    assert not np.array_equal(np.asarray(first),np.asarray(last))
    source=Image.new('RGB',(500,400),'white')
    first.paste(source,(390,100));last.paste(source,(390,100))
    assert np.array_equal(np.asarray(first)[100:500,390:890],np.asarray(source))
    assert np.array_equal(np.asarray(last)[100:500,390:890],np.asarray(source))


def test_absolute_clock_has_no_sentence_restart():
    board=Image.new('RGB',(320,180),(17,22,28))
    # split shot's first frame equals unsplit sequence at the same absolute time
    assert decorate_board(board,40,120).tobytes()==decorate_board(board,35+5,120).tobytes()
    assert decorate_board(board,40,120).tobytes()!=decorate_board(board,0,120).tobytes()


def test_persistent_hold_motion_and_no_flash():
    frames=[np.asarray(background(t,600,(320,180))).astype(float) for t in (10,10.04,15,50,80,100,200)]
    assert all(np.abs(a-b).sum()>0 for a,b in zip(frames,frames[1:]))
    # adjacent-frame light movement must not be a full-frame bright cut
    assert np.abs(frames[1]-frames[0]).mean()<1


def test_render_refuses_overwrite(tmp_path):
    p=tmp_path/'board.png';Image.new('RGB',(320,180),(17,22,28)).save(p)
    target=tmp_path/'test.mp4';target.write_bytes(b'preserve')
    with pytest.raises(ValueError):render_board(p,target,1,0,10)
    assert target.read_bytes()==b'preserve'


def test_mechanism_completed_result_does_not_freeze_background():
    from real_video_agent.briefing_motion import frame,state
    spec={'mechanism':'sequence','step_seconds':1}
    assert state(spec,20)['done'] and state(spec,21)['done']
    a=np.asarray(frame(spec,20,absolute_start=60,program_duration=120))
    b=np.asarray(frame(spec,21,absolute_start=60,program_duration=120))
    assert np.any(a!=b)
    # The completed result itself remains intact, not a fake repeated process.
    assert state(spec,20)==state(spec,21)


def test_kinetic_summary_spec_and_semantic_phases():
    from real_video_agent.briefing_motion import validate,state,frame
    spec={'mechanism':'kinetic_summary','labels':['发布了什么','实际能做什么','适合谁用'],'title':'先看能力，再看边界'}
    validate(spec)
    assert [state(spec,t)['phase'] for t in [0,1.5,3]]==[0,1,2]
    assert state(spec,5)['done']
    assert len({frame(spec,t).tobytes() for t in [.1,.5,1,1.5,2,2.6,3,4,5]})==9
    for change in ({'title':''},{'title':'a'*15},{'title':'bad\ntext'},{'rework':False}):
        with pytest.raises(ValueError):validate(dict(spec,**change))
    with pytest.raises(ValueError):validate({'mechanism':'sequence','title':'not allowed'})


def test_long_program_visible_motion_stays_outside_evidence():
    board=Image.new('RGB',(1280,720),(17,22,28))
    ImageDraw.Draw(board).rectangle((40,80,1239,599),fill=(240,240,240))
    frames=[np.asarray(decorate_board(board,t,600)) for t in (60,61,62)]
    for frame in frames:
        assert np.array_equal(frame[80:600,40:1240],np.asarray(board)[80:600,40:1240])
    # Travel is in visible presentation rails, not subtitles, moving source UI,
    # or a progress dot whose speed tends to zero for long programmes.
    assert np.abs(frames[0][80:600,:35].astype(float)-frames[1][80:600,:35]).mean() > .5


def test_inspection_node_is_neutral_question_not_success_tick():
    from real_video_agent.briefing_motion import frame
    from PIL import ImageFont
    from real_video_agent.font_resolver import resolve_font
    for mechanism in ('sequence','flow_check'):
        actual=frame({'mechanism':mechanism},0)
        # Assert the authored neutral question-mark pixels are present in the
        # final node. Checking the raster prevents a comment-only regression fix.
        expected=Image.new('RGB',actual.size,'black');draw=ImageDraw.Draw(expected)
        font=ImageFont.truetype(resolve_font(bold=True),54)
        box=draw.textbbox((0,0),'?',font=font);x,y=1050,210
        draw.text((x-draw.textlength('?',font=font)/2,y-(box[3]-box[1])/2-box[1]),'?',font=font,fill='#e8ede7')
        target=np.asarray(expected);mask=np.all(target==(232,237,231),axis=2)
        assert mask.sum()>100
        assert np.array_equal(np.asarray(actual)[mask],target[mask])
        # Old tick's lower-left stroke is outside the question marker.
        assert tuple(np.asarray(actual)[223,1040]) != (232,237,231)
