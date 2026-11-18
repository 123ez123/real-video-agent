"""Commentary revision: cite a bounded, relevant eight-second source excerpt.
Input is supplied separately; source footage is not included in repository.
python render_cited.py --source /path/to/yonkers-astra-sol.mp4
"""
import argparse, subprocess, math, json, hashlib
from pathlib import Path
from PIL import Image,ImageDraw
import render as base
P=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--source',required=True);a=parser.parse_args()
source=Path(a.source)
start=base.cue(5,'把一座城市');length=8.0
# Preserve each original half fully; juxtapose without changing speed or relative time.
read=subprocess.Popen(['ffmpeg','-v','error','-i',str(source),'-t',str(length),'-filter_complex','[0:v]split[a][b];[a]crop=iw:ih/2:0:0,scale=592:296[top];[b]crop=iw:ih/2:0:ih/2,scale=592:296[bot];[top][bot]hstack','-r','30','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
frames=[]
while True:
 raw=read.stdout.read(1184*296*3)
 if not raw:break
 if len(raw)!=1184*296*3:raise RuntimeError('short decoded source frame')
 frames.append(Image.frombytes('RGB',(1184,296),raw))
assert read.wait()==0 and len(frames)==240
out=P/'Astra社区测评_原片引用修订版.mp4'
cmd=['ffmpeg','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1280x720','-r','30','-i','-','-i',str(base.ROOT/'Astra省下的成本值不值_社区测评解读.mp3'),'-c:v','libx264','-preset','fast','-crf','22','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-t',str(base.TOTAL),'-movflags','+faststart',str(out)]
def frame(t):
 im=base.frame(t)
 if start<=t<start+length:
  d=ImageDraw.Draw(im);d.rectangle((0,0,1280,628),fill=base.BG)
  base.text(d,(48,30),'COMMUNITY TEST  /  原始片段引用',19,base.LIME,True)
  base.text(d,(48,92),'城市机甲，实际生成了什么？',40,base.FG,True)
  base.text(d,(48,158),'Simon Willison 公开实测 · Codex CLI / Ultra',23,base.GREY)
  im.paste(frames[min(239,int((t-start)*30))],(48,244))
  base.text(d,(48,209),'GPT-6.2 Astra',25,base.LIME,True)
  base.text(d,(660,209),'GPT-6.2 Sol',25,base.FG,True)
  base.text(d,(48,557),'出处：simonwillison.net · 2026-11-17 · 作者原片节选',21,base.GREY)
  base.text(d,(48,592),'原片上下画面改为左右排列；正常速度；保留原片署名。地图 © OpenStreetMap 贡献者',18,base.GREY)
 return im
with open(P/'cited-render.log','w') as log:
 proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=log)
 for n in range(math.ceil(base.TOTAL*30)):
  t=n/30;im=frame(t)
  if n in [round(start*30)+2,round(start*30)+60,round(start*30)+180]:im.save(P/f'cited-qa-{n}.png')
  proc.stdin.write(im.tobytes())
  if n%1800==0:print(f'{t:.0f}/{base.TOTAL:.1f}',flush=True)
 proc.stdin.close();assert proc.wait()==0
manifest={'output':out.name,'source_page':'https://simonwillison.net/2026/Nov/17/gpt62-astra-and-sol/','author':'Simon Willison','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'source_range':[0,8],'destination_range':[start,start+length],'speed':1,'layout_change':'top/bottom to left/right, each original half preserved in full','original_audio':'source has no audio; existing narration retained','rights':'User requested credited excerpts for commentary. Attribution is not a license; no license claimed; not published.','wearenocode_status':'Original media retrieval failed (HTML Site Unavailable instead of video), remains explicitly original diagrams.'}
P.joinpath('citation-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
