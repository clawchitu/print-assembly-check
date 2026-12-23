import { type CSSProperties, Fragment, type KeyboardEvent, type PointerEvent, useEffect, useMemo, useRef, useState } from 'react';
import type { Vec3 } from '../model/types';
import type { Viewer } from '../three/viewer';
import type { StageProps } from './Stage';
import type { Spot } from './align';
import { type Feature, isRound } from './features';
import { type Cam, type Depth, type Near, type Pt, SNAP, pivotOf, second, setDepth, slideBy, turnBy } from './near';
import { add, cross, dot, flat, placed, scale, sub, unit } from './pose';
import { type Table, isOpen, pieceOf } from './table';
import { find } from './mate';
import { patchOf } from './patch';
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

/** 牌子大约这么宽：左边放不下就放右边，不压在零件清单底下 */
const TAG = 260;

export function Overlay({ insets, table, parts, geometry, viewer, cam, near, dragging, deep, hover, hint, point, marks, faces, section, onLive, onDrop, onUse }: StageProps & { viewer: Viewer; cam: Cam; near: Near[]; dragging: boolean; deep: Depth | null; hover: string | null }) {
  const [asked, ask] = useState<string | null>(null);
  const turning = useRef<{ base: Table; from: number; x: number; last: Table } | null>(null);
  const label = (id: string) => parts.find((p) => p.name === id)!.label;
  /** 牌子从这里往右写；右边那张卡会切掉它就往左让，左边让到零件清单为止，还放不下就折行，字不能只剩半截。up：往上长，折几行也不盖住底下的点；顶上让开标题，字宁可盖住点也不能丢 */
  const beside = (p: Pt, widest = 320, up = false): CSSProperties => ({ maxWidth: Math.max(120, Math.min(widest, viewer.size.w - insets.right - insets.left + 4)), transform: `translate(max(${insets.left - 8}px, min(${p.x.toFixed(1)}px, ${(viewer.size.w - insets.right - 4).toFixed(1)}px - 100%)), ${up ? `max(${viewer.size.w <= 1000 || p.x < 500 ? 'var(--below, 116px)' : '8px'}, ${p.y.toFixed(1)}px - 100%)` : `${p.y.toFixed(1)}px`})` });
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

  // 横着的轴，刻度一个挨一个往右排；靠右那几个会让到同一处，那就从最低的那个往下，一人一行
  const spots = on ? ticksOf(deep!, perMm).map((t) => on(t.depth)) : [];
  const low = side.x === 0 && spots.some((q) => q.x + TAG > viewer.size.w - insets.right) ? Math.max(...spots.map((q) => q.y)) : null;
  const row = (q: Pt, i: number) => shift(low === null ? q : { x: q.x, y: low + 30 * i }, side.x + 2, side.y - 14);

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
  // 触屏上另一根手指去拖这个件：把手让开，转的这一下算完
  if (dragging) turning.current = null;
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
    onKeyDown: (e: KeyboardEvent) => {
      const s = { ArrowLeft: 1, ArrowUp: 1, ArrowRight: -1, ArrowDown: -1 }[e.key];
      if (!s || turning.current) return;
      e.preventDefault();
      onDrop(turnBy(table, ((up < 0 ? -s : s) * (e.shiftKey ? 1 : 5) * Math.PI) / 180));
    },
  };
  const nudge = (e: KeyboardEvent) => {
    const s = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!s || turning.current) return;
    e.preventDefault();
    const mm = Math.hypot(...cam.span(1, 0));
    const face = find(table.pieces, h!.mates[0].to);
    const by = cam.span(s[0] / mm, s[1] / mm);
    // 画面上的一下压到面上会变短（侧面也贴着时压到那条线上），按真走的长度补足
    const go = (k: number) => slideBy(table, scale(face && !isRound(face) ? flat(by, unit(face.normal)) : by, k));
    const spotOf = (t: Table) => placed(pieceOf(t, h!.id).pose, [0, 0, 0]);
    const far = Math.hypot(...sub(spotOf(go(1)), spotOf(table)));
    if (far > 0.05) onDrop(go((e.shiftKey ? 0.1 : 1) / far));
  };
  const spot = point && find(table.pieces, point);
  // 两头都能用的轴，清单里没说哪一头：两头都圈
  const both = !!spot && isRound(spot) && spot.either_way && spot.ends[1].kind === 'open' && (point!.whole || (spot.kind === 'shaft' && point!.side === undefined));
  const spotAt = !spot ? [] : !isRound(spot) ? [spot.point] : both ? spot.ends.map((e) => e.mouth) : [spot.ends[point!.side ?? (spot.kind === 'hole' ? 0 : 1)].mouth];
  // 平面整块亮出来
  const patchAt = (s: Spot | null) => {
    const f = s && pieceOf(table, s.instance).features.features.find((x) => x.id === s.feature);
    return f && !isRound(f) ? patchOf(geometry!.get(parts.find((p) => p.name === s!.instance)!.mesh)!, f) : null;
  };
  const patch = useMemo(() => patchAt(point), [point, table, geometry, parts]);
  const lit = useMemo(() => faces.map(patchAt), [faces, table, geometry, parts]);
  const drawn = (s: Spot, tris: NonNullable<typeof patch>) => tris.map((t) => line(t.map((v) => cam.project(placed(pieceOf(table, s.instance).pose, v))), true)).join('');
  const face = patch && drawn(point!, patch);
  const rim = (s: Spot) => {
    const f = find(table.pieces, s);
    return f && isRound(f) ? f.ends.map((e) => shape(f, e.mouth, cam)).join('') : '';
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
        {!dragging && faces.map((s, i) => <path key={i} className="face slight" d={lit[i] ? drawn(s, lit[i]!) : rim(s)} />)}
        {face && <path className="face" d={face} />}
        {spot && !face && spotAt.map((c, i) => (
          <g key={i} className="ring first">
            <path className="halo" d={shape(spot, c, cam)} />
            <path d={shape(spot, c, cam)} />
          </g>
        ))}
      </svg>

      {!dragging && marks.map((m, i) => {
        const c = cam.project(m.at);
        return <Fragment key={i}><span className={m.slight ? 'as-dot slight' : 'as-dot'} style={at(c)} /><p className="as-tag as-where" style={beside(shift(c, 14, i ? -30 + 32 * i : -2), 260, !i)}>{m.text}</p></Fragment>;
      })}
      {first && (
        <p className="as-tag" style={beside(shift(cam.project(first.target.at), 16, -34))}>
          <b>{label(first.target.instance)}</b> {spotShort(first.target.feature)}
          {dragging && <span className="muted">{doubtful && doubtful.d < first.d ? '　这里认不准，不会自动吸上' : first.d < 60 ? '　再近一点就吸上' : ''}</span>}
        </p>
      )}
      {!dragging && apart(rings.filter((n) => !n.sure).map((n) => ({ n, at: cam.project(n.target.at) }))).map(({ n, at: c }) => (
        <Fragment key={n.target.key}>
          <button
            className="as-ask" style={at(c)}
            aria-label={`${label(n.target.instance)} 的${spotShort(n.target.feature)}，认不准`} aria-expanded={asked === n.target.key}
            onPointerEnter={() => ask(n.target.key)} onFocus={() => ask(n.target.key)} onClick={() => ask(n.target.key)}
          >
            ?
          </button>
          {asked === n.target.key && <Doubt near={n} name={label(n.target.instance)} style={at(shift(c, 14, 14))} onUse={onUse} onClose={() => ask(null)} />}
        </Fragment>
      ))}

      {deep && on && h && !dragging && isOpen(h, 'slide') && !turning.current && ticksOf(deep, perMm).map((t, i) => (
        <button
          key={t.depth} className={Math.abs(t.depth - deep.now) < 1e-6 ? 'as-tick on' : 'as-tick'} style={beside(row(on(t.depth), i))}
          aria-pressed={Math.abs(t.depth - deep.now) < 1e-6} onClick={() => onDrop(setDepth(table, t.depth))}
        >
          {t.text}
        </button>
      ))}
      {h && !dragging && pivot && !h.open.some((o) => o.kind === 'turn' && o.settled_by === 'same_shape') && (
        <button className="as-knob turn" style={at(shift(middle(h.id), -14, -44))} aria-label="转它：左右拖，或者按左右键，一下 5 度" {...spin}>
          <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 12a7.5 7.5 0 0 1 14 0M3 12l-.6-3.6M3 12l3.5-1M17 12l.6-3.6M17 12l-3.5-1" /></svg>
        </button>
      )}
      {h && !dragging && isOpen(h, 'slide_on') && (
        <button className="as-knob move" style={at(shift(middle(h.id), -14, -10))} aria-label="在面上挪它：直接拖这个件，或者按方向键，一下 1 毫米" onKeyDown={nudge}>
          <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M10 3v14M3 10h14M8 5l2-2 2 2M8 15l2 2 2-2M5 8l-2 2 2 2M15 8l2 2-2 2" /></svg>
        </button>
      )}
      {!dragging && !h && hint && <p className="as-tag hint" style={middle(hint.id).x < insets.left + TAG ? beside(shift(middle(hint.id), 22, -14)) : { transform: `${at(shift(middle(hint.id), -22, -14)).transform} translateX(-100%)` }}><b>{label(hint.id)}</b>{hint.text}</p>}
      {!dragging && hover && hover !== hint?.id && hover !== h?.id && <p className="as-tag quiet" style={beside(shift(middle(hover), 18, -14))}>{label(hover)}</p>}
      {section && deep && <span className="sr-only">已经沿轴线切开</span>}
    </div>
  );
}
const shift = (p: Pt, x: number, y: number): Pt => ({ x: p.x + x, y: p.y + y });
/** 问号挨得太近就往右排开，不叠成一团 */
function apart<T extends { at: Pt }>(marks: T[]): T[] {
  const out: T[] = [];
  for (const m of marks) {
    let c = m.at;
    while (out.some((o) => Math.hypot(o.at.x - c.x, o.at.y - c.y) < ASK)) c = shift(c, ASK, 0);
    out.push({ ...m, at: c });
  }
  return out;
}
const ASK = 20;

function Doubt({ near, name, style, onUse, onClose }: { near: Near; name: string; style: CSSProperties; onUse: (n: Near) => void; onClose: () => void }) {
  return (
    <div className="card as-doubt" style={style} onPointerLeave={onClose} onKeyDown={(e) => e.key === 'Escape' && (e.stopPropagation(), onClose())}>
      <p><b>{name}</b> {spotShort(near.target.feature)}</p>
      {near.target.feature.doubts.map((d) => <p key={d.code}>{d.text}</p>)}
      {near.mine.doubts.map((d) => <p key={d.code}>自己这边：{d.text}</p>)}
      <p className="muted small">不会自动吸上</p>
      <button className="btn" onClick={() => onUse(near)}>用它对位</button>
    </div>
  );
}
