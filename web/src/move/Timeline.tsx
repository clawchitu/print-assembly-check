// 时间条：颜色只表示查的结果，播放头走过去不变色。绿实线是证明过不碰，灰虚线是没查。
import { type KeyboardEvent, type PointerEvent, useRef } from 'react';
import { StatusMark } from '../ui/StatusMark';
import type { Leg } from './motion';
import { type Told, sec } from './result';

export function Timeline({ legs, names, told, t, onSeek }: { legs: Leg[]; names: string[]; told: Pick<Told, 'segs' | 'spot' | 'word'>; t: number; onSeek: (t: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const total = legs.at(-1)?.t2 ?? 0;
  const at = (x: number) => `${total ? (x / total) * 100 : 0}%`;
  const seek = (e: PointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    onSeek(Math.max(0, Math.min(total, ((e.clientX - r.left) / r.width) * total)));
  };
  const key = (e: KeyboardEvent) => {
    const by = { ArrowLeft: -0.1, ArrowRight: 0.1, Home: -total, End: total }[e.key];
    if (by === undefined) return;
    e.preventDefault();
    onSeek(Math.max(0, Math.min(total, t + by)));
  };
  const { segs, spot } = told;
  return (
    <div className="mv-time">
      <div
        className="line" ref={box} role="slider" tabIndex={0} aria-label="第几秒" aria-valuemin={0} aria-valuemax={total} aria-valuenow={t} aria-valuetext={`第 ${sec(t)} 秒，${told.word}`}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); seek(e); }} onPointerMove={(e) => e.currentTarget.hasPointerCapture(e.pointerId) && seek(e)} onKeyDown={key}
      >
        {segs.map((s) => <i key={s.from} className={s.kind} style={{ left: at(s.from), width: at(s.to - s.from) }} />)}
        {legs.map((l, i) => <span key={i} className={i === legs.length - 1 ? 'tick last' : 'tick'} style={{ left: at(l.t2) }}><b />{names[i]}</span>)}
      </div>
      {spot && (
        <button className={`spot ${spot.mark}${spot.t > total * 0.92 ? ' end' : ''}`} style={{ left: at(spot.t) }} aria-label={`${told.word}，第 ${sec(spot.t, true)} 秒，跳过去`} onClick={() => onSeek(spot.t)}>
          <span><StatusMark mark={spot.mark} size={16} />{sec(spot.t, true)} 秒</span>
        </button>
      )}
      <em style={{ left: at(t) }} />
    </div>
  );
}
