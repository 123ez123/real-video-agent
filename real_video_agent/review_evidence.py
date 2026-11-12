"""Decoded cut evidence: catch still-image resets hidden by midpoint sampling."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

from .download_support import digest, write_json
from .minute_pipeline import run, capture_plane, capture_origin


def boundary_score(arrays):
    """Two complementary decoded-pixel checks, with explicit noise baselines.

    A whole-ROI mean dilutes small moving text/edges in a mostly blank post.
    The strongest 5% of per-pixel differences keeps those changes visible while
    rejecting single-pixel codec speckles. Neither score is a listening or
    semantic-quality judgement. Neighbor frames estimate local motion/noise.
    """
    arrays=[np.asarray(a) for a in arrays]
    if len(arrays)!=4 or len({a.shape for a in arrays})!=1:
        raise ValueError('Four equal-size frames are needed for boundary review')
    if any(a.size==0 or a.ndim not in (2,3) or not np.isfinite(a).all() for a in arrays):
        raise ValueError('Boundary frames must be nonempty finite images')
    differences=[];edge_differences=[]
    for a,b in zip(arrays,arrays[1:]):
        delta=np.abs(a.astype(float)-b.astype(float))
        if delta.ndim==3:delta=delta.mean(axis=2)
        flat=delta.ravel();count=max(1,int(np.ceil(flat.size*.05)))
        differences.append(float(flat.mean()))
        edge_differences.append(float(np.partition(flat,flat.size-count)[-count:].mean()))
    baseline=(differences[0]+differences[2])/2
    threshold=max(3.0,baseline*4+.5)
    edge_baseline=(edge_differences[0]+edge_differences[2])/2
    edge_threshold=max(12.0,edge_baseline*4+2.0)
    mean_pass=differences[1]<=threshold
    edge_pass=edge_differences[1]<=edge_threshold
    failures=[]
    if not mean_pass:failures.append('whole_roi_boundary_change')
    if not edge_pass:failures.append('sparse_edge_boundary_change')
    return dict(neighbor_mad=baseline,boundary_mad=differences[1],threshold=threshold,
                top_pixel_fraction=.05,neighbor_top_mad=edge_baseline,boundary_top_mad=edge_differences[1],
                top_threshold=edge_threshold,mean_passed=mean_pass,sparse_edge_passed=edge_pass,
                passed=mean_pass and edge_pass,failure_reasons=failures)


def motion_cut_review(out, shots):
    """Inspect the actual compressed film, excluding fixed titles and backgrounds.

    This detects abrupt same-capture boundary changes, not semantic quality or
    human-perceived smoothness. New source changes remain visual-review tasks.
    """
    out=Path(out);dest=out/'review/motion';dest.mkdir(parents=True,exist_ok=True)
    cuts=[]
    for left,right in zip(shots,shots[1:]):
        if (left.get('community_capture') and right.get('community_capture') and
            left.get('motion_group_id') is not None and left['motion_group_id']==right.get('motion_group_id')):
            n=right['start_frame']
            if n>=2 and right['end_frame']>n+1:cuts.append((n,right))
    indices=sorted({n+d for n,_ in cuts for d in (-2,-1,0,1)})
    rows=[]
    if indices:
        expression='+'.join(f'eq(n\\,{i})' for i in indices)
        run(['ffmpeg','-v','error','-y','-i',out/'one-minute-final.mp4','-vf',f'select={expression}',
             '-fps_mode','vfr','-frames:v',len(indices),dest/'frame-%04d.png'])
        paths={n:dest/f'frame-{i+1:04d}.png' for i,n in enumerate(indices)}
        sheet=Image.new('RGB',(1200,len(cuts)*210),'#101113');draw=ImageDraw.Draw(sheet)
        for row,(n,shot) in enumerate(cuts):
            plane=capture_plane(shot);w,h=plane.size;x,y=capture_origin(shot,plane);roi=(x,y,x+w,y+h)
            frames=[Image.open(paths[n+d]).convert('RGB').crop(roi) for d in (-2,-1,0,1)]
            score=boundary_score([np.asarray(im) for im in frames])
            for col,im in enumerate(frames):
                im.thumbnail((295,180));sheet.paste(im,(col*300,row*210+25));draw.text((col*300+5,row*210+5),f'frame {n+col-2}',fill='#D1FE17')
            rows.append(dict(frame=n,seconds=n/30,source_id=shot['community_capture'].get('source_id'),roi=list(roi),**score))
        sheet.save(dest/'contact.jpg')
    report=dict(sha256=digest(out/'one-minute-final.mp4'),cuts=rows,passed=all(r['passed'] for r in rows),
                method='Decoded screenshot ROI mean plus strongest 5% pixel MAD, each compared with immediate neighbors; no subjective motion approval',
                applicable_cut_count=len(cuts),status='checked' if cuts else 'not_applicable',
                coverage='Adjacent same-capture motion groups only; source changes require visual review')
    write_json(dest/'audit.json',report)
    return report
