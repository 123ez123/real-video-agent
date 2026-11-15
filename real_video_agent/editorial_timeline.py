"""Speech and uninterrupted original-footage windows share one frame clock."""
import math
from pathlib import Path
from .source_audio import ORIGINAL_MODES, SILENT_LABEL


def finite(value,name):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError(f'{name} must be finite')
    return float(value)


def section_windows(timing):
    duration=finite(timing.get('total_duration_seconds',timing.get('retiming',{}).get('total_duration_seconds',60)),'Editorial duration')
    if not 5<=duration<=480:
        raise ValueError('Editorial duration must be 5..480 seconds')
    clauses=timing['clauses'];sections=[];pauses={}
    if not clauses:raise ValueError('Editorial timeline needs narration clauses')
    titles={}
    for title in timing.get('chapter_title_windows',[]):
        index=title.get('before_clause')
        if type(index) is not int or not 0<index<len(clauses) or index in titles:
            raise ValueError('Chapter title needs a unique non-opening clause index')
        start=finite(title['start'],'Title start');end=finite(title['end'],'Title end')
        if not 0<=start<end<=duration or not 2-.001<=end-start<=5+.001:
            raise ValueError('Chapter title has invalid duration or range')
        if title.get('start_frame')!=round(start*30) or title.get('end_frame')!=round(end*30):
            raise ValueError('Chapter title frame identity differs')
        if round(finite(title.get('duration_seconds'),'Title requested duration')*30)!=title['end_frame']-title['start_frame']:
            raise ValueError('Chapter title requested duration differs from window')
        if abs(end-clauses[index]['start'])>.001 or start<clauses[index-1].get('end',start)-.001:
            raise ValueError('Chapter title overlaps speech or is not immediately before its clause')
        titles[index]=title
    for i,clause in enumerate(clauses):
        start=finite(clause['start'],'Clause start')
        if not 0<=start<duration:raise ValueError('Narration starts outside episode')
        if 'end' in clause:
            end=finite(clause['end'],'Clause end')
            if not start<end<=duration:raise ValueError('Narration ends outside episode')
            if i+1<len(clauses) and end>clauses[i+1]['start']+.001:raise ValueError('Narration clauses overlap')
    for p in timing.get('pause_windows',[]):
        index=p.get('clause_index')
        if isinstance(index,bool) or not isinstance(index,int) or not 0<=index<len(clauses) or index in pauses:
            raise ValueError('Pause needs a unique valid clause index')
        start=finite(p['start'],'Pause start');end=finite(p['end'],'Pause end')
        if not 0<=start<end<=duration:raise ValueError('Pause lies outside episode')
        if 'duration' in p and abs(finite(p['duration'],'Pause duration')-(end-start))>.001:
            raise ValueError('Pause duration disagrees with its boundaries')
        for key,value in [('start_frame',start),('end_frame',end)]:
            if key in p and p[key]!=round(value*30):raise ValueError('Pause frame identity differs from its boundaries')
        if 'end' not in clauses[index]:raise ValueError('Pause requires measured preceding speech end')
        if round(start*30)/30<clauses[index]['end']-.001:
            raise ValueError('Frame-quantized pause overlaps preceding speech')
        if index+1<len(clauses) and round(end*30)/30>clauses[index+1]['start']+.001:
            raise ValueError('Frame-quantized pause overlaps following speech')
        pauses[index]=p
    if len(clauses)-1 in pauses and round(pauses[len(clauses)-1]['end']*30)!=round(duration*30):
        raise ValueError('Final original passage needs trailing narration; do not extend a quote to fill the end hold')
    if any(max(t['start'],p['start'])<min(t['end'],p['end'])-.001 for t in titles.values() for p in pauses.values()):
        raise ValueError('Chapter title overlaps original audio')
    for i,clause in enumerate(clauses):
        if i in titles:
            t=titles[i];sections.append(dict(clause=i,start_frame=t['start_frame'],end_frame=t['end_frame'],mode='chapter_title',title=t))
        start=titles[i]['end'] if i in titles else 0 if i==0 else pauses[i-1]['end'] if i-1 in pauses else clause['start']-.045
        end=pauses[i]['start'] if i in pauses else titles[i+1]['start'] if i+1 in titles else clauses[i+1]['start']-.045 if i+1<len(clauses) else duration
        sections.append(dict(clause=i,start_frame=round(start*30),end_frame=round(end*30),mode='narration'))
        if i in pauses:
            p=pauses[i]
            if p['start']<clause['end']-.0001 or p['end']<=p['start']:
                raise ValueError('Original-footage pause overlaps speech or has invalid duration')
            sections.append(dict(clause=i,start_frame=round(p['start']*30),end_frame=round(p['end']*30),mode='original'))
    if any(s['end_frame']<=s['start_frame'] for s in sections):raise ValueError('Empty editorial section')
    if sections[-1]['end_frame']!=round(duration*30) or any(a['end_frame']!=b['start_frame'] for a,b in zip(sections,sections[1:])):
        raise ValueError('Editorial sections do not cover a continuous timeline')
    return sections


def original_shots(brief,bank,records,timing,*,root=None):
    """Reserve complete reviewed intervals before filling commentary footage."""
    scenes={s['id']:s for s in bank['scenes']};shots=[];used={}
    if len(scenes)!=len(bank['scenes']):raise ValueError('Scene identities must be unique')
    windows=section_windows(timing)
    if len(brief['beats'])!=len(timing['clauses']):raise ValueError('Brief beats and measured clauses differ')
    expected={i for i,b in enumerate(brief['beats']) if b.get('original_after')}
    actual={w['clause'] for w in windows if w['mode']=='original'}
    if expected!=actual:raise ValueError('Original footage requests and measured pause windows differ')
    for window in windows:
        if window['mode']!='original':continue
        event=brief['beats'][window['clause']].get('original_after')
        if not event:raise ValueError('Silent window lacks reviewed original footage')
        if not isinstance(event,dict) or event.get('scene_id') not in scenes:
            raise ValueError('Original segment has unknown reviewed scene ID')
        scene=scenes[event['scene_id']]
        if scene.get('asset') not in records:raise ValueError('Original scene has unknown asset ID')
        asset=records[scene['asset']]
        if not asset.get('sha256') or not scene.get('review_note') or not scene.get('frame_evidence') or scene.get('source_sha256')!=asset['sha256']:
            raise ValueError('Original segment needs current hash-bound visual review')
        if root is not None:
            base=Path(root).resolve()
            for relative in scene['frame_evidence']:
                path=(base/relative).resolve()
                if not path.is_relative_to(base) or not path.is_file():raise ValueError('Original visual evidence missing or outside project')
        scene_start=finite(scene['start'],'Scene start');scene_end=finite(scene['end'],'Scene end')
        if not 0<=scene_start<scene_end<=finite(asset['duration_seconds'],'Source duration'):raise ValueError('Reviewed original scene exceeds asset duration')
        start=finite(event.get('source_start',scene_start),'Original source start');duration=(window['end_frame']-window['start_frame'])/30
        requested=finite(event.get('duration'),'Original requested duration')
        if requested<=0 or round(requested*30)!=window['end_frame']-window['start_frame']:
            raise ValueError('Original requested duration differs from measured pause frames')
        mode=event.get('mode','immersive')
        source_duration=duration
        if mode=='quote' and isinstance(event.get('quote_evidence'),dict):
            exact=finite(event['quote_evidence'].get('source_end'),'Quote boundary')-start
            if abs(exact-duration)>1e-7:
                from .source_audio import reviewed_source_duration
                source_duration=reviewed_source_duration(dict(event,duration=duration,source_duration=exact,source_start=start))
        if start<scene_start or start+source_duration>scene_end+.001:
            raise ValueError('Original segment extends beyond reviewed scene')
        if event.get('source_id',scene['source_id'])!=scene['source_id']:raise ValueError('Original source identity differs from reviewed scene')
        if scene['source_id'] not in brief['beats'][window['clause']]['source_ids']:
            raise ValueError('Original segment does not support the preceding narration')
        if mode not in ORIGINAL_MODES:raise ValueError('Unknown original-footage mode')
        if not isinstance(event.get('purpose'),str) or not event['purpose'].strip():raise ValueError('Original segment needs an editorial reason, not padding')
        for a,b in used.get(asset['sha256'],[]):
            if max(a,start)<min(b,start+source_duration)-.001:raise ValueError('Original segments repeat source intervals')
        used.setdefault(asset['sha256'],[]).append((start,start+source_duration))
        scene_label=scene.get('footage_label')
        footage_label=(SILENT_LABEL if mode=='silent_demo' else
                       f'{scene_label.strip()} · 原声保留' if isinstance(scene_label,str) and scene_label.strip() else '原声保留')
        shot=dict(kind='video',mode=mode,asset=scene['asset'],source_start=start,duration=duration,
                  weight=window['end_frame']-window['start_frame'],scene_id=scene['id'],phase='无声演示' if mode=='silent_demo' else '原片原声',
                  headline='',credit=scene['credit'],footage_label=footage_label,
                  review_note=scene['review_note'],purpose=event['purpose'],quote_evidence=event.get('quote_evidence'),
                  silent_evidence=event.get('silent_evidence'))
        if source_duration!=duration:shot['source_duration']=source_duration
        if 'tail_picture_hold_frames' in event:
            frames=event['tail_picture_hold_frames']
            if mode!='quote' or type(frames) is not int or not 1<=frames<=min(24,window['end_frame']-window['start_frame']-1):
                raise ValueError('A quote tail picture hold must be 1..24 frames within its reviewed window')
            shot['tail_picture_hold_frames']=frames
        for key in ('source_crop', 'source_crop_reviewed', 'background_style'):
            if key in scene:shot[key]=scene[key]
        if scene.get('source_crop') is not None:shot['footage_label']+=' · 局部裁切'
        shots.append({**window,'shots':[shot]})
    # Complete quotation identity/range checks happen before expensive rendering.
    from .source_audio import original_windows
    original_windows([dict(s['shots'][0],start_frame=s['start_frame']) for s in shots],records,
                     timing.get('total_duration_seconds',timing.get('retiming',{}).get('total_duration_seconds',60)))
    return shots,used
