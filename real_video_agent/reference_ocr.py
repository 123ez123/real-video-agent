"""Extract burned-in reference captions with timestamped OCR candidates.

This is OCR of supplied frames, not heard/transcribed audio. Candidate text and
confidence are retained for review; unreviewed output is not called verbatim.
"""
import argparse,csv,io,json,os,re,subprocess
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from .core import run,write_json


def extract(video,out,duration=60,sample_fps=2,tessdata=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    # This directory is an OCR scratch output. Remove only generated frame names
    # so a shorter rerun cannot include stale frames from a previous input.
    for old in out.glob('frame-*.png'):
        if re.fullmatch(r'frame-\d+\.png',old.name):old.unlink()
    run(['ffmpeg','-v','error','-y','-i',video,'-t',str(duration),'-vf',f'fps={sample_fps},crop=iw*0.92:ih*0.25:iw*0.04:ih*0.75',out/'frame-%04d.png'])
    def read(path):
        cmd=['tesseract',str(path),'stdout','--tessdata-dir',str(tessdata),'-l','chi_sim+eng','--psm','6','-c','tessedit_create_tsv=1']
        p=subprocess.run(cmd,capture_output=True,text=True,env={**os.environ,'OMP_THREAD_LIMIT':'1'},check=True)
        groups={}
        for row in csv.DictReader(io.StringIO(p.stdout),delimiter='\t'):
            if row.get('text','').strip() and float(row['conf'])>=25:
                key=(row['block_num'],row['par_num'],row['line_num']);groups.setdefault(key,[]).append(row)
        candidates=[]
        for rows in groups.values():
            text=''.join(r['text'].strip() for r in rows)
            if len(re.findall(r'[\u4e00-\u9fff]',text))>=3:
                candidates.append({'text':text,'confidence':sum(float(r['conf']) for r in rows)/len(rows)})
        best=max(candidates,key=lambda x:len(re.findall(r'[\u4e00-\u9fff]',x['text']))*x['confidence'],default={'text':'','confidence':0})
        return {'time':(int(path.stem.split('-')[-1])-1)/sample_fps,**best}
    with ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(read,sorted(out.glob('frame-*.png'))))
    spans=[]
    for row in rows:
        text=row['text']
        if not text:continue
        if spans and row['time']-spans[-1]['last_sample']<=1/sample_fps+.01 and SequenceMatcher(None,text,spans[-1]['text']).ratio()>=.85:
            spans[-1]['end']=row['time']+1/sample_fps;spans[-1]['last_sample']=row['time']
            if row['confidence']>spans[-1]['confidence']:spans[-1]['text']=text;spans[-1]['confidence']=row['confidence']
        else:spans.append({'start':row['time'],'end':row['time']+1/sample_fps,'last_sample':row['time'],'text':text,'confidence':row['confidence']})
    result={'method':'burned-caption OCR; not audio ASR','sample_fps':sample_fps,'review_required':True,'rows':rows,'captions':spans}
    write_json(out/'ocr-captions.json',result);return result

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('video');p.add_argument('out');p.add_argument('--tessdata',required=True);a=p.parse_args();r=extract(a.video,a.out,tessdata=a.tessdata);print(json.dumps(r['captions'],ensure_ascii=False,indent=2))
