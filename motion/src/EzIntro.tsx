import React from 'react';
import {AbsoluteFill, Easing, Img, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

export type EzIntroProps = {
  avatarSrc?: string;
  durationSeconds: number;
};

export const ezIntroDefaults: EzIntroProps = {durationSeconds: 3.4};

const fontFamily = '-apple-system, BlinkMacSystemFont, Segoe UI, Microsoft YaHei UI, sans-serif';
const clamp = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const};
const settle = {...clamp, easing: Easing.bezier(0.2, 0.8, 0.2, 1)};

export function ezIntroMetadata(props: EzIntroProps) {
  if (!Number.isFinite(props.durationSeconds) || props.durationSeconds < 1.8 || props.durationSeconds > 8) {
    throw new Error('EZ intro duration must be between 1.8 and 8 seconds');
  }
  return {durationInFrames: Math.round(props.durationSeconds * 30)};
}

function PlaceholderAvatar() {
  return <AbsoluteFill style={{background: 'radial-gradient(circle at 32% 21%, #f6ffd4, #d1fe17 63%, #9dc30a)'}}>
    <div style={{position: 'absolute', top: 29, left: 47, width: 44, height: 44, borderRadius: '50%',
      background: 'linear-gradient(150deg, #4d6618, #1a230e)', boxShadow: 'inset 0 1px 1px #efffb64a'}} />
    <div style={{position: 'absolute', top: 78, left: 26, width: 86, height: 51, borderRadius: '48px 48px 29px 29px',
      background: 'linear-gradient(150deg, #506817, #1a230e)', boxShadow: 'inset 0 1px 1px #efffb64a'}} />
  </AbsoluteFill>;
}

export const EzIntroOverlay: React.FC<EzIntroProps> = ({avatarSrc}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();
  const t = frame / fps;
  const exitAt = (durationInFrames - 1) / fps - 0.38;
  const exit = interpolate(t, [exitAt, exitAt + 0.38], [0, 1], settle);
  const appear = interpolate(t, [0.02, 0.18], [0, 1], settle);
  const expand = interpolate(t, [0.14, 0.72], [0, 1], settle);
  const wording = interpolate(t, [0.33, 0.68], [0, 1], settle);
  const pop = interpolate(t, [0.02, 0.23, 0.42], [0.58, 1.065, 1], settle);
  const sweep = interpolate(t, [0.53, 1.23], [-220, 840], clamp);
  const sweepOpacity = interpolate(t, [0.53, 0.65, 1.14, 1.23], [0, 0.8, 0.8, 0], clamp);

  return <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', fontFamily}}>
    <div style={{position: 'relative', width: 590, height: 204,
      opacity: appear * (1 - exit), transform: `translateY(${(1 - appear) * 34 + exit * -27}px) scale(${1 - exit * 0.12})`,
      filter: `blur(${exit * 7}px)`}}>
      <div style={{position: 'absolute', inset: `0 ${193 * (1 - expand)}px`, borderRadius: 104,
        opacity: interpolate(expand, [0, 0.36], [0, 1], clamp),
        boxShadow: 'inset 0 1px 0 #ffffffde',
        background: 'linear-gradient(155deg, #fffffff8 0%, #f1f2f0f0 52%, #d8daddf4 100%)',
        border: '1px solid #ffffffbd', overflow: 'hidden'}}>
        <div style={{position: 'absolute', left: sweep, top: -25, width: 140, height: 270,
          opacity: sweepOpacity, transform: 'skewX(-22deg)',
          background: 'linear-gradient(90deg, transparent, #ffffffba, transparent)'}} />
      </div>

      <div style={{position: 'absolute', inset: 0, borderRadius: 104,
        boxShadow: '0 26px 76px #02080560, 0 0 46px #d1fe1721',
        opacity: expand * 0.68}} />

      <div style={{position: 'absolute', left: 34 + 192 * (1 - expand), top: 33, width: 138, height: 138,
        borderRadius: '50%', overflow: 'hidden', transform: `scale(${pop})`,
        boxShadow: '0 6px 19px #293b1c36, 0 0 0 1px #ffffff94', background: '#cee966'}}>
        {avatarSrc ? <Img src={avatarSrc} style={{width: '100%', height: '100%', objectFit: 'cover'}} /> : <PlaceholderAvatar />}
        <div style={{position: 'absolute', inset: 0, borderRadius: '50%', boxShadow: 'inset 0 0 0 1px #ffffff66'}} />
      </div>

      <div style={{position: 'absolute', left: 220, top: 43, width: 330, height: 116,
        clipPath: `inset(0 ${(1 - wording) * 36}% 0 0)`, opacity: wording,
        transform: `translateX(${(1 - wording) * -36}px)`, filter: `blur(${(1 - wording) * 9}px)`,
        color: '#181b18', fontSize: 83, lineHeight: '116px', fontWeight: 650, letterSpacing: '-5px', whiteSpace: 'nowrap'}}>
        我是<span style={{marginLeft: 19, fontWeight: 800, fontSize: 98, letterSpacing: '-6px'}}>EZ</span>
      </div>
    </div>
  </AbsoluteFill>;
};

export const EzIntroPreview: React.FC<EzIntroProps> = (props) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const drift = frame / Math.max(1, durationInFrames - 1);
  return <AbsoluteFill style={{overflow: 'hidden', backgroundColor: '#0b100e'}}>
    <AbsoluteFill style={{background: `radial-gradient(ellipse at ${26 + drift * 10}% 34%, #253715, transparent 57%),
      radial-gradient(ellipse at 80% ${72 - drift * 9}%, #1d2826, transparent 57%), #0b100e`}} />
    <EzIntroOverlay {...props} />
  </AbsoluteFill>;
};
