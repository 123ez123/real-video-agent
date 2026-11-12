"""Read-only-source motion phase probe. Never changes renderer or QA thresholds."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image

from real_video_agent.minute_pipeline import still_motion_filter,video_composite_filter,probe
from real_video_agent.download_support import digest
from real_video_agent.review_evidence import boundary_score


def execute(args):
    p=subprocess.run([str(x) for x in args],capture_output=True,timeout=180)
    if p.returncode:raise RuntimeError(p.stderr.decode('utf-8','replace')[-4000:])
    return p.stdout


def frames(path,start,count,size):
    w,h=size
    raw=execute(['ffmpeg','-v','error','-i',path,'-vf',f"select='between(n,{start},{start+count-1})',crop={w}:{h}:60:330",
                 '-fps_mode','passthrough','-frames:v',count,'-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
    return np.frombuffer(raw,np.uint8).reshape((-1,h,w,3))


def replay(project,out,index,mode):
    rendered=project/'rendered';timeline=json.loads((rendered/'timeline.json').read_text('utf-8'))
    shot=timeline['shots'][index];count=shot['end_frame']-shot['start_frame']
    size=Image.open(rendered/f'evidence-{index:03}.png').size
    motion=still_motion_filter(shot['motion_group_frames'],offset_frames=shot['motion_offset_frames'],size=size)
    graph=video_composite_filter(shot,motion)
    if mode=='after_fps':graph=graph.replace('fps=30[v]','fps=30,setpts=PTS-STARTPTS[v]')
    elif mode=='before_fps':graph=graph.replace('fps=30[v]','setpts=PTS-STARTPTS,fps=30[v]')
    elif mode!='baseline':raise ValueError(mode)
    # Both lossless selected pixels and the production encoder see exactly the
    # same graph output. This separates composition phase from codec effects.
    start=count-2 if index==9 else 0
    w,h=size
    graph+=f";[out]split=2[enc][raw];[raw]select='between(n,{start},{start+1})',crop={w}:{h}:60:330,format=rgb24[roi]"
    target=out/f'{mode}-{index:03}.mp4'
    raw=execute(['ffmpeg','-v','error','-y','-ss',shot['source_start'],'-i',timeline['assets'][shot['asset']]['file'],
        '-loop','1','-framerate','30','-i',rendered/f'graphic-{index:03}.png',
        '-loop','1','-framerate','30','-i',rendered/f'evidence-{index:03}.png',
        '-loop','1','-framerate','30','-i',rendered/f'title-{index:03}.png',
        '-filter_complex',graph,'-map','[enc]','-frames:v',count,'-an','-c:v','libx264','-preset','veryfast','-crf','19','-threads','4',target,
        '-map','[roi]','-fps_mode','passthrough','-frames:v','2','-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
    lossless=np.frombuffer(raw,np.uint8).reshape((-1,h,w,3))
    compressed=frames(target,start,2,size)
    return dict(index=index,file=str(target),filter=graph,stream_start=probe(target)['streams'][0].get('start_time')),lossless,compressed


def run(project,out):
    project=project.resolve();out.mkdir(parents=True,exist_ok=True);rendered=project/'rendered'
    timeline=json.loads((rendered/'timeline.json').read_text('utf-8'));left,right=timeline['shots'][9:11]
    size=Image.open(rendered/'evidence-009.png').size;w,h=size
    reference_start=55;reference_count=12
    raw=execute(['ffmpeg','-v','error','-loop','1','-framerate','30','-i',rendered/'evidence-009.png',
        '-vf',still_motion_filter(left['motion_group_frames'],offset_frames=reference_start,size=size),
        '-frames:v',reference_count,'-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
    reference=np.frombuffer(raw,np.uint8).reshape((-1,h,w,3))
    def phases(arrays):
        result=[]
        for item in arrays:
            scores=[float(np.abs(item.astype(np.int16)-ref.astype(np.int16)).mean()) for ref in reference]
            best=min(scores)
            result.append(dict(best_reference_frames=[reference_start+i for i,x in enumerate(scores) if x<=best+1e-9],mad=best,
                               scores={str(reference_start+i):x for i,x in enumerate(scores)}))
        return result
    actual=np.concatenate([frames(rendered/'shot-009.mp4',57,2,size),frames(rendered/'shot-010.mp4',0,2,size)])
    final=frames(rendered/'one-minute-final.mp4',right['start_frame']-2,4,size)
    report=dict(source_film_sha256=digest(rendered/'one-minute-final.mp4'),plane_sha256=digest(rendered/'evidence-009.png'),
        size=size,group_frames=left['motion_group_frames'],left_offset=left['motion_offset_frames'],right_offset=right['motion_offset_frames'],
        planned_reference_57_60=boundary_score(reference[2:6]),actual_segments=dict(boundary=boundary_score(actual),phases=phases(actual)),
        actual_final=dict(boundary=boundary_score(final),phases=phases(final)),replays={},
        reference_filter=still_motion_filter(left['motion_group_frames'],offset_frames=reference_start,size=size),
        limits=['Pixel phase evidence only; not subjective motion or hearing approval.','Runtime supersampling and existing boundary_score thresholds unchanged within this probe.'])
    for mode in ['after_fps','before_fps']:
        with ThreadPoolExecutor(max_workers=2) as pool:
            replayed=list(pool.map(lambda i:replay(project,out,i,mode),(9,10)))
        lossless=np.concatenate([x[1] for x in replayed]);compressed=np.concatenate([x[2] for x in replayed])
        report['replays'][mode]=dict(shots=[x[0] for x in replayed],lossless=dict(boundary=boundary_score(lossless),phases=phases(lossless)),
                                    encoded=dict(boundary=boundary_score(compressed),phases=phases(compressed)))
        (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
        print(mode,report['replays'][mode]['lossless']['boundary'],report['replays'][mode]['encoded']['boundary'],flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('project',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args();run(args.project,args.out)
