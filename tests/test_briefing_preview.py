import pytest
from real_video_agent.briefing_preview import captions, ass_time, escape

def test_raw_clock_not_production_offset():
 t={'clauses':[{'text':'测试','words':[{'text':'测','char_start':0,'char_end':1,'raw_start':0,'raw_end':.2,'start':.35,'end':.55},{'text':'试','char_start':1,'char_end':2,'raw_start':.2,'raw_end':.5,'start':.55,'end':.85}]}]}
 assert captions(t,.5)==[{'start':0,'end':.5,'text':'测试'}]

def test_invalid_alignment_rejected():
 t={'clauses':[{'text':'字','words':[{'text':'字','char_start':0,'char_end':1,'raw_start':.2,'raw_end':.1}]}]}
 with pytest.raises(ValueError):captions(t,1)

def test_caption_escaping_and_clock():
 assert ass_time(61.25)=='0:01:01.25'
 assert escape('{x}')=='\\{x\\}'
