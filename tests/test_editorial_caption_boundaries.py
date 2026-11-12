from real_video_agent.minute_pipeline import captions_avoid_windows


def test_touching_original_window_is_not_an_overlap_from_float_roundoff():
    assert captions_avoid_windows([{'start':58.36666666666666,'end':59}],
                                 [{'start':51.06666666666667,'end':58.36666666666667}])


def test_real_caption_overlap_is_rejected():
    assert not captions_avoid_windows([{'start':58.36,'end':59}],
                                     [{'start':51.06666666666667,'end':58.36666666666667}])
