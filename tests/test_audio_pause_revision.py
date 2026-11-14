import unittest
import numpy as np

from real_video_agent.audio_pause_revision import insert_silence, locate_pauses


class PauseRevisionTests(unittest.TestCase):
    def test_exact_pcm_preservation_and_silence(self):
        original=np.array([17,-32,410,0,75,-190],dtype='<i2')
        points=[{'input_sample':2,'extra_samples':3},{'input_sample':5,'extra_samples':2}]
        output=insert_silence(original,points)
        np.testing.assert_array_equal(output,[17,-32,0,0,0,410,0,75,0,0,-190])
        keep=np.ones(len(output),dtype=bool)
        for p in points: keep[p['output_start_sample']:p['output_end_sample']]=False
        np.testing.assert_array_equal(output[keep],original)

    def test_anchor_rejects_split_word_and_missing_gap(self):
        timing={'clauses':[{'text':'我是EZ，继续。','raw_start':0,'raw_end':1,
                           'words':[{'text':'我是','char_start':0,'char_end':2,'raw_start':0,'raw_end':.2},
                                    {'text':'EZ','char_start':2,'char_end':4,'raw_start':.2,'raw_end':.4},
                                    {'text':'继续','char_start':5,'char_end':7,'raw_start':.6,'raw_end':1}]}]}
        samples=np.zeros(1000,dtype='<i2')
        with self.assertRaisesRegex(ValueError,'splits'):
            locate_pauses(timing,[{'clause_index':0,'after_text':'我','extra_seconds':.5}],samples,1000)
        points=locate_pauses(timing,[{'clause_index':0,'after_text':'我是EZ，','extra_seconds':.5}],samples,1000)
        self.assertTrue(400<points[0]['input_sample']<600)
        timing['clauses'][0]['words'][-1]['raw_start']=.4
        with self.assertRaisesRegex(ValueError,'gap'):
            locate_pauses(timing,[{'clause_index':0,'after_text':'我是EZ，','extra_seconds':.5}],samples,1000)

    def test_rejects_nonquiet_boundary(self):
        timing={'clauses':[{'raw_end':.2},{'raw_start':.4}]}
        with self.assertRaisesRegex(ValueError,'quiet'):
            locate_pauses(timing,[{'clause_index':0,'extra_seconds':.5}],
                          np.full(1000,2000,dtype='<i2'),1000)
