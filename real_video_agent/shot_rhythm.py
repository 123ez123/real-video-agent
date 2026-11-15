"""Conservative render-segment coalescing and source-timeline rhythm evidence.

Neither merging jobs nor counting metadata proves better pacing. A source clip
can contain its own edits; those require the existing source-frame inspection.
"""
from copy import deepcopy
import math


EPSILON=1e-6
ORIGINAL_MODES={'original','immersive','quote','silent_demo'}
TIMING_KEYS={'weight','duration','duration_frames','source_start','start','end','start_frame','end_frame',
             'coalesced_input_segments'}
GRAPHIC_KEYS=('brand','label','theme','phase','headline','headline_accent','credit','footage_label',
              'quote','community_capture','metrics','comparison_layout','comparison_panels',
              'background_style','energetic','crop','framing')


def _number(value,name):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError(f'{name} must be finite')
    return float(value)


def _durations(section):
    shots=section.get('shots',[])
    if not shots:return []
    if 'start_frame' in section and 'end_frame' in section:
        first=section['start_frame'];last=section['end_frame']
        if any(isinstance(x,bool) or not isinstance(x,int) for x in (first,last)) or first<0 or last<=first:
            raise ValueError('Section needs positive integer frame boundaries')
        if any('duration_frames' in s for s in shots):
            if any(isinstance(s.get('duration_frames'),bool) or not isinstance(s.get('duration_frames'),int) or s['duration_frames']<=0 for s in shots) or sum(s['duration_frames'] for s in shots)!=last-first:
                raise ValueError('Explicit shot frame durations must exactly cover the section')
            return [s['duration_frames']/30 for s in shots]
        weights=[_number(s.get('weight',1),'Shot weight') for s in shots]
        if any(w<=0 for w in weights):raise ValueError('Shot weights must be positive')
        total=sum(weights);acc=0;begin=first;result=[]
        for i,weight in enumerate(weights):
            acc+=weight;stop=last if i==len(weights)-1 else round(first+(last-first)*acc/total)
            if stop<=begin:raise ValueError('Section allocates an empty render segment')
            result.append((stop-begin)/30);begin=stop
        return result
    result=[]
    for shot in shots:
        duration=shot.get('duration')
        if duration is None:result.append(None);continue
        duration=_number(duration,'Shot duration')
        if duration<=0:raise ValueError('Shot duration must be positive')
        result.append(duration)
    return result


def _mode(shot,section=None):
    return shot.get('mode',(section or {}).get('mode','narration'))


def _mergeable(left,right,left_duration,right_duration,section):
    if section.get('clause') is None or left_duration is None or right_duration is None:return False
    if section.get('mode') in ORIGINAL_MODES:return False
    if left.get('kind')!='video' or right.get('kind')!='video':return False
    if _mode(left,section)!=_mode(right,section) or _mode(left,section) in ORIGINAL_MODES:return False
    if left.get('quote') or right.get('quote') or left.get('quote_evidence') or right.get('quote_evidence'):return False
    if not left.get('asset') or left['asset']!=right.get('asset'):return False
    if not left.get('scene_id') or left['scene_id']!=right.get('scene_id'):return False
    # Unknown future fields also block merging when different, so a new visual
    # transform cannot accidentally be erased by an old coalescer.
    if {k:v for k,v in left.items() if k not in TIMING_KEYS}!={k:v for k,v in right.items() if k not in TIMING_KEYS}:return False
    left_start=_number(left['source_start'],'Source start');right_start=_number(right['source_start'],'Source start')
    if left_start<0 or right_start<0:raise ValueError('Source start must be nonnegative')
    return abs(left_start+left_duration-right_start)<=EPSILON


def coalesce_continuous_shots(sections):
    """Merge redundant jobs within one section, preserving source/graphic state.

    Weights may be relative, so actual source durations are derived from the
    section's frame allocation. Without frame boundaries or explicit durations,
    the function leaves the jobs untouched rather than guessing a time unit.
    Original-sound and quote passages are never changed by this operation.
    """
    result=deepcopy(sections)
    for section in result:
        durations=_durations(section);merged=[];lengths=[]
        for shot,duration in zip(section.get('shots',[]),durations):
            if merged and _mergeable(merged[-1],shot,lengths[-1],duration,section):
                previous=merged[-1]
                previous['weight']=previous.get('weight',1)+shot.get('weight',1)
                if 'duration_frames' in previous and 'duration_frames' in shot:
                    previous['duration_frames']+=shot['duration_frames']
                previous['duration']=lengths[-1]+duration
                previous['coalesced_input_segments']=previous.get('coalesced_input_segments',1)+shot.get('coalesced_input_segments',1)
                lengths[-1]+=duration
                for key in ('end','end_frame'):
                    if key in shot:previous[key]=shot[key]
            else:merged.append(shot);lengths.append(duration)
        section['shots']=merged
    return result


def _bounds(shot):
    if 'start_frame' in shot and 'end_frame' in shot:
        start=_number(shot['start_frame'],'Start frame')/30;end=_number(shot['end_frame'],'End frame')/30
    else:
        start=_number(shot.get('start'),'Shot start')
        end=_number(shot['end'],'Shot end') if 'end' in shot else start+_number(shot.get('duration'),'Shot duration')
    if start<0 or end<=start:raise ValueError('Timeline shot range must be positive')
    return start,end


def _image_key(shot):
    capture=shot.get('community_capture')
    if capture:return ('capture',capture.get('sha256') or capture.get('path'),tuple(capture.get('crop') or ()),shot.get('asset'),shot.get('background_style'))
    return ('graphic',repr([(k,shot.get(k)) for k in GRAPHIC_KEYS]))


def _continuous(left,right,left_length):
    if left.get('kind')!=right.get('kind'):return False
    if left.get('kind')=='video':
        from .source_audio import reviewed_source_duration
        return (left.get('asset')==right.get('asset') and left.get('scene_id')==right.get('scene_id') and
                abs(_number(left['source_start'],'Source start')+reviewed_source_duration(dict(left,duration=left_length))-_number(right['source_start'],'Source start'))<=EPSILON)
    return _image_key(left)==_image_key(right)


def rhythm_report(timeline):
    """Describe source-continuous runs, not pixel-detected physical shot cuts.

    Supply ``expected_original_windows`` (normally timing.pause_windows) when
    checking preservation against the planned windows. Without it the report
    only describes actual original-sound segments and leaves preservation null.
    """
    from .source_audio import reviewed_source_duration
    shots=timeline.get('shots',[])
    if not shots:raise ValueError('Rhythm report requires a nonempty rendered timeline')
    bounds=[_bounds(s) for s in shots];runs=[];jumps=[];graphics=[];original=[]
    for i,(shot,(start,end)) in enumerate(zip(shots,bounds)):
        if i and abs(bounds[i-1][1]-start)>EPSILON:raise ValueError('Rhythm timeline must be continuous and ordered')
        length=end-start
        if i and _continuous(shots[i-1],shot,bounds[i-1][1]-bounds[i-1][0]):
            runs[-1].update(end=end,duration=end-runs[-1]['start']);runs[-1]['render_indices'].append(i)
        else:runs.append(dict(start=start,end=end,duration=length,kind=shot.get('kind'),asset=shot.get('asset'),scene_id=shot.get('scene_id'),render_indices=[i]))
        if i:
            previous=shots[i-1]
            if any(previous.get(k)!=shot.get(k) for k in GRAPHIC_KEYS):graphics.append(dict(at=start,before=i-1,after=i))
            if previous.get('kind')==shot.get('kind')=='video' and previous.get('asset')==shot.get('asset'):
                prior_end=_number(previous['source_start'],'Source start')+reviewed_source_duration(dict(previous,duration=bounds[i-1][1]-bounds[i-1][0]))
                current_start=_number(shot['source_start'],'Source start')
                if abs(prior_end-current_start)>EPSILON:
                    jumps.append(dict(at=start,asset=shot.get('asset'),previous_source_end=prior_end,next_source_start=current_start,
                                      source_delta_seconds=current_start-prior_end,original_mode_boundary=_mode(previous)!=_mode(shot)))
        if _mode(shot) in ORIGINAL_MODES:
            source_start=_number(shot['source_start'],'Source start')
            row=dict(start=start,end=end,duration=length,mode=_mode(shot),asset=shot.get('asset'),
                     source_start=source_start,source_end=source_start+reviewed_source_duration(dict(shot,duration=length)),render_indices=[i],quote_evidence=shot.get('quote_evidence'),silent_evidence=shot.get('silent_evidence'))
            if (original and abs(original[-1]['end']-start)<=EPSILON and original[-1]['asset']==row['asset'] and
                abs(original[-1]['duration']-(original[-1]['source_end']-original[-1]['source_start']))<=EPSILON and
                original[-1]['mode']==row['mode'] and abs(original[-1]['source_end']-source_start)<=EPSILON and
                original[-1]['quote_evidence']==row['quote_evidence'] and original[-1]['silent_evidence']==row['silent_evidence']):
                original[-1].update(end=end,duration=end-original[-1]['start'],source_end=row['source_end']);original[-1]['render_indices'].append(i)
            else:original.append(row)
    expected=timeline.get('expected_original_windows');preserved=None
    if expected is not None:
        if not isinstance(expected,list):raise ValueError('Expected original windows must be a list')
        preserved=len(expected)==len(original)
        for planned,actual in zip(expected,original):
            start,end=_bounds(planned)
            if abs(start-actual['start'])>EPSILON or abs(end-actual['end'])>EPSILON:preserved=False
            for key in ('asset','mode','source_start','source_end'):
                if key in planned and planned[key]!=actual[key]:preserved=False
    lengths=[r['duration'] for r in runs];ordered=sorted(lengths);middle=len(ordered)//2
    median=ordered[middle] if len(ordered)%2 else (ordered[middle-1]+ordered[middle])/2
    return dict(render_segments=len(shots),source_continuous_content_runs=len(runs),
                estimated_content_changes=max(0,len(runs)-1),content_runs=runs,
                short_render_segments_under_1s=sum(end-start<1-EPSILON for start,end in bounds),
                short_content_runs_under_1s=sum(x<1-EPSILON for x in lengths),
                median_content_run_seconds=median,mean_content_run_seconds=sum(lengths)/len(lengths),
                same_asset_source_jump_count=len(jumps),same_asset_source_jumps=jumps,
                graphic_changes=graphics,original_windows=original,original_window_count=len(original),
                original_seconds=sum(w['duration'] for w in original),original_windows_preserved=preserved,
                preservation_check='checked_against_expected_windows' if expected is not None else 'not_evaluated_no_expected_windows',
                limits=['Source-continuous reviewed-scene runs are not pixel-detected physical shot cuts',
                        'Source clips may already contain cuts; inspect original frames',
                        'Fewer render jobs alone do not demonstrate improved motion, narration or aesthetic quality'])
