import {NewsMotionStyle} from './NewsMotionStyle';
import React from 'react';
import {StepFlow, flowExample, validateFlow} from './StepFlow';
import {EzIntroOverlay, EzIntroPreview, ezIntroDefaults, ezIntroMetadata} from './EzIntro';
import {AbsoluteFill, Composition, Easing, Interactive, interpolate, registerRoot, useCurrentFrame, useVideoConfig} from 'remotion';

type Props = {title: string; kicker: string; number: number; brand: string; frames: number};

// Frame-driven animation, no CSS clocks, random values, remote fonts or media.
const ChapterTitle: React.FC<Props> = ({title, kicker, number, brand}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  return <AbsoluteFill style={{backgroundColor: '#0a100d', color: '#f4f5ef', fontFamily: 'Microsoft YaHei, sans-serif', overflow: 'hidden'}}>
    <div style={{position: 'absolute', inset: 0, backgroundImage: 'linear-gradient(110deg, rgba(209,254,23,.055), transparent 60%)'}} />
    <Interactive.Div name="Chapter number" style={{position: 'absolute', right: 86, top: 24, fontFamily: 'Arial, sans-serif', fontSize: 600, fontWeight: 900, lineHeight: 1, color: 'rgba(209,254,23,.07)', translate: interpolate(frame, [0, 25], ['140px 0px', '0px 0px'], {extrapolateLeft:'clamp', extrapolateRight:'clamp', easing:Easing.bezier(.16,1,.3,1)})}}>{String(number).padStart(2, '0')}</Interactive.Div>
    <div style={{position:'absolute', left:100, top:76, fontSize:25, letterSpacing:3, color:'#b6bdb4'}}>{brand}</div>
    <Interactive.Div name="Chapter index" style={{position:'absolute', left:100, top:294, fontSize:32, fontWeight:700, letterSpacing:7, color:'#d1fe17', opacity:interpolate(frame,[0,8],[0,1],{extrapolateRight:'clamp'}), translate:interpolate(frame,[0,16],['-65px 0px','0px 0px'],{extrapolateRight:'clamp',easing:Easing.bezier(.16,1,.3,1)})}}>第 {String(number).padStart(2, '0')} 部分</Interactive.Div>
    <div style={{position:'absolute', left:94, right:90, top:368, height:280, overflow:'hidden'}}>
      <Interactive.Div name="Main title" style={{fontSize:112, fontWeight:900, lineHeight:1.23, letterSpacing:1, maxWidth:1660, wordBreak:'keep-all', overflowWrap:'anywhere', translate:interpolate(frame,[5,24,durationInFrames-10,durationInFrames-1],['0px 260px','0px 0px','0px 0px','0px -260px'],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.bezier(.16,1,.3,1)})}}>{title}</Interactive.Div>
    </div>
    <Interactive.Div name="Accent rule" style={{position:'absolute', left:100, top:694, width:720, height:7, backgroundColor:'#d1fe17', transformOrigin:'left center', scale:interpolate(frame,[12,29],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.bezier(.16,1,.3,1)})}} />
    <Interactive.Div name="Chapter question" style={{position:'absolute', left:100, top:747, right:100, fontSize:36, lineHeight:1.4, color:'#b6bdb4', opacity:interpolate(frame,[17,30,durationInFrames-10,durationInFrames-1],[0,1,1,0],{extrapolateLeft:'clamp',extrapolateRight:'clamp'}), translate:interpolate(frame,[17,30],['0px 18px','0px 0px'],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.bezier(.16,1,.3,1)})}}>{kicker}</Interactive.Div>
    <Interactive.Div name="Exit wipe" style={{position:'absolute', inset:0, backgroundColor:'#d1fe17', translate:interpolate(frame,[durationInFrames-8,durationInFrames-1],['-1920px 0px','0px 0px'],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.bezier(.7,0,.3,1)})}} />
  </AbsoluteFill>;
};

const Root = () => <><Composition id="ChapterTitle" component={ChapterTitle} width={1920} height={1080} fps={30} durationInFrames={84}
  defaultProps={{title:'让画面自己说话', kicker:'这一段，为什么值得停下来？', number:2, brand:'刘榕易 · AI与剪辑', frames:84}}
  calculateMetadata={({props})=>({durationInFrames:props.frames})} />
  <Composition id="StepFlow" component={StepFlow} width={1920} height={1080} fps={30} durationInFrames={648}
    defaultProps={flowExample} calculateMetadata={({props})=>{validateFlow(props);return {durationInFrames:Math.round(props.durationSeconds*30)};}} />
  <Composition id="EzIntroPreview" component={EzIntroPreview} width={1920} height={1080} fps={30} durationInFrames={102}
    defaultProps={ezIntroDefaults} calculateMetadata={({props})=>ezIntroMetadata(props)} />
  <Composition id="EzIntroOverlay" component={EzIntroOverlay} width={1920} height={1080} fps={30} durationInFrames={102}
    defaultProps={ezIntroDefaults} calculateMetadata={({props})=>ezIntroMetadata(props)} />
  <Composition id="NewsMotionStylePreview" component={NewsMotionStyle} width={1280} height={720} fps={30} durationInFrames={390} defaultProps={{sourceFile:"source.mp4",sourceStart:30}} />
  </>;
registerRoot(Root);
