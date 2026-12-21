import { type PointerEvent, type ReactNode, useEffect, useRef, useState } from 'react';
import './sheet.css';

export type Stop = 'low' | 'half' | 'full';
const ORDER: Stop[] = ['low', 'half', 'full'];

/** 松手落到哪一档：先看甩的速度，再看离哪档最近 */
export function settle(height: number, velocity: number, stops: Record<Stop, number>): Stop {
  const aim = height + velocity * 160;
  return ORDER.reduce((a, b) => (Math.abs(stops[b] - aim) < Math.abs(stops[a] - aim) ? b : a));
}

/** 手机的底部抽屉，三档。抓住把手那一条拖；全开时内容滚到顶再往下拉，也是收抽屉。 */
export function Sheet({ stop, onStop, stops, head, children, label }: {
  stop: Stop;
  onStop: (s: Stop) => void;
  stops: Record<Stop, number>;
  head: ReactNode;
  children: ReactNode;
  label: string;
}) {
  const body = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const g = useRef<{ y: number; h: number; t: number; v: number; live: boolean } | null>(null);
  const now = useRef({ stop, stops, onStop });
  now.current = { stop, stops, onStop };

  const start = (y: number, live: boolean) => {
    g.current = { y, h: now.current.stops[now.current.stop], t: performance.now(), v: 0, live };
  };
  const move = (y: number) => {
    const s = g.current;
    if (!s) return;
    const { stops } = now.current;
    const t = performance.now();
    s.v = (s.y - y) / Math.max(1, t - s.t);
    s.h = Math.max(stops.low, Math.min(stops.full, s.h + s.y - y));
    s.y = y;
    s.t = t;
    setDrag(s.h);
  };
  const end = () => {
    const s = g.current;
    g.current = null;
    setDrag(null);
    if (s?.live) {
      const idle = performance.now() - s.t > 80;
      now.current.onStop(settle(s.h, idle ? 0 : s.v, now.current.stops));
    }
  };

  const down = (e: PointerEvent) => {
    if (e.button) return;
    start(e.clientY, false);
  };
  const headMove = (e: PointerEvent) => {
    const s = g.current;
    if (!s) return;
    if (!s.live) {
      // 长按格子看名字的时候，手指上下晃不算拖抽屉
      if ((e.target as Element).closest?.('.holding')) return;
      if (Math.abs(e.clientY - s.y) < 6) return;
      s.live = true;
      s.y = e.clientY;
      e.currentTarget.setPointerCapture(e.pointerId);
    }
    move(e.clientY);
  };

  useEffect(() => {
    const el = body.current!;
    let y0 = 0;
    let x0 = 0;
    let mode: 'none' | 'scroll' | 'drag' = 'none';
    const ts = (e: TouchEvent) => {
      y0 = e.touches[0].clientY;
      x0 = e.touches[0].clientX;
      mode = 'none';
    };
    const tm = (e: TouchEvent) => {
      const y = e.touches[0].clientY;
      if (mode === 'none') {
        const dy = y - y0;
        if (Math.hypot(dy, e.touches[0].clientX - x0) < 6) return;
        const across = Math.abs(e.touches[0].clientX - x0) > Math.abs(dy);
        // 没全开时，内容上滑就是把抽屉拉高；全开时，顶在最上面再往下拉才是收
        const pull = now.current.stop !== 'full' || (dy > 0 && el.scrollTop <= 0);
        mode = !across && pull ? 'drag' : 'scroll';
        if (mode === 'drag') start(y, true);
      }
      if (mode === 'drag') {
        e.preventDefault();
        move(y);
      }
    };
    const te = () => {
      if (mode === 'drag') end();
      mode = 'none';
    };
    el.addEventListener('touchstart', ts, { passive: true });
    el.addEventListener('touchmove', tm, { passive: false });
    el.addEventListener('touchend', te);
    el.addEventListener('touchcancel', te);
    return () => {
      el.removeEventListener('touchstart', ts);
      el.removeEventListener('touchmove', tm);
      el.removeEventListener('touchend', te);
      el.removeEventListener('touchcancel', te);
    };
  }, []);

  const h = drag ?? stops[stop];
  const next: Stop = stop === 'full' ? 'low' : ORDER[ORDER.indexOf(stop) + 1];
  return (
    <section className={drag === null ? 'sheet' : 'sheet dragging'} aria-label={label} style={{ height: stops.full, transform: `translateY(${stops.full - h}px)` }}>
      <div className="sheet-head" onPointerDown={down} onPointerMove={headMove} onPointerUp={end} onPointerCancel={end}>
        <button className="sheet-grip" aria-label={next === 'low' ? '收起抽屉' : '拉高抽屉'} onClick={() => onStop(next)} />
        {head}
      </div>
      <div className="sheet-body" ref={body} style={{ overflowY: stop === 'full' && drag === null ? 'auto' : 'hidden' }}>
        {children}
      </div>
    </section>
  );
}
