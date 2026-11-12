"""Compare actual source-bound composites across intermediate compression modes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image

from real_video_agent.minute_pipeline import still_motion_filter,video_composite_filter,capture_origin
from real_video_agent.download_support import digest
from real_video_agent.review_evidence import boundary_score


def execute(args, *, cwd=None):
    p=subprocess.run([str(a) for a in args],capture_output=True,cwd=cwd,timeout=240)
    if p.returncode:raise RuntimeError(p.stderr.decode('utf-8','replace')[-4000:])
    return p.stdout


def sample(path,start,count,size,origin):
    w,h=size;x,y=origin
    raw=execute(['ffmpeg','-v','error','-i',path,'-vf',f"select='between(n,{start},{start+count-1})',crop={w}:{h}:{x}:{y}",
        '-fps_mode','passthrough','-frames:v',count,'-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
    return np.frombuffer(raw,np.uint8).reshape((-1,h,w,3))


def encode_intermediate(rendered,timeline,index,out,crf=0):
    shot=timeline['shots'][index];size=Image.open(rendered/f'evidence-{index:03}.png').size
    motion=still_motion_filter(shot['motion_group_frames'],offset_frames=shot['motion_offset_frames'],size=size)
    target=out/f'crf{crf}-shot-{index:03}.mp4'
    execute(['ffmpeg','-v','error','-y','-ss',shot['source_start'],'-i',timeline['assets'][shot['asset']]['file'],
        '-loop','1','-framerate','30','-i',rendered/f'graphic-{index:03}.png',
        '-loop','1','-framerate','30','-i',rendered/f'evidence-{index:03}.png',
        '-loop','1','-framerate','30','-i',rendered/f'title-{index:03}.png',
        '-filter_complex',video_composite_filter(shot,motion),'-map','[out]',
        '-frames:v',shot['end_frame']-shot['start_frame'],'-an','-c:v','libx264','-preset','veryfast','-crf',crf,'-threads','4',target])
    return target


def final_pair(rendered,paths,out,label,crf,absolute_start):
    manifest=out/f'{label}-concat.txt'
    manifest.write_text(''.join(f"file '{p.as_posix()}'\n" for p in paths),'utf-8')
    picture=out/f'{label}-picture.mp4';target=out/f'{label}-final.mp4'
    execute(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',manifest,'-c','copy',picture])
    # Subtitle timing is offset to the original film while final output returns
    # to zero. Encoder history before this pair still differs from full film.
    vf=f'setpts=PTS+{absolute_start}/TB,ass=subtitles.ass,setpts=PTS-STARTPTS'
    execute(['ffmpeg','-v','error','-y','-i',picture,'-vf',vf,'-an','-c:v','libx264','-preset','medium',
        '-crf',crf,'-threads','4','-movflags','+faststart',target],cwd=rendered)
    return target


def run(project,out,cut):
    project=project.resolve();out=out.resolve();out.mkdir(parents=True,exist_ok=True);rendered=project/'rendered'
    timeline=json.loads((rendered/'timeline.json').read_text('utf-8'))
    right_index=next(i for i,s in enumerate(timeline['shots']) if s['start_frame']==cut);left_index=right_index-1
    left,right=timeline['shots'][left_index:right_index+1]
    if any(s['kind']!='video' or not s.get('community_capture') for s in (left,right)):raise ValueError('Probe requires two video composites with a common screenshot')
    if digest(rendered/f'evidence-{left_index:03}.png')!=digest(rendered/f'evidence-{right_index:03}.png'):raise ValueError('Evidence planes differ')
    plane=Image.open(rendered/f'evidence-{right_index:03}.png');size=plane.size;origin=capture_origin(right,plane);w,h=size
    left_frames=left['end_frame']-left['start_frame']
    old_paths=[rendered/f'shot-{i:03}.mp4' for i in (left_index,right_index)]
    old=np.concatenate([sample(old_paths[0],left_frames-2,2,size,origin),sample(old_paths[1],0,2,size,origin)])
    actual=sample(rendered/'one-minute-final.mp4',cut-2,4,size,origin)
    motion=still_motion_filter(right['motion_group_frames'],offset_frames=right['motion_offset_frames']-2,size=size)
    raw=execute(['ffmpeg','-v','error','-loop','1','-framerate','30','-i',rendered/f'evidence-{right_index:03}.png',
        '-vf',motion,'-frames:v','4','-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
    reference=np.frombuffer(raw,np.uint8).reshape((-1,h,w,3))
    report=dict(source_film_sha256=digest(rendered/'one-minute-final.mp4'),cut_frame=cut,indices=[left_index,right_index],
        plane_size=size,roi_origin=origin,reference_filter=motion,reference=boundary_score(reference),
        original_segments=boundary_score(old),original_final=boundary_score(actual),experiments={},
        limits=['Same source ranges, generated planes and screenshot motion; no QA threshold change.',
                'Pair re-encodes retain original subtitle times but not earlier full-film encoder history.',
                'A passing pair is a candidate repair, not full-film approval; all final cuts must be checked again.'])
    print('original',report['original_final'],flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        new_paths=list(pool.map(lambda i:encode_intermediate(rendered,timeline,i,out,0),(left_index,right_index)))
    lossless=np.concatenate([sample(new_paths[0],left_frames-2,2,size,origin),sample(new_paths[1],0,2,size,origin)])
    report['lossless_segments']=boundary_score(lossless)
    report['lossless_reference_mad']=[float(np.abs(a.astype(np.int16)-b.astype(np.int16)).mean()) for a,b in zip(lossless,reference)]
    report['file_sizes']=dict(original=[p.stat().st_size for p in old_paths],lossless=[p.stat().st_size for p in new_paths])
    for label,paths,crf in [('old19-final19',old_paths,19),('lossless-final19',new_paths,19),('lossless-final16',new_paths,16)]:
        target=final_pair(rendered,paths,out,label,crf,left['start'])
        pixels=sample(target,left_frames-2,4,size,origin);score=boundary_score(pixels)
        report['experiments'][label]=dict(file=str(target),score=score)
        (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
        print(label,score,flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('project',type=Path);parser.add_argument('out',type=Path)
    parser.add_argument('--cut',type=int,default=1117)
    args=parser.parse_args();run(args.project,args.out,args.cut)
