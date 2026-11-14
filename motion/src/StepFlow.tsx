import React from 'react';
import {AbsoluteFill, Easing, Interactive, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

type Step = {label: string; headline: string; detail: string; narration: string; at: number};
type FlowProps = {title: string; subtitle: string; brand: string; steps: Step[]; finishAt: number; durationSeconds: number; minimal?: boolean};
const lime = '#d1fe17';
const ease = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const, easing: Easing.bezier(.16,1,.3,1)};

// Timing is data: replace `at` with aligned narration sentence timestamps.
// Repeated nodes intentionally belong to one data-driven template.
export const flowExample: FlowProps = {
  title:'从一个想法，到一条成片', subtitle:'实拍讲述的 5 个步骤', brand:'刘榕易 · AI与剪辑',
  steps:[
    {label:'明确问题',headline:'先让观众知道，为什么要看',detail:'用一个具体问题，约定这条视频的观看收益。',narration:'第一步，先想清楚：这条视频替观众解决什么问题？',at:1.2},
    {label:'拆解步骤',headline:'把复杂的事，拆成看得懂的动作',detail:'每一步只完成一件事，前后有明确的因果。',narration:'第二步，把过程拆开，一步只讲一个动作。',at:4.8},
    {label:'实拍演示',headline:'关键动作，要真的拍给观众看',detail:'全景交代关系，近景看清操作，关键处留原声。',narration:'第三步，拍清楚关键动作，重要片段留一点原声。',at:8.4},
    {label:'剪辑讲述',headline:'讲到哪里，画面就跟到哪里',detail:'让旁白、实拍画面和流程高亮落在同一个时间点。',narration:'第四步，旁白讲到哪一步，流程图就高亮哪一步。',at:12},
    {label:'检查交付',headline:'最后检查：观众能不能跟着做',detail:'确认步骤没跳过、动作看得清，删掉重复解释。',narration:'第五步，检查有没有漏步骤，再删掉多余的话。',at:15.6},
  ],finishAt:19.2,durationSeconds:21.6,
};

export function validateFlow(p: FlowProps) {
  if(!Array.isArray(p.steps)||p.steps.length<3||p.steps.length>6) throw new Error('StepFlow requires 3–6 steps');
  if(!Number.isFinite(p.durationSeconds)||!Number.isFinite(p.finishAt)||p.finishAt>=p.durationSeconds) throw new Error('Invalid flow end times');
  p.steps.forEach((s,i)=>{
    if(!Number.isFinite(s.at)||s.at<0||s.at>=p.finishAt||(i>0&&s.at<=p.steps[i-1].at)) throw new Error('Step cues must increase before finishAt');
    if(!s.label||s.label.length>(p.minimal?4:8)||(!p.minimal&&!s.headline)||s.headline.length>24||s.detail.length>44||s.narration.length>45) throw new Error('Flow text exceeds layout limits');
  });
}

const FlowDiagram: React.FC<FlowProps> = ({steps,finishAt,minimal}) => {
  const frame=useCurrentFrame();const {fps}=useVideoConfig(); const t=frame/fps;
  const current=steps.reduce((last,s,i)=>t>=s.at?i:last,-1); const finished=t>=finishAt;
  const width=(1720-(steps.length-1)*62)/steps.length;
  return <>
    <svg width="1920" height="1080" style={{position:'absolute',inset:0}}>
      {steps.slice(1).map((s,i)=>{
        const x=100+(i+1)*(width+62)-62;const amount=interpolate(t,[s.at-.35,s.at],[0,1],ease);
        return <g key={i}><path d={`M ${x+8} 470 L ${x+54} 470`} stroke="#324039" strokeWidth="3"/>
          <path d={`M ${x+8} 470 L ${x+54} 470`} stroke={lime} strokeWidth="3" strokeDasharray="46" strokeDashoffset={46*(1-amount)}/>
          <path d={`M ${x+46} 464 L ${x+54} 470 L ${x+46} 476`} fill="none" stroke={t>=s.at?lime:'#506055'} strokeWidth="3"/>
        </g>;
      })}
    </svg>
    {steps.map((s,i)=>{
      const active=i===current&&!finished;const done=i<current||finished;
      const next=steps[i+1]?.at??finishAt;
      const focus=interpolate(t,[s.at,s.at+Math.min(.3,(next-s.at)/2),next],[0,1,1],ease);
      return <Interactive.Div key={i} name={`Step ${i+1}`} style={{position:'absolute',left:100+i*(width+62),top:376,width,height:188,
        borderRadius:22,background:active?lime:'#111c17',border:`2px solid ${active?lime:done?'#708b35':'#2c3a32'}`,
        color:active?'#101807':done?'#e2eccc':'#829087',boxShadow:active?'0 16px 64px #caff1820':'none',
        scale:1+focus*.025,translate:`0px ${focus*-8}px`,
        opacity:interpolate(frame,[i*3,i*3+18],[0,1],ease)}}>
        <div style={{position:'absolute',left:26,top:23,fontFamily:'Arial',fontSize:27,fontWeight:700,letterSpacing:2}}>{String(i+1).padStart(2,'0')}</div>
        <div style={{position:'absolute',right:24,top:23,fontSize:23}}>{done?'✓':active&&!minimal?'正在讲述':'·'}</div>
        <div style={{position:'absolute',left:26,bottom:35,fontSize:steps.length>5?35:42,fontWeight:800,letterSpacing:1}}>{s.label}</div>
        {active&&<div style={{position:'absolute',left:26,right:26,bottom:18,height:3,background:'#15301424'}}><div style={{height:3,background:'#16210c',width:`${interpolate(t,[s.at,next],[0,100],ease)}%`}}/></div>}
      </Interactive.Div>;
    })}
  </>;
};

const ActiveExplanation: React.FC<FlowProps> = ({steps,finishAt}) => {
  const frame=useCurrentFrame(); const {fps}=useVideoConfig();const t=frame/fps;
  const index=steps.reduce((last,s,i)=>t>=s.at?i:last,-1);const done=t>=finishAt;
  const s=steps[Math.max(0,index)];const start=done?finishAt:index<0?0:s.at;
  return <>
    <Interactive.Div name="Active explanation" style={{position:'absolute',left:100,top:650,right:100,
      opacity:interpolate(t,[start,start+.28],[0,1],ease),translate:interpolate(t,[start,start+.35],['0px 22px','0px 0px'],ease)}}>
      <div style={{fontSize:24,color:lime,letterSpacing:4,marginBottom:18}}>{done?'流程完成':index<0?'先看全貌':`现在看第 ${String(index+1).padStart(2,'0')} 步`}</div>
      <div style={{fontSize:68,lineHeight:1.3,fontWeight:800,letterSpacing:-1}}>{done?'把步骤讲清楚，让观众跟得上。':index<0?'先给全貌，再逐步展开。':s.headline}</div>
      <div style={{fontSize:31,color:'#a8b8ad',marginTop:20}}>{done?'明确问题  →  拆解步骤  →  实拍演示  →  剪辑讲述  →  检查交付':index<0?'整条路径始终可见，重点跟着讲述移动。':s.detail}</div>
    </Interactive.Div>
    <div style={{position:'absolute',left:100,right:100,bottom:85,borderTop:'1px solid #2d3b32',paddingTop:25,display:'flex',alignItems:'center',gap:30}}>
      <span style={{fontSize:22,color:'#7e9184',flexShrink:0}}>示例讲解</span>
      <span style={{fontSize:32,color:'#e5ebdf'}}>{done?'每个步骤都讲到，每个重点都看得见。':index<0?'做一条实拍讲述视频，可以分成这五步。':s.narration}</span>
    </div>
  </>;
};

export const StepFlow: React.FC<FlowProps> = (props) => <AbsoluteFill style={{background:'#08110d',color:'#f0f4ea',fontFamily:'Microsoft YaHei, sans-serif',overflow:'hidden'}}>
  <div style={{position:'absolute',inset:0,backgroundImage:'radial-gradient(ellipse at 80% 0%, #d1fe170c, transparent 65%)'}}/>
  <div style={{position:'absolute',left:100,top:57,color:'#adbdaf',fontSize:24,letterSpacing:2}}>{props.brand}</div>
  {!props.minimal&&<>
    <div style={{position:'absolute',right:100,top:60,color:lime,fontSize:23,letterSpacing:4}}>一步一步，讲清楚</div>
    <Interactive.Div name="Flow headline" style={{position:'absolute',left:96,top:137,fontSize:88,fontWeight:900,letterSpacing:-2}}>{props.title}</Interactive.Div>
    <div style={{position:'absolute',left:100,top:263,fontSize:30,color:'#93a697'}}>{props.subtitle}</div>
  </>}
  <FlowDiagram {...props}/>{!props.minimal&&<ActiveExplanation {...props}/>}
</AbsoluteFill>;
