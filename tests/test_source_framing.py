import pytest

from real_video_agent.source_framing import apply_reviewed_crop


def reviewed_shot(**overrides):
    shot = {'source_crop': [0.5, 0, 0.5, 1],
            'source_crop_reviewed': True,
            'footage_label': '创作者原片 · 局部裁切'}
    shot.update(overrides)
    return shot


@pytest.mark.parametrize('crop', [
    [-0.01, 0, 0.5, 1], [0, 0, 0, 1], [0.8, 0, 0.3, 1],
    [0, 0.8, 1, 0.3], [0, 0, float('nan'), 1],
    [0, float('inf'), 1, 1], [False, 0, 1, 1], [0, 0, 1],
])
def test_rejects_out_of_bounds_nonfinite_and_malformed_crops(crop):
    with pytest.raises(ValueError, match='source_crop'):
        apply_reviewed_crop('[0:v]scale=1920:1080[out]', reviewed_shot(source_crop=crop))


def test_rejects_crop_without_explicit_review():
    with pytest.raises(ValueError, match='explicit review'):
        apply_reviewed_crop('[0:v]scale=1920:1080[out]',
                            reviewed_shot(source_crop_reviewed=False, crop_reviewed=False))


@pytest.mark.parametrize('label', ['', '创作者原片 · 完整画面', '原片标注缺失'])
def test_rejects_missing_local_crop_label(label):
    with pytest.raises(ValueError, match='label'):
        apply_reviewed_crop('[0:v]scale=1920:1080[out]',
                            reviewed_shot(footage_label=label))


def test_reviewed_crop_is_applied_before_single_panel_graph_source():
    graph = ('[0:v]split=2[p0][p1];[p0]scale=1920:1080[a];'
             '[p1]scale=1920:1080[b];[a][b]hstack=inputs=2[out]')
    result = apply_reviewed_crop(graph, reviewed_shot())
    assert result.startswith('[0:v]crop=trunc(iw*0.5/2)*2:trunc(ih*1/2)*2:trunc(iw*0.5/2)*2:trunc(ih*0/2)*2[sourcecrop];')
    assert '[sourcecrop]split=2[p0][p1]' in result
    assert result.count('[sourcecrop]') == 2  # one output label and one filter input
    assert '[0:v]' not in result.split(';', 1)[1]


def test_rejects_graph_with_ambiguous_repeated_source_label():
    graph = '[0:v]scale=10:10[a];[0:v]scale=10:10[b];[a][b]hstack[out]'
    with pytest.raises(ValueError, match='exactly one'):
        apply_reviewed_crop(graph, reviewed_shot())


def test_unconfigured_crop_preserves_graph_unchanged():
    graph = '[0:v]scale=1920:1080[out]'
    assert apply_reviewed_crop(graph, {}) == graph
