"""Bind host-reviewed attribution to source pixels and the current narration.

This is consistency validation, not automatic translation, coreference solving,
fact checking or proof that a creator's reported workflow actually happened.
"""
import hashlib
import json
from pathlib import Path
import re

from PIL import Image

from .download_support import digest


ACTORS=frozenset({'creator','model_workflow','external_tool','mixed','unknown'})
SCOPES=frozenset({'creator_report','observed','official_claim','editorial_inference'})
STATEMENT_FIELDS=('id','quote','source_subject','resolved_actor','scope','review_note','capture_sha256')


def attribution_statement_sha256(statement):
    """Fingerprint the exact annotation that the host used for its beat review."""
    if not isinstance(statement,dict):raise ValueError('Attribution statement must be an object')
    if any(not isinstance(statement.get(k),str) or not statement[k].strip() for k in STATEMENT_FIELDS):
        raise ValueError('Attribution statement needs id, original quote, subject, actor, scope, review note and capture hash')
    if statement['resolved_actor'] not in ACTORS:raise ValueError('Attribution statement actor is not supported')
    if statement['scope'] not in SCOPES:raise ValueError('Attribution statement scope is not supported')
    if not re.fullmatch('[0-9a-f]{64}',statement['capture_sha256']):raise ValueError('Attribution capture hash must be SHA-256')
    data={key:statement[key] for key in STATEMENT_FIELDS}
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()


def _capture(root,source,statement):
    capture=source.get('capture')
    if not isinstance(capture,dict):raise ValueError('Attribution needs the original source capture')
    if capture.get('sha256')!=statement['capture_sha256']:
        raise ValueError('Attribution review is bound to a different source capture hash')
    if not source.get('url') or not source.get('author') or capture.get('page_url')!=source['url'] or capture.get('visible_author')!=source['author']:
        raise ValueError('Attribution capture identity differs from source page or author')
    if capture.get('method')!='browser_screenshot':raise ValueError('Attribution requires an original browser screenshot')
    value=capture.get('path')
    if not isinstance(value,str) or not value:raise ValueError('Attribution capture path is missing')
    path=root/value
    if path.is_symlink():raise ValueError('Attribution capture must not be a symlink')
    path=path.resolve()
    if not path.is_relative_to(root) or not path.is_file():raise ValueError('Attribution capture missing or outside project')
    if digest(path)!=statement['capture_sha256']:raise ValueError('Attribution source screenshot bytes changed')
    try:
        with Image.open(path) as picture:picture.verify()
    except (OSError,ValueError) as exc:raise ValueError('Attribution capture is not a valid original image') from exc
    return path


def validate_attribution(root,brief,evidence, *, required=False):
    """Validate explicit source/actor reviews, without interpreting their meaning.

    Source schema: ``attribution_statements`` is a list of statements containing
    STATEMENT_FIELDS. Beat schema: ``attribution_checks`` is a list containing
    source_id, statement_id, statement_sha256, actor, scope, reviewed_text and
    reviewed_summary. The host must inspect the original and surrounding context
    before annotating; a matching hash is never a substitute for that review.
    """
    root=Path(root).resolve()
    if not isinstance(required,bool):raise ValueError('Attribution required flag must be boolean')
    if not isinstance(brief,dict) or not isinstance(brief.get('beats'),list):raise ValueError('Attribution needs a brief beats list')
    if not isinstance(evidence,dict):raise ValueError('Attribution evidence must be indexed by source ID')
    rows=[];required_beats=0
    for index,beat in enumerate(brief['beats']):
        if not isinstance(beat,dict):raise ValueError('Attribution beat must be an object')
        explicit_required=beat.get('attribution_required',False)
        if not isinstance(explicit_required,bool):raise ValueError('Beat attribution_required must be boolean')
        needs_review=explicit_required or (required and ('community_capture' in beat or bool(beat.get('community_source_id'))))
        required_beats+=int(needs_review)
        checks=beat.get('attribution_checks',[])
        if not isinstance(checks,list):raise ValueError('Beat attribution_checks must be a list')
        if needs_review and not checks:raise ValueError(f'Beat {index} needs attribution review for its declared attribution or community screenshot')
        seen=set()
        for check in checks:
            if not isinstance(check,dict):raise ValueError('Attribution check must be an object')
            sid=check.get('source_id');statement_id=check.get('statement_id')
            if not isinstance(sid,str) or not sid or not isinstance(beat.get('source_ids'),list) or sid not in beat['source_ids']:
                raise ValueError('Attribution source must support this beat')
            source=evidence.get(sid)
            if not isinstance(source,dict) or source.get('id')!=sid:raise ValueError('Attribution source identity is unknown or changed')
            if not isinstance(statement_id,str) or not statement_id:raise ValueError('Attribution statement ID is required')
            if (sid,statement_id) in seen:raise ValueError('Duplicate attribution check')
            seen.add((sid,statement_id))
            statements=source.get('attribution_statements')
            if not isinstance(statements,list) or any(not isinstance(s,dict) for s in statements):
                raise ValueError('Source attribution_statements must be a list of reviewed objects')
            matching=[s for s in statements if s.get('id')==statement_id]
            if len(matching)!=1:raise ValueError('Attribution statement ID is missing or ambiguous')
            statement=matching[0];fingerprint=attribution_statement_sha256(statement)
            if check.get('statement_sha256')!=fingerprint:raise ValueError('Attribution source statement changed after beat review')
            if check.get('actor') not in ACTORS or check['actor']!=statement['resolved_actor']:
                raise ValueError('Attribution actor conflicts with reviewed source; unknown cannot become a definite actor')
            if check.get('scope') not in SCOPES or check['scope']!=statement['scope']:
                raise ValueError('Attribution claim scope conflicts with reviewed source')
            if not isinstance(beat.get('text'),str) or not beat['text'].strip() or check.get('reviewed_text')!=beat['text']:
                raise ValueError('Narration changed after attribution review')
            summary=beat.get('screenshot_summary','')
            if not isinstance(summary,str) or check.get('reviewed_summary')!=summary:
                raise ValueError('Screenshot summary changed after attribution review')
            capture=_capture(root,source,statement)
            rows.append(dict(clause_index=index,source_id=sid,statement_id=statement_id,statement_sha256=fingerprint,
                             actor=check['actor'],scope=check['scope'],capture_sha256=statement['capture_sha256'],
                             capture_path=str(capture.relative_to(root))))
        if needs_review and beat.get('community_source_id') and not any(c['source_id']==beat['community_source_id'] for c in checks):
            raise ValueError('Displayed community source needs its own attribution review')
    return dict(checks=len(rows),required_beats=required_beats,bindings=rows,
                validation='host_review_binding_consistency',semantic_fact_verification=False,
                limits=['The host must inspect original pixels and surrounding context before annotating.',
                        'Code cannot understand pronouns, resolve actors or verify translation meaning automatically.',
                        'Matching annotations may still share a mistaken interpretation; independent review remains necessary.',
                        'Creator reports, observed evidence, official claims and editorial inference remain distinct scopes.',
                        'No claim of independent workflow reproduction or subjective listening verification.'])
