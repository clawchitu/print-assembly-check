import { type CSSProperties, type PointerEvent, useEffect, useRef } from 'react';
import type { Vec3 } from '../model/types';
import type { Viewer } from '../three/viewer';
import type { StageProps } from './Stage';
import { type Feature, isRound } from './features';
import { type Cam, type Depth, type Near, type Pt, SNAP, pivotOf, second, setDepth, turnBy } from './near';
import { add, cross, dot, flat, placed, scale, unit } from './pose';
import { type Table, isOpen, pieceOf } from './table';
import { STOP, spotShort } from './words';

const MERGE_MM = 0.2;
const MERGE_PX = 16;
const at = (p: Pt): CSSProperties => ({ transform: `translate(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px)` });
const line = (ps: Pt[], close = false) => `M${ps.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join('L')}${close ? 'Z' : ''}`;

/** 圈按孔的朝向压扁；面画成躺在面上的小方块。太小的放大到看得见 */
function shape(f: Feature, c: Vec3, cam: Cam): string {
  const n = unit(isRound(f) ? f.axis.dir : f.normal);
  const mm = Math.hypot(...cam.span(1, 0));
  const r = isRound(f) ? Math.max(f.drawn_diameter / 2 + 2 * mm, 7 * mm) : 7 * mm;
  const a = unit(flat(Math.abs(n[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0], n));
  const b = cross(n, a);
  const steps = isRound(f) ? 32 : 4;
  return line(Array.from({ length: steps }, (_, i) => (i / steps) * 2 * Math.PI).map((t) => cam.project(add(add(c, a, r * Math.cos(t)), b, r * Math.sin(t)))), true);
}

/** 挨得太近的刻度合成一个，字写在一起 */
export function ticksOf(d: Depth, pxPerMm: number) {
  const out: { depth: number; text: string }[] = [];
  for (const s of d.stops) {
    if (s.depth > d.max + 1e-9) continue;
    const last = out.at(-1);
    if (last && (s.depth - last.depth < MERGE_MM || (s.depth - last.depth) * pxPerMm < MERGE_PX)) last.text += `，${STOP[s.kind]}`;
    else out.push({ depth: s.depth, text: STOP[s.kind] });
  }
  return out;
}

const mine = (a: Near, b: Near) => a.target.instance === b.target.instance && a.target.feature.id === b.target.feature.id;

export function Overlay({ table, parts, viewer, cam, near, dragging, deep, hover, hint, section, onLive, onDrop }: StageProps & { viewer: Viewer; cam: Cam; near: Near[]; dragging: boolean; deep: Depth | null; hover: string | null }) {
  const turning = useRef<{ base: Table; from: number; x: number; last: Table } | null>(null);
  const label = (id: string) => parts.find((p) => p.name === id)!.label;
  const middle = (id: string) => {
    const { pose, features: { box } } = pieceOf(table, id);
    return cam.project(placed(pose, scale(add(box.min, box.max), 0.5)));
  };
  // 一个孔两头都能进时只画更像的那一头
  const rings = near.filter((n, i) => near.findIndex((m) => mine(m, n)) === i);
  const first = rings.find((n) => n.sure);
  const doubtful = rings.find((n) => !n.sure && n.d < SNAP);
  const axis = (from: Vec3, out: Vec3, px: number) => {
    const mm = Math.hypot(...cam.span(1, 0));
    return line([cam.project(from), cam.project(add(from, out, px * mm))]);
  };
  const h = table.held;

  // ── 插多深 ──
  const on = deep && ((d: number) => cam.project(add(deep.mouth, deep.inward, d)));
  const [m0, m1] = on ? [on(0), on(10)] : [];
  const perMm = m0 && m1 ? Math.hypot(m1.x - m0.x, m1.y - m0.y) / 10 : 0;
  // 牌子放在轴线旁边，横着的轴放下面
  const side = m0 && m1 && Math.abs(m1.y - m0.y) >= Math.abs(m1.x - m0.x) ? { x: 26, y: 0 } : { x: 0, y: 26 };

  // ── 转多少 ──
  // 转的过程中按按下时的样子算：对上第二处时「转多少」就定了，把手不能跟着没
  const pivot = pivotOf(turning.current?.base ?? table);
  const angle = (e: { clientX: number; clientY: number }) => {
    const r = viewer.canvas.getBoundingClientRect();
    const c = cam.project(pivot!.at);
    return Math.atan2(c.y - (e.clientY - r.top), e.clientX - r.left - c.x);
  };
  const up = pivot ? dot(pivot.dir, cam.toward) : 0;
  const dropped = () => {
    if (!turning.current) return;
    turning.current = null;
    onLive(null);
  };
  // 把手还按着就整个卸掉了（画面丢了）：它自己收不到松手，在这里收
  const leave = useRef(dropped);
  leave.current = dropped;
  useEffect(() => () => leave.current(), []);
  const spin = {
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      if (e.button !== 0) return;
      e.currentTarget.setPointerCapture?.(e.pointerId);
      turning.current = { base: table, from: angle(e), x: e.clientX, last: table };
      // 按下就算在动：松手以前不收按键，不会半路换掉底下的样子
      onLive(table);
    },
    onPointerMove: (e: PointerEvent) => {
      const t = turning.current;
      if (!t) return;
      if (!e.buttons) return dropped();
      const by = Math.abs(up) > 0.2 ? Math.sign(up) * (angle(e) - t.from) : (e.clientX - t.x) * 0.01;
      const next = turnBy(t.base, by);
      t.last = (!e.altKey && second(next, cam)) || next;
      onLive(t.last);
    },
    onPointerUp: () => {
      const t = turning.current;
      turning.current = null;
      if (t) onDrop(t.last);
    },
    onPointerCancel: dropped,
    onLostPointerCapture: dropped,
  };

  return (
    <div className="as-over">
      <svg aria-hidden="true">
        {rings.map((n) => {
          const f = n.target.feature;
          const cls = ['ring', !n.sure && 'unsure', n === first && 'first', n.target.hidden && 'hidden'].filter(Boolean).join(' ');
          const d = shape(f, n.target.at, cam);
          return (
            <g key={n.target.key} className={cls}>
              <path className="halo" d={d} />
              <path d={d} />
              {n === first && <path className="axis" d={axis(n.target.at, n.target.out, 70)} />}
            </g>
          );
        })}
        {deep && on && m0 && (
          <g className="depth">
            <path className="axis" d={line([cam.project(add(deep.mouth, deep.inward, -60 / (perMm || 5))), on(Math.max(deep.max, deep.now))])} />
            {ticksOf(deep, perMm).map((t) => {
              const c = on(t.depth);
              return <path key={t.depth} d={line([{ x: c.x - side.x / 3, y: c.y - side.y / 3 }, { x: c.x + side.x, y: c.y + side.y }])} />;
            })}
          </g>
        )}
      </svg>

      {first && (
        <p className="as-tag" style={at(shift(cam.project(first.target.at), 16, -34))}>
          <b>{label(first.target.instance)}</b> {spotShort(first.target.feature)}
          {dragging && <span className="muted">{doubtful && doubtful.d < first.d ? '　这里认不准，不会自动吸上' : first.d < 60 ? '　再近一点就吸上' : ''}</span>}
        </p>
      )}

      {deep && on && h && !dragging && isOpen(h, 'slide') && !turning.current && ticksOf(deep, perMm).map((t) => (
        <button
          key={t.depth} className={Math.abs(t.depth - deep.now) < 1e-6 ? 'as-tick on' : 'as-tick'} style={at(shift(on(t.depth), side.x + 2, side.y - 14))}
          aria-pressed={Math.abs(t.depth - deep.now) < 1e-6} onClick={() => onDrop(setDepth(table, t.depth))}
        >
          {t.text}
        </button>
      ))}
      {h && !dragging && pivot && !h.open.some((o) => o.kind === 'turn' && o.settled_by === 'same_shape') && (
        <button className="as-knob turn" style={at(shift(middle(h.id), -14, -44))} aria-label="转它：左右拖" {...spin}>
          <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 12a7.5 7.5 0 0 1 14 0M3 12l-.6-3.6M3 12l3.5-1M17 12l.6-3.6M17 12l-3.5-1" /></svg>
        </button>
      )}
      {!dragging && !h && hint && <p className="as-tag hint" style={{ transform: `${at(shift(middle(hint.id), -22, -14)).transform} translateX(-100%)` }}><b>{label(hint.id)}</b>{hint.text}</p>}
      {!dragging && hover && hover !== hint?.id && hover !== h?.id && <p className="as-tag quiet" style={at(shift(middle(hover), 18, -14))}>{label(hover)}</p>}
      {section && deep && <span className="sr-only">已经沿轴线切开</span>}
    </div>
  );
}
const shift = (p: Pt, x: number, y: number): Pt => ({ x: p.x + x, y: p.y + y });
