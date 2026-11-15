"""Feedback plans are data-only, owner-bound proposals; they never dispatch work."""
import pytest

from real_video_agent import automation as bridge, automation_feedback as feedback


@pytest.fixture
def setup_feedback(tmp_path, monkeypatch):
    runtime = tmp_path / 'runtime'
    hub = tmp_path / 'hub'
    bridge.initialize(runtime, hub)
    bridge.write(hub / 'config.json', {'channels': {'feishu': {'user': 'owner-private-id'}}})
    row = bridge.register(runtime, 'episode-1', 'Fixture topic', worker_mode='host')
    project = tmp_path / 'project'; project.mkdir()
    current = {'package': {'video_sha256': 'a' * 64, 'files': {'film.mp4': 'b' * 64}, 'published': False}}
    monkeypatch.setattr(feedback, '_current_context', lambda _project, _kind: (current, {'package': current['package']}))
    return runtime, project, row, current


def committed_decision(runtime, row, context, *, choice=1, text='请调整封面文字'):
    question = bridge.decision(row, context, '请反馈', '请描述需要修改的地方', ['确认通过', '暂停并反馈'])
    answer = {'about': question['about'], 'choice': choice, 'by': 'owner-private-id', 'text': text}
    bridge.wait_for(runtime, row, {'answers': [answer]}, context, '请反馈', '请描述需要修改的地方',
                    ['确认通过', '暂停并反馈'])
    return answer, bridge.read(runtime / 'jobs/episode-1.json').get('decision')


def plan(setup_feedback, monkeypatch, *, text='请调整封面文字', choice=1, context_key='package'):
    runtime, project, row, _ = setup_feedback
    context = {'package': {'video_sha256': 'a' * 64, 'files': {'film.mp4': 'b' * 64}, 'published': False}}
    if context_key == 'audio':
        context = {'job_id': 'job-7', 'audio': 'c' * 64}
        monkeypatch.setattr(feedback, '_current_context', lambda _project, _kind: (context, {'audio': {'sha256': 'c' * 64}}))
    answer, active = committed_decision(runtime, row, context, choice=choice, text=text)
    return feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1',
                                  actor_id='owner-private-id', answer=answer,
                                  active_decision=active, source_type=context_key)


def test_package_feedback_plan_is_bound_and_never_executes(setup_feedback, monkeypatch):
    result = plan(setup_feedback, monkeypatch)
    item = result['plan']
    assert result['status'] == 'planned' and item['scope'] == 'package'
    assert item['rework']['targets'] == ['platform_packaging']
    assert item['automatic_approval'] is False and item['execution_requested'] is False
    assert item['feedback_is_untrusted_data'] is True
    assert item['answer']['about'] == item['decision_about']


def test_voice_feedback_requires_new_audio_listening(setup_feedback, monkeypatch):
    monkeypatch.setattr('real_video_agent.editorial_gates.audio_packet',
                        lambda _project: {'sha256': 'c' * 64, 'inputs': {'voice/narration.wav': 'c' * 64}})
    result = plan(setup_feedback, monkeypatch, text='配音语速太快，请放慢')
    assert result['plan']['scope'] == 'voice'
    assert result['plan']['rework']['requires_audio_review'] is True
    assert result['plan']['rework']['preserve_voice'] is False
    assert result['plan']['bound_versions']['input_snapshot']['audio']['sha256'] == 'c' * 64


def test_visual_feedback_preserves_current_audio(setup_feedback, monkeypatch):
    monkeypatch.setattr('real_video_agent.editorial_gates.audio_packet',
                        lambda _project: {'sha256': 'c' * 64, 'inputs': {'voice/narration.wav': 'c' * 64}})
    result = plan(setup_feedback, monkeypatch, text='画面切换太密，请延长镜头')
    assert result['plan']['scope'] == 'visual'
    assert result['plan']['rework']['preserve_voice'] is True
    assert result['plan']['rework']['requires_audio_review'] is False


def test_negated_voice_scope_is_not_reworked_when_only_visual_change_is_requested(setup_feedback, monkeypatch):
    monkeypatch.setattr('real_video_agent.editorial_gates.audio_packet',
                        lambda _project: {'sha256': 'c' * 64, 'inputs': {'voice/narration.wav': 'c' * 64}})
    result = plan(setup_feedback, monkeypatch, text='配音不用改，只改字幕大小')
    item = result['plan']
    assert item['scopes'] == ['visual'] and item['scope'] == 'visual'
    assert item['rework']['invalidates_audio'] is False
    assert item['rework']['preserve_voice'] is True


def test_chapter_title_feedback_is_visual_not_platform_copy(setup_feedback, monkeypatch):
    monkeypatch.setattr('real_video_agent.editorial_gates.audio_packet',
                        lambda _project: {'sha256': 'c' * 64, 'inputs': {'voice/narration.wav': 'c' * 64}})
    result = plan(setup_feedback, monkeypatch, text='章节标题字卡太小')
    assert result['plan']['scopes'] == ['visual']
    assert result['plan']['rework']['invalidates_audio'] is False


@pytest.mark.parametrize('text', ['感觉不太对', '可以，继续'])
def test_unclear_language_only_creates_clarification(setup_feedback, monkeypatch, text):
    result = plan(setup_feedback, monkeypatch, text=text)
    assert result['status'] == 'clarify'
    assert result['plan']['scope'] is None and result['plan']['rework'] is None
    assert result['plan']['automatic_approval'] is False


def test_clarification_answer_can_resolve_same_bound_decision(setup_feedback, monkeypatch):
    runtime, project, _row, _ = setup_feedback
    context = {'package': {'video_sha256': 'a' * 64, 'files': {'film.mp4': 'b' * 64}, 'published': False}}
    row = bridge.read(runtime / 'jobs/episode-1.json')
    first_answer, _ = committed_decision(runtime, row, context, text='感觉不太对')
    active = bridge.read(runtime / 'jobs/episode-1.json')['decision']
    first = feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1', actor_id='owner-private-id',
                                   answer=first_answer, active_decision=active, source_type='package')
    assert first['status'] == 'clarify'
    row = bridge.read(runtime / 'jobs/episode-1.json')
    second_answer = {'about': active['about'], 'choice': None, 'by': 'owner-private-id', 'text': '请调整标题措辞'}
    bridge.wait_for(runtime, row, {'answers': [second_answer]}, context, '请补充范围', '请指出具体内容')
    active = bridge.read(runtime / 'jobs/episode-1.json')['decision']
    second = feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1', actor_id='owner-private-id',
                                    answer=second_answer, active_decision=active, source_type='package')
    assert second['status'] == 'planned' and second['plan']['scope'] == 'package'


@pytest.mark.parametrize('text,expected_stage', [
    ('改开头，字幕太小', 'draft'),
    ('配音语速太快，画面切换太密', 'repair'),
])
def test_explicit_mixed_scopes_create_conservative_full_rework(setup_feedback, monkeypatch, text, expected_stage):
    monkeypatch.setattr('real_video_agent.editorial_gates.audio_packet',
                        lambda _project: {'sha256': 'c' * 64, 'inputs': {'voice/narration.wav': 'c' * 64}})
    result = plan(setup_feedback, monkeypatch, text=text)
    item = result['plan']
    assert result['status'] == 'planned' and item['scope'] == 'full'
    assert item['rework']['mode'] == 'full_rebuild'
    assert item['rework']['resume_stage'] == expected_stage
    assert item['rework']['invalidates_audio'] is ('script' in item['scopes'] or 'voice' in item['scopes'])
    assert item['rework']['requires_audio_review'] is item['rework']['invalidates_audio']


def test_overall_positive_comment_is_not_approval_or_revision(setup_feedback, monkeypatch):
    result = plan(setup_feedback, monkeypatch, text='整体挺好')
    assert result['status'] == 'clarify' and result['plan']['scopes'] == []
    assert result['plan']['automatic_approval'] is False


def test_plain_text_callback_without_choice_is_accepted_as_feedback(setup_feedback, monkeypatch):
    result = plan(setup_feedback, monkeypatch, choice=None, text='请调整封面文字')
    assert result['status'] == 'planned' and result['plan']['scope'] == 'package'


def test_button_only_pause_creates_no_rework_plan(setup_feedback, monkeypatch):
    result = plan(setup_feedback, monkeypatch, choice=1, text='')
    assert result['status'] == 'paused' and result['plan'] is None
    assert not (setup_feedback[1] / 'flow/feedback-plans').exists()


def test_positive_choice_never_becomes_rework_or_approval(setup_feedback, monkeypatch):
    with pytest.raises(ValueError, match='active persisted decision'):
        plan(setup_feedback, monkeypatch, choice=0, text='封面文字改一下')


def test_untrusted_or_wrong_owner_callback_is_rejected(setup_feedback, monkeypatch):
    runtime, project, row, _ = setup_feedback
    context = {'package': {'video_sha256': 'a' * 64, 'files': {'film.mp4': 'b' * 64}, 'published': False}}
    answer, active = committed_decision(runtime, row, context)
    with pytest.raises(ValueError, match='configured owner'):
        feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1', actor_id='someone-else',
                               answer={**answer, 'by': 'someone-else'}, active_decision=active, source_type='package')


def test_stale_binding_is_rejected_and_same_answer_is_idempotent(setup_feedback, monkeypatch):
    runtime, project, row, _ = setup_feedback
    context = {'package': {'video_sha256': 'a' * 64, 'files': {'film.mp4': 'b' * 64}, 'published': False}}
    answer, active = committed_decision(runtime, row, context)
    monkeypatch.setattr(feedback, '_current_context', lambda *_: ({'package': {'video_sha256': 'new'}}, {'package': {'video_sha256': 'new'}}))
    with pytest.raises(ValueError, match='stale'):
        feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1', actor_id='owner-private-id',
                               answer=answer, active_decision=active, source_type='package')
    monkeypatch.setattr(feedback, '_current_context', lambda *_: (context, {'package': context['package']}))
    first = feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1', actor_id='owner-private-id',
                                   answer=answer, active_decision=active, source_type='package')
    second = feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1', actor_id='owner-private-id',
                                    answer=answer, active_decision=active, source_type='package')
    assert first['status'] == 'planned' and second['status'] == 'duplicate'
    assert second['plan']['plan_id'] == first['plan']['plan_id']


def test_answer_from_old_question_is_rejected(setup_feedback, monkeypatch):
    runtime, project, row, _ = setup_feedback
    context = {'package': {'video_sha256': 'a' * 64, 'files': {'film.mp4': 'b' * 64}, 'published': False}}
    answer, active = committed_decision(runtime, row, context)
    with pytest.raises(ValueError, match='not recorded by the bridge'):
        feedback.plan_feedback(project, runtime=runtime, episode_id='episode-1', actor_id='owner-private-id',
                               answer={**answer, 'about': 'episode-1:old'}, active_decision=active,
                               source_type='package')


def test_audio_decision_cannot_schedule_visual_or_package_without_current_film(setup_feedback, monkeypatch):
    result = plan(setup_feedback, monkeypatch, text='封面比例需要调整', context_key='audio')
    assert result['status'] == 'clarify' and result['plan']['scope'] is None
