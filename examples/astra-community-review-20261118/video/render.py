"""Original editorial MG preview. No third-party footage; no benchmark simulation.
Run: python render.py [--stills] . Pillow + system FFmpeg; all timings derived
from the existing narration's word boundaries, never retime approved narration.
"""
import json, math, subprocess, bisect, re, hashlib, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
P=Path(__file__).resolve().parent; ROOT=P.parent
W,H,FPS=1280,720,30
BG='#131517'; FG='#F1F2ED'; LIME='#D1FE17'; GREY='#92998F'; DIM='#30362E'; BLUE='#8BBAC5'
fonts={}
def font(n,bold=False):
 k=n,bold
 if k not in fonts:fonts[k]=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+('Bold' if bold else 'Regular')+'.ttc',n)
 return fonts[k]
EPISODE=json.loads(P.joinpath('episode.json').read_text())
paras=EPISODE['paragraphs']
dur=EPISODE['durations']; starts=[];acc=0
for d in dur:starts.append(acc);acc+=d+.28
TOTAL=acc-.28
words=[]
for i,p in enumerate(paras):
 for w in EPISODE['segments'][i]['words']:
  words.append(dict(w,t=starts[i]+w['offset']/1e7,end=starts[i]+(w['offset']+w['duration'])/1e7,para=i))
def cue(i,needle):
 c=paras[i].index(needle)
 return next((w['t'] for w in words if w['para']==i and w['char_end']>c),starts[i])
# Manually curated semantic visual changes; source and labels are visible.
scenes=[]
def scene(i,needle,kind,title,sub=''):
 scenes.append(dict(start=cue(i,needle),kind=kind,title=title,sub=sub,para=i))
scene(0,'这份','hook','省下成本，赢下作品？','社区实测解读 · 非本频道亲测')
scene(0,'同样做网站','tasks','三道创作题','WeAreNoCode · 作者评价')
scene(0,'为什么省钱','hook','便宜 ≠ 更满意','估算成本与作品质量，分开看')
scene(1,'先看','tasks','网站 / 机械表 / 游戏','同名 Extra high，不等于同计算预算')
scene(1,'灯具发布页','verdict','结果不是一边倒','作者评价 · Astra 6.2 vs Claude Fable 5.2')
scene(1,'把作者公布','money','估算生成费用','API 等价估算 · 三题记录相加 · 非订阅账单')
scene(1,'构建时间分别','time','完整构建时间','含工具与构建过程，不是纯推理速度')
scene(1,'其中 Claude','limits','这不是同期重跑','Claude 游戏沿用此前产物')
scene(1,'也就是说','ratio','这组案例的取舍','约 1/3 构建时间 · 约 15% 估算费用')
scene(2,'最值得看','game','好看，还得好玩','原创概念示意 · 非测试录像')
scene(2,'车撞到柱子','collision','卡在交互，不在第一眼','按作者描述绘制 · 非原始游戏画面')
scene(2,'Claude 的游戏','choice','作者最终选择 Claude','WeAreNoCode · 游戏项主观评价')
scene(2,'宣传截图','game','截图看不见的交互','原创概念示意 · 非模型实际输出')
scene(2,'你要的是','fork','概念提案 ≠ 可玩产品','视觉偏好 / 功能验收')
scene(3,'机械表则','watch','机械表：平手','原创机械图解 · 非模型实际输出')
scene(3,'这时候','balance','多花钱，未必多得到','只看你在乎的提升')
scene(3,'简单说','cost','生成费只是起点','总成本还包括等待与人工修正')
scene(4,'不过','limits','三道题，不是全能榜','框架不同 / 旧产物 / 允许自修')
scene(5,'复杂三维','city','复杂场景 ≠ 复杂动作','Simon Willison · 作者评价')
scene(5,'把一座城市','transform','城市 → 机甲 → 行走','任务结构示意 · 非原始测试录像')
scene(5,'按他的评价','verdict2','作者更认可此前样例','6.2 Astra / Sol 的变形未达其预期')
scene(5,'这里不是','limits2','不是严格同条件对照','不同日期、档位与框架')
scene(5,'能堆出复杂城市','city','建筑数量不是动作质量','原创概念示意 · 不代表实测输出')
scene(6,'把这些','fork','按任务选择，不按价格站队','基于上述案例的编辑建议')
scene(6,'你预算有限','budget','预算有限：列入候选','Astra 6.2 · 风格探索 / 概念提案')
scene(6,'你要交付','check','要交付，就看验收','网站 / 交互 / 复杂动作')
scene(6,'Claude 在','verdict','没有每道题都领先','作者评价 · 机械表仍是平手')
scene(7,'所以','tool','多一个工具，不是新冠军','基于有限案例的选择建议')
scene(7,'真正要算','cost','算到能交付为止','生成费 + 等待 + 返修')
scene(7,'在这组记录','end','差价，是否换来你需要的成品？','Astra 6.2 / Claude Fable 5.2')
scenes.sort(key=lambda s:s['start']);scenes[0]['start']=0
for i,s in enumerate(scenes):s['end']=scenes[i+1]['start'] if i+1<len(scenes) else TOTAL
# Short subtitle units with original punctuation and exact matching word offsets.
subs=[]
for i,p in enumerate(paras):
 ws=[w for w in words if w['para']==i]; pos=0
 for m in re.finditer(r'[^，。？！；：]+[，。？！；：]?',p):
  text=m.group(); a=m.start()
  # Bound by rendered width, not arbitrary character count (Latin model names).
  bits=[];tmp='';st=a
  for j,ch in enumerate(text):
   if font(30).getlength(tmp+ch)>1070:
    bits.append((st,tmp));st=a+j;tmp=''
   tmp+=ch
  if tmp:bits.append((st,tmp))
  for st,tx in bits:
   relevant=[w for w in ws if w['char_end']>st and w['char_start']<st+len(tx)]
   if relevant:subs.append(dict(start=relevant[0]['t'],end=relevant[-1]['end'],text=tx))
for i,s in enumerate(subs):
 if i+1<len(subs):s['end']=min(s['end']+.18,subs[i+1]['start'])
P.joinpath('timeline.json').write_text(json.dumps(dict(duration=TOTAL,scenes=scenes,subtitles=subs),ensure_ascii=False,indent=2))
def text(d,xy,s,n=30,c=FG,b=False,anchor=None):d.text(xy,s,font=font(n,b),fill=c,anchor=anchor)
def roundrect(d,box,fill,outline=None,r=22,width=2):d.rounded_rectangle(tuple(int(x) for x in box),r,fill=fill,outline=outline,width=width)
def ease(x):x=max(0,min(1,x));return 1-(1-x)**3
def line(d,pts,c=LIME,width=3):d.line(pts,fill=c,width=width,joint='curve')
def pill(d,x,y,s,c=LIME):
 w=font(21,True).getlength(s)+30;roundrect(d,(x,y,x+w,y+38),c,r=19);text(d,(x+15,y+4),s,21,BG,True)
def gear(d,x,y,r,t,c=LIME):
 pts=[]
 for n in range(96):
  a=n*math.tau/96+t;rr=r*(1 if n%8<4 else .82);pts.append((x+rr*math.cos(a),y+rr*math.sin(a)))
 d.polygon(pts,fill=c);d.ellipse((x-r*.55,y-r*.55,x+r*.55,y+r*.55),fill=BG,outline=c,width=2)
 line(d,[(x,y),(x+r*.45*math.cos(-t*2),y+r*.45*math.sin(-t*2))],FG,3)
def watch(d,x,y,t,scale=1):
 sep=(math.sin(t*.7)+1)*50
 for dy,r in [(0,105),(sep,75),(-sep,52)]:gear(d,x,y+dy,r*scale,t*(.22 if r!=75 else -.3),LIME if r!=75 else GREY)
 d.ellipse((x-130*scale,y-130*scale,x+130*scale,y+130*scale),outline=FG,width=2)
 for n in range(12):
  a=n*math.tau/12;line(d,[(x+115*scale*math.cos(a),y+115*scale*math.sin(a)),(x+122*scale*math.cos(a),y+122*scale*math.sin(a))],FG,3)
def browser(d,x,y,w,h,t):
 roundrect(d,(x,y,x+w,y+h),'#22271F',GREY,r=18)
 for k in range(3):d.ellipse((x+18+k*17,y+15,x+24+k*17,y+21),fill=LIME if k==0 else GREY)
 line(d,[(x,y+38),(x+w,y+38)],DIM,2)
 # Lamp is an original conceptual icon, never fake a model website.
 xx=x+w*.65; yy=y+h*.47
 d.polygon([(xx-35,yy),(xx+35,yy),(xx+20,yy-55),(xx-20,yy-55)],fill=LIME)
 line(d,[(xx,yy),(xx,yy+65)],FG,5);line(d,[(xx-35,yy+67),(xx+35,yy+67)],FG,5)
 for j in range(3):line(d,[(x+22,y+80+j*25),(x+w*.42,y+80+j*25)],GREY if j else FG,6)
 roundrect(d,(x+22,y+h-45,x+85,y+h-27),LIME,r=9)
 px=x+20+(math.sin(t)+1)*w*.12;line(d,[(px,y+h-15),(px+30,y+h-15)],LIME,2)
def car(d,x,y):
 roundrect(d,(x-43,y-22,x+43,y+22),LIME,r=12);roundrect(d,(x-17,y-17,x+14,y+17),'#456022',r=4)
 for dy in [-27,22]:
  for dx in [-25,20]:roundrect(d,(x+dx,y+dy,x+dx+12,y+dy+5),FG,r=2)
def road(d,t,collision=False):
 # Original diagram communicating critique, intentionally not a test recreation.
 y=375;roundrect(d,(155,y-105,1125,y+105),'#252C25',r=45)
 for x in range(170,1120,90):line(d,[(x-(t*40)%90,y),(x+40-(t*40)%90,y)],'#4E584C',3)
 xx=310+(t*105)%660
 if collision:xx=min(750,580+t*600)
 car(d,xx,y-47)
 if collision:
  roundrect(d,(790,y-80,820,y-15),GREY,r=6)
  if xx>=735:
   for k in [-1,0,1]:line(d,[(785,y-47),(800+12*k,y-47-35+k*30)],LIME,3)
   pill(d,870,325,'交互卡住')
  if t>1.5:
   d.ellipse((880,390,898,408),outline=FG,width=3)
   line(d,[(889,408),(889,441),(871,460),(889,441),(906,460)],FG,3)
   text(d,(940,428),'行人缺少反应',22,FG)
 else:
  for i in range(5):d.ellipse((240+i*170,475,250+i*170,485),fill=GREY)
def city(d,t):
 for i in range(11):
  x=110+i*93+25*math.sin(t*.3);h=50+(i*37%115);y=500-15*math.sin(i+t*.4)
  d.polygon([(x,y),(x+55,y-13),(x+55,y-h-13),(x,y-h)],fill='#303B2D',outline=GREY)
  d.polygon([(x,y-h),(x+55,y-h-13),(x+77,y-h+3),(x+22,y-h+16)],fill='#536244')
  line(d,[(x+55,y-13),(x+77,y+3),(x+77,y-h+3)],LIME,2)
  for j in range(2):line(d,[(x+8,y-h+20+j*19),(x+38,y-h+13+j*19)],'#67755D',2)
def robot(d,x,y,t):
 bob=math.sin(t*2)*5; y+=bob
 roundrect(d,(x-34,y-110,x+34,y-60),'#35472E',LIME,r=8)
 roundrect(d,(x-58,y-50,x+58,y+45),'#273122',LIME,r=13)
 line(d,[(x-50,y-25),(x-95,y+25),(x-110,y+55)],FG,15);line(d,[(x+50,y-25),(x+95,y+25),(x+110,y+55)],FG,15)
 for k in [-1,1]:line(d,[(x+k*30,y+40),(x+k*45,y+100),(x+k*65+math.sin(t*2)*15,y+145)],LIME,18)
 for k in [-1,1]:d.ellipse((x+k*15-4,y-92,x+k*15+4,y-84),fill=FG)
def frame(t):
 im=Image.new('RGB',(W,H),BG);d=ImageDraw.Draw(im)
 s=scenes[max(0,bisect.bisect_right([s['start'] for s in scenes],t)-1)];u=t-s['start'];kind=s['kind'];p=ease(u/1)
 # Thin travelling orbital traces: continuous yet quiet; main visual also evolves.
 for k in range(4):
  x=(t*22+k*355)%1500-120;line(d,[(x,90),(x+125,90),(x+175,140)],'#283021',1)
 d.arc((840,-290,1510,380),int(t*6),int(t*6)+100,fill='#3C4D25',width=2)
 text(d,(48,28),'FIELD NOTES  /  2026.11.18',18,GREY,True)
 text(d,(1232,28),'ASTRA 6.2',18,LIME,True,'ra')
 text(d,(64,94-int((1-p)*20)),s['title'],40,FG,True)
 text(d,(66,157),s['sub'],21,GREY)
 if kind=='hook':
  for x,label,col in [(360,'Astra 6.2',LIME),(920,'Claude',FG)]:
   r=105+math.sin(t*1.1)*4;d.ellipse((x-r,360-r,x+r,360+r),outline=col,width=3)
   text(d,(x,345),label,32,col,True,'mm');text(d,(x,390),'成本' if x==360 else '成品',20,GREY,anchor='mm')
  line(d,[(485,360),(795,360)],DIM,3);x=485+(t*85)%310;d.ellipse((x-6,354,x+6,366),fill=LIME)
  text(d,(640,455),'≠',65,LIME,True,'mm')
  for k in range(5):
   xx=230+(t*70+k*95)%820; yy=520+math.sin(xx/90+t)*10
   roundrect(d,(xx,yy,xx+18,yy+10),LIME if xx<640 else GREY,r=4)
 elif kind in ['tasks','verdict']:
  for j,(label,x) in enumerate([('灯具发布页',270),('三维机械表',640),('开放世界游戏',1010)]):
   y=320+int((1-ease((u-j*.12)/.7))*45)
   if j==0:browser(d,x-130,y-65,260,165,t)
   elif j==1:watch(d,x,y+15,t,.6)
   else:
    roundrect(d,(x-130,y-65,x+130,y+100),'#252C25',r=22);car(d,x+math.sin(t)*45,y+10)
   text(d,(x,470),label,26,FG,True,'mm')
   if kind=='verdict':text(d,(x,523),'Claude 胜' if j!=1 else '平手',30,LIME,True,'mm')
 elif kind in ['money','time','ratio']:
  vals=[14.9,100.45] if kind!='time' else [71,214];maxval=max(vals)
  for j,(name,value,col) in enumerate(zip(['Astra 6.2','Claude Fable 5.2'],vals,[LIME,FG])):
   y=270+j*150;text(d,(95,y),name,27,col,True)
   frac=ease(u/1.4);ww=730*value/maxval*frac
   roundrect(d,(95,y+55,95+max(8,ww),y+95),col,r=9)
   label=(f'${value:.2f}' if kind!='time' else f'{int(value)} 分钟')
   text(d,(1000,y+55),label,36,col,True)
   # shimmer on a continuous cost ribbon, without altering its value
   if ww>10:line(d,[(95,y+51),(95+ww,y+51)],'#65722F',1)
  if kind=='ratio':pill(d,470,560,'Astra / Claude ≈ 15% 估算费用')
 elif kind.startswith('limits'):
  # Separate toolchains: moving tokens have different paths, not a false ranking.
  for j,(name,col) in enumerate([('Astra / Codex',LIME),('Claude / Claude Code',FG)]):
   y=305+j*155
   text(d,(90,y-42),name,27,col,True)
   pts=[(90,y+18),(420,y+18),(465,y-15 if j==0 else y+48),(890,y-15 if j==0 else y+48),(1110,y+18)]
   line(d,pts,DIM,4)
   for k in range(4):
    q=(t*.16+k/4)%1; xx=90+q*1020
    yy=y+18 if xx<420 else (y-15 if j==0 else y+48)
    d.ellipse((xx-6,yy-6,xx+6,yy+6),fill=col)
   for k,lab in enumerate((['同名档位','不同框架','结果'] if j==0 else ['允许自修','游戏沿用旧产物','结果'])):
    x=460+k*230;roundrect(d,(x-55,y-37,x+145,y+5),BG,col,r=10);text(d,(x+45,y-17),lab,21,col,anchor='mm')
  text(d,(640,560),'条件不齐，不能直接封冠军',26,GREY,anchor='mm')
 elif kind in ['game','collision']:road(d,u,kind=='collision')
 elif kind=='choice':
  road(d,t)
  pill(d,500,260,'作者判给 Claude')
  text(d,(640,540),'视觉设计    ≠    游戏体验',36,FG,True,'mm')
 elif kind in ['fork','budget','check']:
  left='风格提案' if kind!='check' else '表面呈现';right='可交付产品' if kind!='check' else '真实验收'
  for j,(x,lab) in enumerate([(330,left),(940,right)]):
   roundrect(d,(x-210,255,x+210,510),'#20251E',LIME if (kind=='budget' and j==0) or (kind=='check' and j==1) else DIM,r=26)
   text(d,(x,295),lab,34,FG,True,'mm')
   if j==0:
    for k in range(3):
     xx=x-110+k*70;yy=360+math.sin(t+k)*10;roundrect(d,(xx,yy,xx+50,yy+65),[LIME,GREY,BLUE][k],r=10)
   else:
    for k,lab2 in enumerate(['能交互','动作对','验收过']):
     xx=x-140+k*96;d.ellipse((xx,360,xx+38,398),outline=LIME,width=2)
     line(d,[(xx+10,379),(xx+17,386),(xx+29,369)],LIME,3);text(d,(xx+19,425),lab2,20,GREY,anchor='mm')
  line(d,[(565,380),(715,380)],LIME,2);px=565+(t*60)%150;d.ellipse((px-5,375,px+5,385),fill=LIME)
 elif kind in ['watch','balance']:
  watch(d,640,368,t,1.1)
  pill(d,210,330,'Astra 6.2');pill(d,900,330,'Claude Fable 5.2',FG)
  text(d,(640,550),'作者评价：平手',29,FG,True,'mm')
 elif kind=='cost':
  items=[('生成费用','01'),('等待时间','02'),('人工返修','03')]
  for j,(lab,num) in enumerate(items):
   x=100+j*400;yy=290+math.sin(t+j*.6)*5
   roundrect(d,(x,yy,x+280,yy+200),'#242B21',DIM,r=28)
   text(d,(x+28,yy+22),num,23,LIME,True);text(d,(x+140,yy+108),lab,34,FG,True,'mm')
   if j<2:text(d,(x+340,yy+100),'+',38,LIME,True,'mm')
 elif kind=='city':city(d,t)
 elif kind=='transform':
  # Actual semantic transformation: city blocks become head/body/limbs in three steps.
  q=ease(u/2.3)
  targets=[(-30,-112,60,45),(-60,-55,120,100),(-110,-40,34,100),(76,-40,34,100),(-55,55,38,115),(17,55,38,115)]
  for j,(tx,ty,tw,th) in enumerate(targets):
   sx=170+j*160;sy=450-(j%3)*35;sw=65;sh=90+(j%3)*20
   x=sx*(1-q)+(640+tx)*q; y=sy*(1-q)+(350+ty)*q
   ww=sw*(1-q)+tw*q;hh=sh*(1-q)+th*q
   if q>.98 and j>=4:x+=math.sin((u-2.3)*3+j)*10
   roundrect(d,(x,y-hh*(1-q),x+ww,y+hh*q),'#32412A',LIME,r=8)
   for k in range(2):line(d,[(x+8,y+10+k*15),(x+ww-8,y+10+k*15)],GREY,2)
  for j,lab in enumerate(['聚合','重组','迈步']):
   x=310+j*300;col=LIME if (j==0 and u<1) or (j==1 and 1<=u<2.3) or (j==2 and u>=2.3) else GREY
   text(d,(x,550),lab,25,col,True,'mm')
 elif kind=='verdict2':
  robot(d,340,350,t)
  text(d,(660,305),'变形效果',42,FG,True);text(d,(660,375),'未达到此前样例水平',32,LIME,True)
  text(d,(660,440),'Simon Willison 的个人评价',23,GREY)
 elif kind=='tool':
  for j in range(5):
   a=t*.3+j*math.tau/5;x=640+220*math.cos(a);y=365+130*math.sin(a);gear(d,x,y,35,t,LIME if j==0 else GREY)
  text(d,(640,360),'选工具',42,FG,True,'mm')
 elif kind=='end':
  for j,(x,name) in enumerate([(350,'Astra 6.2'),(930,'Claude Fable 5.2')]):
   d.arc((x-158,212,x+158,528),int(t*20)+j*180,int(t*20)+240+j*180,fill=LIME if j==0 else FG,width=4)
   text(d,(x,365),name,30,FG,True,'mm')
  text(d,(640,540),'以你的交付标准作答',32,LIME,True,'mm')
 # Source attribution is explicit and avoids representing original diagrams as output.
 source='来源：WeAreNoCode · 原作者记录 / 画面为原创图解'
 if s['para']==5:source='来源：Simon Willison · 2026-11-17 / 原创图解'
 if s['para']>=6:source='依据：WeAreNoCode + Simon Willison · 本片为社区结果解读'
 text(d,(64,595),source,21,GREY)
 sub=next((s for s in subs if s['start']<=t<s['end']),None)
 if sub:
  tx=sub['text'];fw=font(30).getlength(tx)
  roundrect(d,((W-fw)/2-22,631,(W+fw)/2+22,686),'#090B09',r=12)
  text(d,(640,655),tx,30,FG,anchor='mm')
 # Thin persistent editorial playhead, not fake performance telemetry.
 d.rectangle((0,716,int(W*t/TOTAL),719),fill=LIME)
 return im
if __name__ == '__main__':
 if '--stills' in sys.argv:
  for i,s in enumerate(scenes):frame(min(s['start']+1.6,(s['start']+s['end'])/2)).save(P/f'shot-{i:02}.png')
 else:
  cmd=['ffmpeg','-y','-f','rawvideo','-vcodec','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-','-i',str(ROOT/'Astra省下的成本值不值_社区测评解读.mp3'),'-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-t',str(TOTAL),'-movflags','+faststart',str(P/'Astra社区测评_动态解读审核版.mp4')]
  with open(P/'render.log','w') as log:
   proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=log)
   for n in range(math.ceil(TOTAL*FPS)):
    proc.stdin.write(frame(n/FPS).tobytes())
    if n%900==0:print(f'{n/FPS:.0f}/{TOTAL:.1f}',flush=True)
   proc.stdin.close();rc=proc.wait()
   if rc:raise RuntimeError(rc)
 