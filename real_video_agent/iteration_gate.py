"""Evidence-bound non-regression checks; editorial progress needs host review."""
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
from PIL import Image

from .audio_audit import audit_editorial_audio
from .download_support import digest
from .source_audio import ORIGINAL_MODES, original_windows


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _number(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError('Expected finite numeric comparison data')
    return float(value)


def _media_facts(path):
    probe=subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,check=True,timeout=120)
    data=json.loads(probe.stdout)
    video=next(s for s in data['streams'] if s['codec_type']=='video')
    if not any(s['codec_type']=='audio' for s in data['streams']):raise ValueError('Final film has no audio stream')
    subprocess.run(['ffmpeg','-v','error','-xerror','-nostdin','-i',str(path),'-map','0:v','-map','0:a','-f','null','-'],capture_output=True,check=True,timeout=300)
    return dict(duration=float(data['format']['duration']),width=video['width'],height=video['height'])


def _originals(timeline):
    # Old parents have no original sound and need no new report schema.
    if not any(s.get('mode') in ORIGINAL_MODES for s in timeline['shots']):return []
    return original_windows(timeline['shots'],timeline['assets'],timeline['duration_seconds'])


def _signature(w):
    return (w['source_sha256'],w['mode'],round(w['source_start']*48000),round(w['source_end']*48000))


def compare_revision(parent_dir,current_dir,objectives):
    """Read-only comparison; no score, auto-approval, or generated review.

    Current flow review must bind QA, timeline, timing, motion and actual visual
    evidence. An optional ``review.iteration`` supplies explicit host progress
    review: parent_sha256, verdict='upward', regressions=[], improvements with
    objective, observation and evidence (bound image paths). These are evidence
    declarations by the host, not proof that software perceived an improvement.
    """
    parent,current=Path(parent_dir).resolve(),Path(current_dir).resolve()
    checks={k:False for k in ('current_qa_bound','actual_media_verified','source_files_current',
        'source_intervals_unique','no_additional_speedup','original_windows_preserved',
        'original_audio_verified','motion_bound','flow_review_bound','inputs_stable')}
    result=dict(technical_non_regression=False,editorial_review_required=True,upward_confirmed=False,
        checks=checks,delta={},objectives=objectives,editorial_issues=[],input_sha256={},
        limits=['Technical checks do not establish aesthetic progress.',
                'Host review declarations require actual visual inspection; this module cannot authenticate perception.',
                'Source interval uniqueness is not semantic duplicate detection.',
                'No subjective listening verification is performed.'])
    bindings=result['input_sha256']
    def require(condition,message):
        if not condition:raise ValueError(message)
    def bind(path):
        path=Path(path).resolve();sha=digest(path);bindings[str(path)]=sha;return sha
    def read(path):
        bind(path);return _read(path)
    def within(relative):
        p=(current/relative).resolve()
        require(p.is_relative_to(current) and p.is_file(),'Review artifact missing or outside current project')
        return p
    try:
        parent_movie=parent/'rendered/one-minute-final.mp4';movie=current/'rendered/one-minute-final.mp4'
        parent_sha,sha=bind(parent_movie),bind(movie)
        pq=read(parent/'rendered/qa.json');qa=read(current/'rendered/qa.json')
        pt=read(parent/'rendered/timeline.json');timeline=read(current/'rendered/timeline.json')
        timing=read(current/'voice/timing.json');parent_timing=read(parent/'voice/timing.json')
        require(pq.get('passed') is True and pq.get('sha256')==parent_sha,'Parent QA is failed or stale')
        required=('full_decode','planned_duration','no_source_interval_reuse','captions_in_bounds','captions_do_not_overlap','audio_level')
        qchecks=qa.get('checks',{})
        require(qa.get('passed') is True and qa.get('sha256')==sha and all(qchecks.get(k) is True for k in required)
                and all(v is True for v in qchecks.values()),'Current QA is failed, empty, incomplete or stale')
        checks['current_qa_bound']=True
        facts=_media_facts(movie)
        require(abs(facts['duration']-_number(timeline['duration_seconds']))<.08,'Actual movie duration differs from timeline')
        require(abs(facts['duration']-_number(qa['duration']))<.08,'Actual movie duration differs from QA')
        if qchecks.get('1080p') is True:require((facts['width'],facts['height'])==(1920,1080),'QA resolution claim is false')
        checks['actual_media_verified']=True
        intervals={}
        for asset in timeline['assets'].values():
            require(bind(asset['file'])==asset['sha256'],'Source asset hash changed')
        for s in timeline['shots']:
            capture=s.get('community_capture')
            if capture:require(bind(capture['path'])==capture['sha256'],'Screenshot hash changed')
            if s.get('kind')!='video':continue
            from .source_audio import reviewed_source_duration
            asset=timeline['assets'][s['asset']];start=_number(s['source_start']);end=start+reviewed_source_duration(s)
            require(0<=start<end<=_number(asset['duration_seconds'])+.02,'Source interval outside asset')
            for a,b in intervals.get(asset['sha256'],[]):require(max(a,start)>=min(b,end)-.001,'Source interval repeated')
            intervals.setdefault(asset['sha256'],[]).append((start,end))
        checks['source_files_current']=checks['source_intervals_unique']=True
        ptempo,tempo=_number(parent_timing['tempo_ratio']),_number(timing['tempo_ratio'])
        require(ptempo>0 and tempo>0 and tempo<=ptempo+1e-7,'Additional narration speedup detected')
        require(abs(_number(qa['tempo_ratio'])-tempo)<1e-7,'QA tempo differs from timing')
        checks['no_additional_speedup']=True
        before,after=_originals(pt),_originals(timeline)
        before_counts,after_counts=Counter(map(_signature,before)),Counter(map(_signature,after))
        require(not (before_counts-after_counts),'Original source passage was removed, shortened or replaced')
        checks['original_windows_preserved']=True
        if after:
            read(current/'rendered/source-audio.json')
            audio=audit_editorial_audio(current,current/'rendered',timeline,timeline['duration_seconds'])
            require(audio['passed'],'Original audio audit failed: '+audio['details'].get('error','unknown'))
            for p,h in audio['details']['input_sha256'].items():bindings[p]=h
        checks['original_audio_verified']=True
        motion_rel='rendered/review/motion/audit.json';motion=read(current/motion_rel)
        expected_cuts=[r['start_frame'] for l,r in zip(timeline['shots'],timeline['shots'][1:])
            if l.get('community_capture') and r.get('community_capture') and l.get('motion_group_id') is not None
            and l['motion_group_id']==r.get('motion_group_id') and r['start_frame']>=2 and r['end_frame']>r['start_frame']+1]
        require(motion.get('sha256')==sha and motion.get('passed') is True,'Motion review failed or stale')
        require(motion.get('applicable_cut_count')==len(expected_cuts) and sorted(c['frame'] for c in motion['cuts'])==sorted(expected_cuts)
                and all(c.get('passed') is True for c in motion['cuts']),'Motion report omitted or failed screenshot boundaries')
        checks['motion_bound']=True
        reviews=[]
        for request_path in sorted((current/'flow/jobs').glob('*-request.json')):
            request=read(request_path)
            if request.get('kind')=='review':reviews.append((request_path,request))
        require(bool(reviews),'No host visual review job')
        request_path,request=reviews[-1];submitted=read(request_path.with_name(request_path.name.replace('-request.json','-result.json')))
        if request.get('payload',{}).get('sha256'):
            require(request['payload']['sha256']==sha,'Host review request refers to an older movie')
        require(submitted.get('job_id')==request['id'] and submitted.get('worker')=='active_agent' and submitted.get('status')=='done','Invalid host review result')
        review=submitted.get('review',{});artifacts=submitted.get('artifact_sha256',{})
        require(review.get('sha256')==sha and review.get('verdict')=='pass','Host visual review failed or stale')
        require(all(review.get(k) is True for k in ('claim_visual_match','source_labels','screenshots_readable','narrative_complete','no_padding','motion_review')),'Host visual checks incomplete')
        require(set(submitted.get('artifacts',[]))==set(artifacts),'Review artifact list/hash map differ')
        needed={'rendered/qa.json','rendered/timeline.json','voice/timing.json',motion_rel}
        if after:needed.add('rendered/source-audio.json')
        require(needed<=set(artifacts),'Review must bind current QA, timeline, timing, motion and original audio report')
        images=[]
        for relative,expected_hash in artifacts.items():
            path=within(relative);require(bind(path)==expected_hash,'Host review artifact changed')
            if path.suffix.lower() in ('.png','.jpg','.jpeg','.webp'):
                with Image.open(path) as picture:picture.verify()
                images.append(relative)
        require(bool(images),'Host visual review lacks bound image evidence')
        checks['flow_review_bound']=True
        result['delta']=dict(parent_sha256=parent_sha,current_sha256=sha,movie_changed=sha!=parent_sha,
            duration_seconds=dict(parent=pt.get('duration_seconds',pq.get('duration')),current=timeline['duration_seconds']),
            tempo_ratio=dict(parent=ptempo,current=tempo),
            original_windows=dict(parent=before,current=after,preserved=True),
            screenshot_boundaries_checked=len(expected_cuts),unique_source_hashes=len(intervals))
        require(all(digest(path)==value for path,value in bindings.items()),'Evidence changed during comparison')
        checks['inputs_stable']=True
        result['technical_non_regression']=all(checks.values())
        declared=isinstance(objectives,list) and bool(objectives) and all(isinstance(v,str) and len(v.strip())>=4 for v in objectives)
        if not declared:result['editorial_issues'].append('Declare at least one concrete improvement objective')
        iteration=review.get('iteration',{})
        confirmation=(iteration.get('parent_sha256')==parent_sha and iteration.get('verdict')=='upward'
                      and iteration.get('regressions')==[] and sha!=parent_sha)
        improvements=iteration.get('improvements',[])
        valid=[]
        if isinstance(improvements,list):
            for item in improvements:
                if not isinstance(item,dict):continue
                evidence=item.get('evidence',[])
                if (declared and item.get('objective') in objectives and isinstance(item.get('observation'),str)
                    and len(item['observation'].strip())>=12 and isinstance(evidence,list) and evidence and all(e in images for e in evidence)):
                    valid.append(item)
        all_objectives_reviewed=declared and {v['objective'] for v in valid}==set(objectives)
        if not confirmation or not all_objectives_reviewed:result['editorial_issues'].append('Current host review must explicitly confirm every improvement objective against this parent with concrete observations and bound images')
        result['reviewed_improvements']=valid
        result['upward_confirmed']=bool(result['technical_non_regression'] and declared and confirmation and all_objectives_reviewed)
        result['editorial_review_required']=not result['upward_confirmed']
    except (ValueError,KeyError,TypeError,OSError,StopIteration,subprocess.SubprocessError) as exc:
        result['error']=f'{type(exc).__name__}: {exc}'
    return result
