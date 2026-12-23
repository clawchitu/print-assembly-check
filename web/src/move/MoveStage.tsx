// 会动的 3D：件按关节摆，选中的关节有一段弧和把手，碰上的那一点有牌子。
import { type PointerEvent, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react';
import type { Label, Role, ScenePart } from '../model/scene';
import type { Pose, Vec3 } from '../model/types';
import { usePointing } from '../assemble/notDrawn';
import { loadMesh } from '../assemble/useParts';
import type { PartGeometry } from '../three/loader';
import { type Insets, type View, Viewer } from '../three/viewer';
import { LabelLayer } from '../ui/LabelLayer';
import { NoStage } from '../ui/NoStage';
import { VIEW_KEY, keep, keptNow } from '../ui/useKept';
import '../ui/viewer.css';
import { add, cross, flat, placed, turned, unit } from '../assemble/pose';
import { SIDES } from './load';
import { type Joint, nameOf } from './motion';
import { type Bundle, deg } from './result';

/** 轴看着是斜的、弯折看得清的角度 */
const VIEW = { az: -24, el: 14 };
const ARC_PX = 90;
const FINISH: Record<string, ScenePart['finish']> = { standard: 'steel', bought: 'bought' };

/** 能当转轴的一处孔或轴，at 在它正中 */
export interface Pivot { instance: string; feature: string; at: Vec3; name: string }

export interface MoveStageProps {
  data: Bundle;
  at: (part: string) => Pose;
  role: (part: string) => Role;
  /** 描虚线的 */
  asking?: string[];
  /** 正在拧的关节，它装在的那一节在哪、现在几度 */
  joint: { j: Joint; base: Pose; now: number; limits: [number | null, number | null] } | null;
  onTurn: (angle: number) => void;
  onPick: (part: string | null, at?: Vec3) => void;
  /** 正在挑转轴：指着哪个件，就把它的孔和轴标出来 */
  pivots?: { list: Pivot[]; onHover: (part: string) => void; onChoose: (p: Pivot) => void; /** 清单里正指着的那一处 */ lit: string | null };
  /** 正在挑哪面朝下：六个面各一个圈，指着哪个就画出那块地。box 是全部件占的方框 */
  ground?: { box: [Vec3, Vec3]; now: number | null; onChoose: (side: number) => void };
  /** 正在填的那根线，台面坐标 */
  path?: Vec3[];
  /** 去拼装页再回来，镜头不变 */
  keep?: boolean;
  /** 要看清的几个件和那一点；空的就是看全部 */
  look: { key: string; parts: string[]; at?: Vec3; poses?: ((part: string) => Pose)[] };
  labels: Label[];
  insets: Insets;
}

export function MoveStage(raw: MoveStageProps) {
  const pointing = usePointing();
  const p: MoveStageProps = pointing ? { ...raw, onPick: pointing.onPick, asking: pointing.at, pivots: undefined, ground: undefined } : raw;
  const host = useRef<HTMLDivElement>(null);
  const [viewer, setViewer] = useState<Viewer | null>(null);
  const [geometry, setGeometry] = useState<Map<string, PartGeometry> | null>(null);
  const [bad, setBad] = useState(false);
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const now = useRef(p);
  const flown = useRef(false);
  now.current = p;
  const { data, at, role, look, insets } = p;

  useEffect(() => {
    let v: Viewer;
    try {
      v = new Viewer(host.current!);
    } catch {
      return setBad(true);
    }
    v.onLost = () => setBad(true);
    v.onRestored = () => setBad(false);
    v.canvas.setAttribute('aria-label', '会动的零件。不想拖，可以用左边的滑块');
    setViewer(v);
    const off = v.onRender(redraw);
    return () => {
      off();
      setViewer(null);
      if (now.current.keep && flown.current) keep(VIEW_KEY, v.view);
      v.dispose();
    };
  }, []);
  useLayoutEffect(() => viewer?.setInsets(insets), [viewer, insets]);
  useEffect(() => {
    let on = true;
    const files = [...new Set(Object.values(data.parts).map((q) => q.mesh))];
    Promise.all(files.map(async (f) => [f, await loadMesh(f)] as const)).then((all) => on && setGeometry(new Map(all)), () => on && setBad(true));
    return () => {
      on = false;
    };
  }, [data.parts]);

  const names = useMemo(() => Object.keys(data.parts), [data.parts]);
  const roles = names.map(role).join();
  const asking = p.asking?.join() ?? '';
  useEffect(() => {
    if (!viewer || !geometry) return;
    viewer.setParts(names.filter((name) => geometry.has(data.parts[name].mesh)).map((name) => {
      const { label, kind, mesh } = data.parts[name];
      const part: ScenePart = { name, label, mesh, closed: true, finish: FINISH[kind ?? ''] ?? 'printed', role: now.current.role(name), about: !!now.current.asking?.includes(name), offset: [0, 0, 0], pose: now.current.at(name), from: null, isNew: false, explode: [0, 0, 0] };
      return { part, g: geometry.get(mesh)! };
    }));
  }, [viewer, geometry, names, roles, asking, data.parts]);
  useLayoutEffect(() => {
    if (viewer && geometry) viewer.setPoses(at);
  }, [viewer, geometry, at]);

  // 镜头：头一次看全部；点开碰上的那一刻，转到那几个件
  useEffect(() => {
    if (!viewer || !geometry) return;
    const was = now.current.keep && !flown.current ? keptNow<View>(VIEW_KEY) : undefined;
    if (was) {
      flown.current = true;
      return viewer.flyTo(was, 0);
    }
    const { parts, at: spot, poses } = now.current.look;
    const to = viewer.fitView(VIEW.az, VIEW.el, parts.length ? { only: parts, padding: 0.8 } : { padding: now.current.ground ? 0.14 : 0.04, poses });
    if (spot) Object.assign(to, best(viewer, spot, to));
    viewer.flyTo(to, flown.current ? 420 : 0);
    flown.current = true;
  }, [viewer, geometry, look.key, insets]);

  const tap = useRef<{ x: number; y: number } | null>(null);
  const local = (e: PointerEvent): [number, number] => {
    const r = host.current!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  return (
    <div className="viewer">
      <div
        className="viewer-host" ref={host} hidden={bad}
        onPointerMove={(e) => {
          if (!viewer || !p.pivots || e.buttons) return;
          const on = viewer.pick(...local(e))?.name;
          if (on) p.pivots.onHover(on);
        }}
        onPointerDown={(e) => { tap.current = { x: e.clientX, y: e.clientY }; }}
        onPointerUp={(e) => { if (viewer && tap.current && Math.hypot(e.clientX - tap.current.x, e.clientY - tap.current.y) < 4) { const on = viewer.pick(...local(e)); p.onPick(on?.name ?? null, on?.at); } }}
      />
      {viewer && geometry && !bad && p.joint && <Arc viewer={viewer} {...p.joint} insets={insets} onTurn={p.onTurn} local={local} />}
      {viewer && geometry && !bad && p.path && <Path viewer={viewer} at={p.path} />}
      {viewer && geometry && !bad && p.pivots && p.pivots.list.map((q) => {
        const { x, y } = viewer.project(q.at);
        return <button key={`${q.instance}/${q.feature}`} className={p.pivots!.lit === q.feature ? 'mv-pivot lit' : 'mv-pivot'} title={q.name} aria-label={`在这里转：${q.name}`} style={{ transform: `translate(${x - 11}px, ${y - 11}px)` }} onClick={() => p.pivots!.onChoose(q)} />;
      })}
      {viewer && geometry && !bad && p.ground && <Ground viewer={viewer} {...p.ground} />}
      {viewer && geometry && !bad && p.labels.length > 0 && <LabelLayer viewer={viewer} labels={p.labels} />}
      {bad && <NoStage insets={insets} label="会动的零件" />}
      {!geometry && !bad && <div className="viewer-note" style={insets}><p className="muted" role="status">正在取模型…</p></div>}
    </div>
  );
}

/** 六个面各一个圈；指着的、选好的那面画一块地 */
function Ground({ viewer, box: [lo, hi], now, onChoose }: NonNullable<MoveStageProps['ground']> & { viewer: Viewer }) {
  const [on, setOn] = useState<number | null>(null);
  const mid = lo.map((v, k) => (v + hi[k]) / 2) as Vec3;
  const half = lo.map((v, k) => (hi[k] - v) / 2) as Vec3;
  const room = Math.max(...half) * 0.15;
  const side = (n: number) => {
    const k = SIDES[n].findIndex(Boolean);
    const [a, b] = [0, 1, 2].filter((i) => i !== k);
    const at = mid.map((v, i) => (i === k ? v + SIDES[n][k] * half[k] : v)) as Vec3;
    const corner = (x: number, y: number) => viewer.project(at.map((v, i) => (i === a ? v + x * (half[a] + room) : i === b ? v + y * (half[b] + room) : v)) as Vec3);
    return { mid: viewer.project(add(at, SIDES[n], room)), quad: [corner(-1, -1), corner(1, -1), corner(1, 1), corner(-1, 1)].map((q) => `${q.x.toFixed(1)},${q.y.toFixed(1)}`).join(' ') };
  };
  const shown = on ?? now;
  return (
    <div className="mv-arc mv-ground">
      {shown !== null && <svg aria-hidden="true"><polygon points={side(shown).quad} /></svg>}
      {SIDES.map((_, n) => {
        const { x, y } = side(n).mid;
        return <button key={n} className={now === n ? 'mv-pivot lit' : 'mv-pivot'} title="这面朝下" aria-pressed={now === n} aria-label={`第 ${n + 1} 面朝下`} style={{ transform: `translate(${x - 11}px, ${y - 11}px)` }} onPointerEnter={() => setOn(n)} onPointerLeave={() => setOn(null)} onFocus={() => setOn(n)} onBlur={() => setOn(null)} onClick={() => onChoose(n)} />;
      })}
    </div>
  );
}

/** 点过的几处，按先后连起来 */
function Path({ viewer, at }: { viewer: Viewer; at: Vec3[] }) {
  const px = at.map((v) => viewer.project(v));
  return (
    <div className="mv-arc mv-path">
      <svg aria-hidden="true"><polyline points={px.map((q) => `${q.x.toFixed(1)},${q.y.toFixed(1)}`).join(' ')} /></svg>
      {px.map((q, i) => <span key={i} className="mv-dot small" style={{ transform: `translate(${q.x}px, ${q.y}px) translate(-50%, -50%)` }}>{i + 1}</span>)}
    </div>
  );
}

/** 从哪边看得见那一点：绕着转一圈，挑没被挡住、离平时角度最近的 */
function best(v: Viewer, at: Vec3, base: { az: number; el: number }): { az: number; el: number } {
  const was = v.view;
  const all = [0, 25, -25, 50, -50, 75, -75, 105, -105, 135, -135, 165, 195].flatMap((d) => [14, 35, -20, -45].map((el) => ({ az: base.az + d, el, far: Math.abs(d) + Math.abs(el - 14) }))).sort((a, b) => a.far - b.far);
  const ok = all.find(({ az, el }) => {
    v.view = { ...was, az, el };
    return !v.occluded(at);
  });
  v.view = was;
  return ok ? { az: ok.az, el: ok.el } : base;
}

type ArcProps = NonNullable<MoveStageProps['joint']> & { viewer: Viewer; insets: Insets; onTurn: (a: number) => void; local: (e: PointerEvent) => [number, number] };
/** 轴线、能转的那一段弧、两头的挡块和把手 */
function Arc({ viewer, insets, j, base, now, limits, onTurn, local }: ArcProps) {
  const n = unit(turned(base, j.axis.dir));
  const c = placed(base, j.axis.point);
  const mm = viewer.view.mmPerPx;
  const r = ARC_PX * mm;
  // 画的样子朝哪边，就从哪边量起
  const rest = unit(flat(Math.abs(n[2]) < 0.9 ? [0, 0, -1] : [0, -1, 0], n));
  const side = cross(n, rest);
  const spot = (a: number, k = 1): Vec3 => {
    const t = ((a - (j.drawn ?? 0)) * Math.PI) / 180;
    return add(add(c, rest, r * k * Math.cos(t)), side, r * k * Math.sin(t));
  };
  const px = (v: Vec3) => viewer.project(v);
  const path = (from: number, to: number) => {
    const steps = Math.max(2, Math.ceil(Math.abs(to - from) / 4));
    return `M${Array.from({ length: steps + 1 }, (_, i) => px(spot(from + ((to - from) * i) / steps))).map((q) => `${q.x.toFixed(1)},${q.y.toFixed(1)}`).join('L')}`;
  };
  const [lo, hi] = [limits[0] ?? -180, limits[1] ?? 180];
  // 轴线两头各穿出 20 像素
  const half = Math.max(24, r * 0.5);
  const [a, b] = [px(add(c, n, -half - 20 * mm)), px(add(c, n, half + 20 * mm))];
  const drag = (e: PointerEvent) => {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
    const [x, y] = local(e);
    let [found, near] = [now, Infinity];
    // 从现在的角度往两边找，免得在弧的背面跳过去
    for (let k = -90; k <= 90; k += 0.5) {
      const q = px(spot(now + k));
      const d = Math.hypot(q.x - x, q.y - y) + Math.abs(k) * 0.02;
      if (d < near) [near, found] = [d, now + k];
    }
    onTurn(Math.max(lo, Math.min(hi, Math.round(found))));
  };
  const knob = px(spot(now));
  const stops = ([[limits[0], lo], [limits[1], hi]] as const).map(([set, at]) => ({ set, q: px(spot(at)), away: px(spot(at, 1.42)) }));
  const tag = px(spot(now, 1.5));
  /** 字的正中在这里；会伸到两边的卡片、上面的标题底下，就往里让；还放不下就折行 */
  const inside = ({ x, y }: { x: number; y: number }) => ({ maxWidth: Math.max(100, viewer.size.w - insets.right - insets.left), transform: `translate(max(${insets.left}px, min(${x.toFixed(1)}px - 50%, ${viewer.size.w - insets.right}px - 100%)), ${Math.max(insets.top + 14, y).toFixed(1)}px) translateY(-50%)` });
  return (
    <div className="mv-arc">
      <svg aria-hidden="true">
        <path className="halo" d={path(lo, hi)} /><path d={path(lo, hi)} />
        <path className="halo" d={`M${a.x},${a.y}L${b.x},${b.y}`} /><path className="axis" d={`M${a.x},${a.y}L${b.x},${b.y}`} />
        {stops.map(({ q, set }, i) => <circle key={i} className={set === null ? 'open' : undefined} cx={q.x} cy={q.y} r="5" />)}
      </svg>
      {stops.map(({ away, set }, i) => set !== null && <span key={i} className="mv-stop small" style={inside(away)}>{deg(set)}</span>)}
      <span className="mv-tag" style={inside(tag)}>{nameOf(j)} {deg(now)}</span>
      <button
        className="as-knob" aria-label={`转${nameOf(j)}`} style={{ transform: `translate(${knob.x - 15}px, ${knob.y - 15}px)` }}
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)} onPointerMove={drag}
        onKeyDown={(e) => { const k = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key]; if (k) { e.preventDefault(); onTurn(Math.max(lo, Math.min(hi, Math.round(now) + k))); } }}
      />
    </div>
  );
}
