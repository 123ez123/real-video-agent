import React from 'react';
import {AbsoluteFill, Easing, Img, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

export type EzIntroProps = {
  avatarSrc?: string;
  durationSeconds: number;
};

export const ezIntroDefaults: EzIntroProps = {durationSeconds: 3.4};

const fontFamily = '-apple-system, BlinkMacSystemFont, Segoe UI, Microsoft YaHei UI, sans-serif';
const accent = '#d1fe17';
const clamp = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const};
const settle = {...clamp, easing: Easing.bezier(0.2, 0.8, 0.2, 1)};

export function ezIntroMetadata(props: EzIntroProps) {
  if (!Number.isFinite(props.durationSeconds) || props.durationSeconds < 1.8 || props.durationSeconds > 8) {
    throw new Error('EZ intro duration must be between 1.8 and 8 seconds');
  }
  return {durationInFrames: Math.round(props.durationSeconds * 30)};
}

function PlaceholderAvatar() {
  return <AbsoluteFill style={{background: `radial-gradient(circle at 32% 21%, #f6ffd4, ${accent} 63%, #9dc30a)`}}>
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
  const wording = interpolate(t, [0.31, 0.68], [0, 1], settle);
  const pop = interpolate(t, [0.02, 0.23, 0.42], [0.58, 1.065, 1], settle);
  const sweep = interpolate(t, [0.57, 1.48], [-0.22, 1.22], clamp);
  const sweepOpacity = interpolate(t, [0.57, 0.79, 1.24, 1.48], [0, 1, 1, 0], clamp);
  const cardOpacity = interpolate(expand, [0, 0.36], [0, 1], clamp);

  return <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', fontFamily}}>
    <div style={{position: 'relative', width: 590, height: 204,
      opacity: appear * (1 - exit), transform: `translateY(${(1 - appear) * 34 + exit * -27}px) scale(${1 - exit * 0.12})`,
      filter: `blur(${exit * 7}px)`}}>
      <div style={{position: 'absolute', inset: `0 ${193 * (1 - expand)}px`, borderRadius: 104,
        opacity: cardOpacity, overflow: 'hidden', border: '1.5px solid #d1fe1774',
        boxShadow: 'inset 0 1px 0 #f7ffe25c, inset 0 -14px 32px #060d0a70, 0 26px 64px #000a, 0 0 28px #d1fe1729',
        background: 'radial-gradient(ellipse at 16% -6%, #5a802c7a, transparent 57%), linear-gradient(155deg, #354336f5, #17211dee 54%, #101612f7)'}}>
        <div style={{position: 'absolute', inset: 0, opacity: sweepOpacity,
          background: `radial-gradient(ellipse 122px 57px at ${sweep * 100}% 0%, #d1fe1752, transparent 94%)`}} />
        <div style={{position: 'absolute', left: `calc(${sweep * 100}% - 75px)`, top: 0, width: 150, height: 2,
          opacity: sweepOpacity, background: 'linear-gradient(90deg, transparent, #f4ffcb, transparent)',
          boxShadow: '0 0 18px #d1fe1790'}} />
      </div>

      <div style={{position: 'absolute', left: 34 + 192 * (1 - expand), top: 33, width: 138, height: 138,
        borderRadius: '50%', overflow: 'hidden', transform: `scale(${pop})`,
        boxShadow: '0 7px 20px #0009, 0 0 0 1px #edffa775, 0 0 24px #d1fe1740', background: accent}}>
        {avatarSrc ? <Img src={avatarSrc} style={{width: '100%', height: '100%', objectFit: 'cover'}} /> : <PlaceholderAvatar />}
        <div style={{position: 'absolute', inset: 0, borderRadius: '50%', boxShadow: 'inset 0 0 0 1px #ffffff66'}} />
      </div>

      <div style={{position: 'absolute', left: 218, right: 54, top: 43, height: 116,
        display: 'flex', alignItems: 'center', justifyContent: 'center', columnGap: 24,
        clipPath: `inset(0 ${(1 - wording) * 36}% 0 0)`, opacity: wording,
        transform: `translateX(${(1 - wording) * -36}px)`, filter: `blur(${(1 - wording) * 9}px)`,
        lineHeight: 1, whiteSpace: 'nowrap'}}>
        <span style={{fontFamily: 'Microsoft YaHei UI, PingFang SC, sans-serif', color: '#f2f5ef', fontSize: 73,
          fontWeight: 400, letterSpacing: 1}}>我是</span>
        <span style={{fontFamily: 'Inter, Segoe UI, sans-serif', color: '#e7ffa3', fontSize: 76,
          fontWeight: 500, letterSpacing: 4, textShadow: '0 0 19px #d1fe172f'}}>EZ</span>
      </div>
    </div>
  </AbsoluteFill>;
};

export const EzIntroPreview: React.FC<EzIntroProps> = (props) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const drift = frame / Math.max(1, durationInFrames - 1);
  return <AbsoluteFill style={{overflow: 'hidden', backgroundColor: '#0b100e'}}>
    <AbsoluteFill style={{background: `radial-gradient(ellipse at ${26 + drift * 10}% 34%, #283b16, transparent 57%),
      radial-gradient(ellipse at 80% ${72 - drift * 9}%, #203126, transparent 57%), #090e0b`}} />
    <EzIntroOverlay {...props} />
  </AbsoluteFill>;
};
