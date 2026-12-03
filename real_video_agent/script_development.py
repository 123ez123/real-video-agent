"""Host-authored three-angle writing and independently reviewed revisions.

This validates contracts and exact revision bindings, never generates prose,
judges truth/taste, listens, authorizes publication, or impersonates a reviewer.
"""
import argparse
import hashlib
import json
import unicodedata
from pathlib import Path
from .download_support import write_json

PRACTITIONER_OPENING = (
    "Start with what a first-time listener can see someone do and why the result matters. "
    "Identify the product and the task before giving advice. For a practitioner story, "
    "use a specific difficulty only when the source shows who actually encountered it. "
    "Never assume the listener already uses the tool, feels rushed or is making a mistake. "
    "Cold-read without the title or pictures: can the listener name the action, its benefit "
    "and the question that makes the next example worth hearing?"
)

OPENING_BRIEF = (
    "On hearing each new topic, capture the viewer's spontaneous first_question in their own words "
    "before reading further. Treat it as an editorial hypothesis. Then investigate what can answer it. "
    "Follow docs/spoken-editorial-workflow.md: try two different reveal orders with the same facts, "
    "cold-read the actual opening, and connect its first concrete payoff to the next natural question. "
    "Plan the closing answer before polishing. For several stories, choose a lead and connect only "
    "those with a genuine shared question. Use existing research and review notes."
)

PLAN='research/writing-plan.json'
REVIEW_ASPECTS={
    'fact':{'source_support','claim_scope','fact_inference'},
    'cold':{'angle_distinction','hook','progression','spoken','payoff','visual_alignment'},
}


def path(root,name):
    p=(root/name).resolve()
    if not p.is_relative_to(root):raise ValueError('Writing artifacts must stay inside project')
    return p


def read(root,name):
    return json.loads(path(root,name).read_text(encoding='utf-8'))


def text(value,label):
    if not isinstance(value,str) or not value.strip():raise ValueError(label+' needs text')


def refs(ids,evidence,label, *, allow_empty=False):
    if allow_empty and ids==[]:return
    if not isinstance(ids,list) or not ids or any(not isinstance(x,str) or x not in evidence for x in ids):
        raise ValueError(label+' needs known evidence IDs')


def indices(values,count,label):
    if (not isinstance(values,list) or not values
        or any(type(x) is not int or not 0<=x<count for x in values) or len(set(values))!=len(values)):
        raise ValueError(label+' needs valid beat indices')


def evidence_by_id(raw):
    if not isinstance(raw, dict):
        raise ValueError('Writing evidence must be an object')
    if 'sources' in raw:
        rows=raw['sources']
        if not isinstance(rows,list) or any(not isinstance(x,dict) or not isinstance(x.get('id'),str) for x in rows):raise ValueError('Invalid evidence rows')
        evidence={x['id']:x for x in rows}
        if len(evidence)!=len(rows):raise ValueError('Duplicate evidence ID')
    else:evidence=raw
    if not evidence or any(not isinstance(v,dict) for v in evidence.values()):raise ValueError('Invalid evidence map')
    return evidence


def inputs(project):
    root=Path(project).resolve();plan=read(root,PLAN);brief=read(root,'brief.json')
    if not isinstance(plan,dict) or not isinstance(brief,dict):raise ValueError('Writing inputs must be objects')
    evidence=evidence_by_id(read(root,'research/evidence.json'))
    return root,plan,brief,evidence


def validate_draft(plan,brief,evidence):
    if plan.get('schema')!='script-development/v1':raise ValueError('Unsupported writing plan')
    text(plan.get('writer'),'Writer identity')
    angles=plan.get('angles')
    if not isinstance(angles,list) or len(angles)!=3:raise ValueError('Explore exactly three angles before selecting')
    ids=set();questions=set()
    for angle in angles:
        if not isinstance(angle,dict):raise ValueError('Invalid angle')
        for key in ('id','core_question','promise','visual_opportunity','limitation'):text(angle.get(key),'Angle '+key)
        if angle['id'] in ids or angle['core_question'].strip() in questions:raise ValueError('Angles need distinct IDs and core questions')
        ids.add(angle['id']);questions.add(angle['core_question'].strip())
        chain=angle.get('evidence_chain')
        if not isinstance(chain,list) or not chain:raise ValueError('Angle needs evidence chain')
        for claim in chain:
            if not isinstance(claim,dict):raise ValueError('Invalid evidence link')
            refs([claim.get('source_id')],evidence,'Angle claim')
            text(claim.get('claim'),'Evidence claim');text(claim.get('locator'),'Evidence locator')
    if plan.get('selected_angle_id') not in ids:raise ValueError('Select one explored angle')
    text(plan.get('selection_reason'),'Selection reason')
    beats=brief.get('beats')
    if not isinstance(beats,list) or not beats:raise ValueError('Draft needs beats')
    for beat in beats:
        if not isinstance(beat,dict):raise ValueError('Invalid beat')
        text(beat.get('text'),'Spoken beat')
        if beat.get('claim_type') not in ('fact','inference','commentary'):raise ValueError('Label facts, inferences and commentary separately')
        refs(beat.get('source_ids'),evidence,'Beat')
        text(beat.get('claim_basis'),'Beat claim basis')
        if beat['claim_type']=='inference':text(beat.get('inference_boundary'),'Inference boundary')
    chain=plan.get('question_chain')
    if not isinstance(chain,list) or not chain:raise ValueError('Draft needs question progression')
    for q in chain:
        if not isinstance(q,dict):raise ValueError('Invalid question progression')
        text(q.get('question'),'Question');indices(q.get('answer_beats'),len(beats),'Question answer')
        refs(q.get('source_ids'),evidence,'Question answer')
        bound={sid for i in q['answer_beats'] for sid in beats[i]['source_ids']}
        if not set(q['source_ids'])<=bound:raise ValueError('Question evidence must support answer beats')
        if any(not set(beats[i]['source_ids']).intersection(q['source_ids']) for i in q['answer_beats']):raise ValueError('Each answer beat needs mapped question evidence')
    visuals=plan.get('visual_plan')
    if not isinstance(visuals,list) or len(visuals)!=len(beats):raise ValueError('Visual plan must cover every beat')
    for i,visual in enumerate(visuals):
        if not isinstance(visual,dict) or type(visual.get('beat_index')) is not int or visual['beat_index']!=i:raise ValueError('Visuals must follow beat order')
        if visual.get('mode') not in ('source_video','diagram','card','none'):raise ValueError('Invalid visual mode')
        if visual.get('asset_status') not in ('available','needs_asset','not_required'):raise ValueError('Declare visual availability honestly')
        for key in ('description','why_this_visual'):text(visual.get(key),'Visual '+key)
        refs(visual.get('source_ids'),evidence,'Visual',allow_empty=visual['mode']=='none' and visual['asset_status']=='not_required')
        if not set(visual['source_ids'])<=set(beats[i]['source_ids']):raise ValueError('Visual evidence must match its spoken beat')
    return {'angles':3,'beats':len(beats),'visual_gaps':[v['beat_index'] for v in visuals if v['asset_status']=='needs_asset']}


def fingerprint(plan,brief,evidence):
    # The old host self-review is derivative, not a second editorial input.
    body={'plan':plan,'brief':{k:v for k,v in brief.items() if k!='narrative_review'},'evidence':evidence}
    return hashlib.sha256(json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def identity(value):
    return unicodedata.normalize('NFKC',value).strip().casefold()


def validate_review(review,role,sha,writer,count):
    if not isinstance(review,dict) or review.get('role')!=role or review.get('sha256')!=sha:raise ValueError('Missing, stale or wrong-role independent review')
    text(review.get('reviewer'),'Reviewer identity')
    if identity(review['reviewer'])==identity(writer):raise ValueError('Writer cannot sign independent review')
    if review.get('method')!='independent_agent_text_review':raise ValueError('Record actual independent textual review method')
    if review.get('verdict') not in ('pass','revise'):raise ValueError('Review verdict must be pass or revise')
    issues=review.get('issues')
    if not isinstance(issues,list):raise ValueError('Review needs issues list')
    for issue in issues:
        if not isinstance(issue,dict):raise ValueError('Issue needs scoped repair request')
        indices(issue.get('beat_indices'),count,'Issue');text(issue.get('change'),'Requested repair')
    if (review['verdict']=='pass' and issues) or (review['verdict']=='revise' and not issues):raise ValueError('Review verdict conflicts with issues')
    observations=review.get('observations')
    if not isinstance(observations,list):raise ValueError('Review needs actual observations')
    covered=set();aspects=set()
    for observation in observations:
        if not isinstance(observation,dict) or observation.get('aspect') not in REVIEW_ASPECTS[role]:raise ValueError('Invalid review aspect')
        indices(observation.get('beat_indices'),count,'Review observation');text(observation.get('observation'),'Review observation')
        aspects.add(observation['aspect']);covered.update(observation['beat_indices'])
    if aspects!=REVIEW_ASPECTS[role] or covered!=set(range(count)):raise ValueError('Independent review must cover required aspects and all beats')
    return review['verdict']


def check(project, *, require_pass=False):
    root,plan,brief,evidence=inputs(project);result=validate_draft(plan,brief,evidence);sha=fingerprint(plan,brief,evidence)
    result.update(sha256=sha,status='awaiting_independent_reviews',semantic_quality_verified_by_program=False,
                  actual_listening_verified=False,user_approved=False,reviews={},repair_requests=[])
    reviewers=[]
    for role in REVIEW_ASPECTS:
        try:review=read(root,f'research/writing-review-{role}.json')
        except FileNotFoundError:result['reviews'][role]='missing';continue
        except (OSError,ValueError):result['reviews'][role]='invalid_or_stale';continue
        try:verdict=validate_review(review,role,sha,plan['writer'],len(brief['beats']))
        except ValueError:
            result['reviews'][role]='invalid_or_stale';continue
        reviewers.append(identity(review['reviewer']));result['reviews'][role]=verdict
        if verdict=='revise':result['repair_requests'].append({'role':role,'issues':review['issues']})
    if len(reviewers)==2 and len(set(reviewers))!=2:raise ValueError('Fact and cold read need separate reviewers')
    if all(v=='pass' for v in result['reviews'].values()):result['status']='text_ready_for_host_compile'
    elif 'revise' in result['reviews'].values():result['status']='revision_requested'
    from .final_edit import check as check_final_edit
    result['final_edit']=check_final_edit(root,plan,brief,evidence,sha)
    if result['status']=='text_ready_for_host_compile' and not result['final_edit']['ready']:
        result['status']='awaiting_final_editor'
    if require_pass and result['status']!='text_ready_for_host_compile':raise ValueError('Current independent writing reviews are required before compile')
    return result


def checkpoint(project):
    root,plan,brief,evidence=inputs(project);report=check(root);sha=report['sha256']
    if fingerprint(plan,brief,evidence)!=sha:raise ValueError('Writing inputs changed during checkpoint')
    history=path(root,f'research/writing-history/{sha}.json');history.parent.mkdir(parents=True,exist_ok=True)
    if not history.exists():
        write_json(history,{'schema':'writing-revision/v1','sha256':sha,'plan':plan,'brief':brief,'evidence':evidence})
    for role in REVIEW_ASPECTS:
        review_path=path(root,f'research/writing-review-{role}.json')
        if review_path.is_file():
            raw=review_path.read_bytes();review_sha=hashlib.sha256(raw).hexdigest()
            archived=history.with_name(f'{sha}.{role}.{review_sha}.json')
            if not archived.exists():archived.write_bytes(raw)
    if check(root)!=report:raise ValueError('Writing inputs or reviews changed during checkpoint')
    pointer=path(root,'flow/writing-checkpoint.json');pointer.parent.mkdir(parents=True,exist_ok=True)
    write_json(pointer,report)
    return report


def require_current_reviews(project,config):
    root=Path(project).resolve()
    if config.get('require_script_development') or path(root,PLAN).exists():return check(root,require_pass=True)
    return {'enabled':False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['check','checkpoint']);parser.add_argument('project')
    args=parser.parse_args(argv)
    try:result=(checkpoint if args.action=='checkpoint' else check)(args.project)
    except (OSError,ValueError,TypeError,KeyError):parser.exit(2,'Invalid writing artifacts; preserve the files and repair the contract.\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
