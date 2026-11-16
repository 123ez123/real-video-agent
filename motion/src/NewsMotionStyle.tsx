import React from 'react';
import {AbsoluteFill, OffthreadVideo, Sequence, staticFile, useCurrentFrame, useVideoConfig, interpolate, Easing} from 'remotion';
export type NewsStyleProps={sourceFile:string;sourceStart:number};
const clamp={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
const smooth={...clamp,easing:Easing.bezier(.16,1,.3,1)};
const seed=(n:number)=>{const x=Math.sin(n*127.1+41.7)*43758.5453;return x-Math.floor(x);};
export const NewsMotionStyle:React.FC<NewsStyleProps>=({sourceFile,sourceStart})=>{
 const frame=useCurrentFrame();const {fps}=useVideoConfig();const t=frame/fps;
 const enter=interpolate(t,[0,1.1],[0,1],smooth);const exit=interpolate(t,[3.3,4.35],[0,1],smooth);
 const panel=interpolate(t,[4,5],[0,1],smooth);
 return <AbsoluteFill style={{background:'#07121d',overflow:'hidden',fontFamily:'Noto Sans CJK SC, sans-serif',color:'#edf5ef'}}>
  <div style={{position:'absolute',width:1050,height:1050,left:-390+t*32,top:-620+t*13,borderRadius:'50%',background:'radial-gradient(circle, #25657580, #0c283e22 48%,transparent 67%)'}}/>
  <div style={{position:'absolute',width:850,height:850,right:-400+t*14,top:210-t*9,borderRadius:'50%',background:'radial-gradient(circle,#628c343d,transparent 64%)'}}/>
  <div style={{position:'absolute',left:640,top:80,width:720,height:580,perspective:950,opacity:.65,transform:`translate3d(${Math.sin(t/9)*18}px,${Math.cos(t/11)*12}px,0)`}}>
   <div style={{position:'absolute',left:200,top:150,width:260,height:260,borderRadius:'50%',background:'radial-gradient(circle,#72b4b74a,#153f4e19 50%,transparent 70%)',filter:'blur(14px)'}}/>
   {[0,1,2].map((i)=><div key={'orbit'+i} style={{position:'absolute',left:50+i*36,top:20+i*28,width:580-i*65,height:580-i*65,borderRadius:'50%',border:`${2+i}px solid ${i===1?'#9cc76266':'#7fc1d77a'}`,boxShadow:`0 0 ${15+i*9}px #64b9cd38, inset 0 0 ${9+i*5}px #78c4d522`,transform:`rotateX(${58+i*13}deg) rotateY(${i*17-20}deg) rotateZ(${t*(7+i*3)+i*55}deg)`}}><div style={{position:'absolute',left:'49%',top:-5,width:10,height:10,borderRadius:'50%',background:'#d1f5a7',boxShadow:'0 0 14px 6px #a9e8c966'}}/></div>)}
  </div>
  <div style={{position:'absolute',left:-450+t*43,top:430-t*8,width:920,height:80,background:'linear-gradient(90deg,transparent,#5ba5bb19,#98d6d345,transparent)',filter:'blur(15px)',transform:'rotate(-24deg)',opacity:.6}}/>
  <svg width={1280} height={720} style={{position:'absolute',inset:0}}>
   {Array.from({length:20},(_,i)=><line key={'v'+i} x1={600+(i-10)*32+t*2} y1={180} x2={(i-5)*180+t*15} y2={800} stroke="#51748b" strokeOpacity={.16} strokeWidth={1}/>)}
   {Array.from({length:12},(_,i)=><line key={'h'+i} x1={0} x2={1280} y1={240+i*i*4+t*2.3} y2={240+i*i*4+t*2.3} stroke="#51748b" strokeOpacity={.16}/>)}
   {Array.from({length:65},(_,i)=>{const depth=.3+seed(i+3)*.7;return <circle key={'p'+i} cx={seed(i)*1600-160+t*(6+depth*18)} cy={seed(i+500)*720-t*depth*3} r={1+depth*1.6} fill={i%3===0?'#d2fa80':'#6bbacb'} opacity={.2+depth*.45}/>;})}
   {Array.from({length:5},(_,i)=>{const x=-250+i*300+t*(32+i*4);return <g key={'ray'+i}><line x1={x-260} y1={180+i*95} x2={x} y2={80+i*95} stroke={i%2?'#90bb54':'#3f9fae'} strokeWidth={2} opacity={.42}/><circle cx={x} cy={80+i*95} r={3} fill="#cffb8a" opacity={.65}/></g>;})}
  </svg>
  <div style={{position:'absolute',left:48,top:24,color:'#d1fe57',fontSize:24,fontWeight:700}}>EZ / 科技新闻</div>
  <div style={{position:'absolute',right:48,top:28,fontSize:17,color:'#abc0c6'}}>动效样式预览 · 待确认</div>
  <div style={{position:'absolute',left:96,top:193,opacity:enter*(1-exit),transform:`translate3d(${exit*-90}px,${(1-enter)*55}px,0)`}}>
   <div style={{fontSize:19,letterSpacing:7,color:'#a2ced1',marginBottom:26}}>TECH / AI / WHAT CHANGES</div>
   <div style={{fontSize:68,fontWeight:800,letterSpacing:1}}>把变化，看清楚</div>
   <div style={{fontSize:28,color:'#b0c4c8',marginTop:26}}>真实资料，让下一步更清楚。</div>
   <div style={{marginTop:42,width:720,height:3,background:'#28404c'}}><div style={{height:3,width:120+frame*3.8,background:'linear-gradient(90deg,#d1fe57,#71c8c7)',maxWidth:720}}/></div>
  </div>
  <Sequence from={120} durationInFrames={270}>
   <div style={{position:'absolute',left:120+(1-panel)*105,top:87+(1-panel)*38,width:1040,height:585,opacity:panel,transform:`scale(${.88+.12*panel})`,transformOrigin:'center',boxShadow:'0 24px 65px #0008',border:'1px solid #749ea8',borderRadius:8,overflow:'hidden'}}>
    <OffthreadVideo src={staticFile(sourceFile)} startFrom={Math.round(sourceStart*fps)} muted style={{width:'100%',height:'100%',objectFit:'contain',background:'#fff'}}/>
   </div>
   <div style={{position:'absolute',left:350,top:28,opacity:panel,fontSize:21,color:'#edf5ef'}}>ChatGPT Wallet · OpenAI 官方演示</div>
   <div style={{position:'absolute',left:120,top:79,width:1040,height:3,opacity:panel,background:'#28404c'}}><div style={{height:3,width:Math.min(1040,Math.max(0,(t-4)/9*1040)),background:'linear-gradient(90deg,#d1fe57,#64c1ce)'}}/></div>
  </Sequence>
  <div style={{position:'absolute',left:48,bottom:15,fontSize:16,color:'#a7bbc2'}}>原创动效包装 → 官方资料片段；静音样式预览，不是独立产品实测</div>
 </AbsoluteFill>;
};
