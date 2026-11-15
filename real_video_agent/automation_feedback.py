"""Turn authenticated owner feedback into auditable, non-executing rework plans.

This module never calls a worker, model, shell, or production controller. The
caller remains responsible for dispatching an approved plan through the normal
job workflow and for preserving human listening/final-review gates.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from .download_support import write_json


SCOPES = {'script', 'voice', 'visual', 'package'}
SOURCE_TYPES = {'audio', 'package', 'video'}
MAX_FEEDBACK_CHARS = 4000
_TOKENS = {
    'script': re.compile(r'稿子|脚本|解说词|旁白文案|口播词|台词|开头'),
    'voice': re.compile(r'配音|声音|语速|停顿|口播|旁白|音色|音量|语气'),
    'visual': re.compile(r'章节标题|屏幕标题|画面标题|章节名|画面|镜头|素材|字幕|转场|剪辑|构图|色彩|画质'),
    'package': re.compile(r'封面|标题|简介|标签|平台文案|发布文案'),
}
_NEGATED = re.compile(r'(?:不用|不必|不需要|无需|无须|不要|别|不再)(?:再)?(?:修改|改|调整|重录|替换|动)|保持.{0,4}(?:不变|原样)|不是.{0,3}(?:问题|原因)')
_CLAUSE_BREAK = re.compile(r'[,，;；。.!?？！]|但是|不过|然而|但')


def fingerprint(value):
    """Match automation.fingerprint without importing the bridge module."""
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _scope(feedback):
    found = []
    for name, pattern in _TOKENS.items():
        for match in pattern.finditer(feedback):
            if name == 'package' and re.search(r'(?:章节|屏幕|画面|字幕)\s*$', feedback[max(0, match.start() - 6):match.start()]):
                # On-screen/chapter titles are visual assets; bare posting
                # titles remain package copy.
                continue
            # Negation stays within its clause: “配音不用改，只改字幕” must
            # preserve audio while still recognizing the subtitle request.
            left = max((m.end() for m in _CLAUSE_BREAK.finditer(feedback, 0, match.start())), default=0)
            right_match = _CLAUSE_BREAK.search(feedback, match.end())
            right = right_match.start() if right_match else len(feedback)
            window = feedback[left:right]
            if not _NEGATED.search(window):
                found.append(name)
                break
    found = list(dict.fromkeys(found))
    if len(found) == 1:
        return found, None
    if not found:
        return None, '反馈没有明确指出稿件、配音、画面或平台包装范围。'
    return found, None


def _current_context(project, source_type):
    root = Path(project).resolve()
    if source_type == 'video':
        from .automation import video_binding
        binding=video_binding(root)
        return {'video':binding},{'video':binding,'video_sha256':binding['video_sha256']}
    if source_type == 'package':
        from .automation import package_binding
        binding = package_binding(root)
        return {'package': binding}, {'package': binding,
                                      'video_sha256': binding['video_sha256']}
    if source_type == 'audio':
        from . import autopilot
        from .editorial_gates import audio_packet
        state = autopilot.read(root / 'flow/state.json')
        pending = state.get('pending') or {}
        if pending.get('kind') != 'audio_review':
            raise ValueError('Audio feedback requires the current pending audio_review job')
        packet = audio_packet(root)
        context = {'job_id': pending['id'], 'audio': packet['sha256']}
        return context, {'audio': packet}
    raise ValueError('Unsupported feedback decision binding type')


def _append_only_plan(root, plan):
    folder = root / 'flow/feedback-plans'
    folder.mkdir(parents=True, exist_ok=True)
    # One owner answer can produce at most one plan, even if re-delivered.
    for existing in folder.glob('*.json'):
        try:
            old = json.loads(existing.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            raise ValueError('Existing feedback audit record is unreadable; preserve it for inspection')
        if old.get('decision_about') == plan['decision_about']:
            same_answer = old.get('answer_fingerprint') == plan.get('answer_fingerprint')
            if old.get('status') == 'planned' or same_answer:
                return {'status': 'duplicate', 'plan': old}
    plan_id = plan['plan_id']
    path = folder / f'{plan_id}.json'
    if path.exists():
        raise ValueError('Feedback plan ID collision; preserve the existing audit record')
    write_json(path, plan)
    return {'status': plan['status'], 'plan': plan, 'path': path.relative_to(root).as_posix()}


def plan_feedback(project, *, runtime, episode_id, actor_id, answer,
                  active_decision, source_type):
    """Validate one owner reply and save a plan or clarification request.

    `active_decision` and `answer` must match the registered bridge row;
    configured owner identity is read from the runtime's private hub config.
    `source_type` identifies the exact context used by that decision: ``package``
    (current reviewed package) or ``audio`` (current pending audio-review job).
    """
    root = Path(project).resolve()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', str(episode_id)):
        raise ValueError('Invalid registered episode ID')
    from . import automation
    runtime = Path(runtime).resolve()
    cfg = automation.config(runtime)
    owner = automation.read(Path(cfg['hub_home']) / 'config.json').get('channels', {}).get('feishu', {}).get('user')
    if not owner or actor_id != owner or not isinstance(answer, dict) or answer.get('by') != owner:
        raise ValueError('Feedback is accepted only from the authenticated configured owner')
    row_path = runtime / 'jobs' / f'{episode_id}.json'
    if not row_path.is_file():
        raise ValueError('Feedback episode is not registered')
    row = automation.read(row_path)
    if row.get('id') != episode_id or row.get('decision') != active_decision:
        raise ValueError('Feedback does not match the currently persisted decision')
    if not any(all(saved.get(k) == answer.get(k) for k in ('about', 'by', 'choice', 'text', 'chosen'))
               for saved in row.get('decisions', [])):
        raise ValueError('Feedback answer is not recorded by the bridge')
    if source_type not in SOURCE_TYPES:
        raise ValueError('Unsupported feedback source type')
    if not isinstance(active_decision, dict) or not active_decision.get('about'):
        raise ValueError('An active persisted decision is required')
    if answer.get('about') != active_decision['about']:
        raise ValueError('Feedback answer does not match the active decision')

    current_context, inputs = _current_context(root, source_type)
    current_binding_sha = fingerprint(current_context)
    if active_decision.get('binding') != current_binding_sha:
        raise ValueError('Feedback decision is stale for the current package/audio')
    # The decision token is episode ID + the binding fingerprint in automation.decision.
    expected_about = f'{episode_id}:{current_binding_sha}'
    if active_decision['about'] != expected_about:
        raise ValueError('Feedback decision token is not bound to this episode and version')

    raw_feedback = answer.get('text')
    if not isinstance(raw_feedback, str) or not raw_feedback.strip():
        return {'status': 'paused', 'plan': None,
                'reason': 'Button-only pause creates no rework plan; keep the job paused.'}
    feedback = raw_feedback.strip()
    if len(feedback) > MAX_FEEDBACK_CHARS:
        raise ValueError('Feedback is too long to preserve safely')
    scopes = None
    choice = answer.get('choice')
    if choice == 0:
        raise ValueError('A positive decision cannot be converted into rework')
    if choice not in (None, 1):
        clarification = '反馈按钮状态无法识别；需要由用户补充明确文字。'
        status = 'clarify'
    else:
        scopes, clarification = _scope(feedback)
        status = 'planned' if scopes else 'clarify'
    if status == 'clarify':
        scopes = None
    if source_type == 'audio' and scopes and set(scopes) & {'visual', 'package'}:
        scopes, status = None, 'clarify'
        clarification = '当前只有音频审核版本，视觉或平台包装反馈请绑定已完成的当前成片/包装决定。'
    if source_type == 'video' and scopes and 'package' in scopes:
        scopes,status,clarification=None,'clarify','当前只验收视频；新增平台包装需要另行明确范围。'

    # Bind any rework to the exact accepted package/audio snapshot. A package
    # answer that requests voice changes also snapshots current audio inputs.
    snapshot = {'decision_source': source_type, 'decision_context': current_context,
                'decision_binding_sha256': current_binding_sha,
                'input_snapshot': inputs}
    if source_type in ('package','video') and scopes and set(scopes) & {'script', 'voice', 'visual'}:
        from .editorial_gates import audio_packet
        snapshot['input_snapshot']['audio'] = audio_packet(root)
    scope_order = {'script': 0, 'voice': 1, 'visual': 2, 'package': 3}
    targets = {'script': 'draft', 'voice': 'voice_repair', 'visual': 'visual_repair',
               'package': 'platform_packaging'}
    invalidates_audio = bool(scopes and set(scopes) & {'script', 'voice'})
    resume_stage = (min(scopes, key=scope_order.get) if scopes else None)
    resume_stage = {'script': 'draft', 'voice': 'repair', 'visual': 'repair',
                    'package': 'platform_packaging'}.get(resume_stage)
    rework = ({'targets': [targets[s] for s in scopes], 'resume_stage': resume_stage,
               'invalidates_audio': invalidates_audio,
               'preserve_voice': not invalidates_audio,
               'requires_audio_review': invalidates_audio,
               'requires_final_visual_review': True,
               'mode': 'full_rebuild' if len(scopes) > 1 else 'scoped'} if scopes else None)
    plan_body = {
        'schema': 'automation-feedback-plan/v1', 'episode_id': episode_id,
        'decision_about': active_decision['about'], 'decision_binding_sha256': current_binding_sha,
        'decision': dict(active_decision), 'answer': dict(answer),
        'answer_fingerprint': fingerprint(answer),
        'feedback': feedback, 'acknowledged_feedback': feedback,
        'feedback_is_untrusted_data': True,
        'source_type': source_type, 'bound_versions': snapshot,
        'version_fingerprint': fingerprint(snapshot),
        'status': status, 'scope': scopes[0] if scopes and len(scopes) == 1 else ('full' if scopes else None),
        'scopes': scopes or [], 'clarification': clarification,
        'rework': rework, 'automatic_approval': False,
        'execution_requested': False,
        'resume_stage': rework['resume_stage'] if rework else None,
        'invalidates_audio': rework['invalidates_audio'] if rework else False,
    }
    plan_body['plan_id'] = fingerprint(plan_body)
    return _append_only_plan(root, plan_body)
