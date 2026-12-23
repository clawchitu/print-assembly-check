import { useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react';
import { AZ, EL, cutNormal } from '../model/cut';
import type { ScenePart } from '../model/scene';
import type { Vec3 } from '../model/types';
import type { PartGeometry } from '../three/loader';
import { type Insets, type View, Viewer, basis } from '../three/viewer';
import { NoStage } from '../ui/NoStage';
import { VIEW_KEY, keep, keptNow } from '../ui/useKept';
import { Overlay } from './Overlay';
import type { Align, Spot } from './align';
import { type Features, isRound } from './features';
import { type Frame, roomFor } from './layout';
import { type Piece, onTable } from './mate';
import { usePointing } from './notDrawn';
import { featureAt } from './patch';
import { type Cam, type Drag, type Near, type Target, AROUND, depthNow, dragTo, grab, rank, targetsFor } from './near';
import { HERE, add, dot, flat, home, len, placed, scale, sub, unit } from './pose';
import { type Table, groupOf, pieceOf } from './table';

export interface StageProps {
  table: Table;
  parts: ScenePart[];
  geometry: Map<string, PartGeometry> | null;
  insets: Insets;
  section: boolean;
  /** 选中的件：周围能对的地方亮着 */
  picked: string | null;
  onPick: (id: string | null) => void;
  /** 拖到一半的样子，不进撤销 */
  onLive: (t: Table | null) => void;
  /** 松手 */
  onDrop: (t: Table) => void;
  /** 有一处没记下来就去拖别的件 */
  onBusy: () => void;
  onUse: (n: Near) => void;
  /** 「对位…」清单里指着的那一处 */
  point: Spot | null;
  /** 开着「对位…」：3D 里也能指、能点 */
  aim: Pick<Align, 'can'> | null;
  onAim: (s: Spot | null) => void;
  onSpot: (s: Spot) => void;
  /** 点开的那一条问题在哪 */
  marks: { at: Vec3; text: string; slight: boolean }[];
  /** 那一条说的是哪几处：亮出来 */
  faces: Spot[];
  /** 屏幕上这一点在台上哪里，和现在看着的中间一样远。Stage 自己填 */
  reach: { current: ((x: number, y: number) => Vec3) | null };
  /** 画面上露出来的空处，一个件一处：件的正中间放哪。有一个放不下就是 null */
  room: { current: ((fresh: Features[], on: Piece[]) => Vec3[] | null) | null };
  /** 人拖过来放下的件：放在手边了，镜头不用动 */
  calm: string[];
  /** 先拖它试试 */
  hint: { id: string; text: string } | null;
}
const FAR = 3;

/** 件在画面上占的那一块 */
function frame(v: Viewer, { pose, features: { box: { min, max } } }: Pick<Piece, 'pose' | 'features'>): Frame {
  const all = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => v.project(placed(pose, [i & 1 ? max[0] : min[0], i & 2 ? max[1] : min[1], i & 4 ? max[2] : min[2]])));
  const [x, y] = [all.map((p) => p.x), all.map((p) => p.y)];
  return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)];
}
/** 四块卡中间露出来的地方 */
const open = (v: Viewer, { top, right, bottom, left }: Insets): Frame => [left, top, v.canvas.clientWidth - right, v.canvas.clientHeight - bottom];
const within = (a: Frame, b: Frame) => a[0] >= b[0] && a[1] >= b[1] && a[2] <= b[2] && a[3] <= b[3];

/** 3D 和上面的圈、轴线、刻度。按住件是拖件，按住空处是转 */

export function Stage(raw: StageProps) {
  const pointing = usePointing();
  // 在点「挨着的件」：点只是选，不拖、不对位
  const p: StageProps & { pointing?: boolean } = pointing ? { ...raw, picked: null, onPick: pointing.onPick, aim: null, hint: null, pointing: true } : raw;
  const asked = pointing?.at.join() ?? '';
  const host = useRef<HTMLDivElement>(null);
  const [viewer, setViewer] = useState<Viewer | null>(null);
  const [bad, setBad] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  /** 镜头停下来一次加一 */
  const [settled, settle] = useReducer((n: number) => n + 1, 0);
  const now = useRef(p);
  now.current = p;
  const known = useRef<string[]>([]);

  useEffect(() => {
    let v: Viewer;
    try {
      v = new Viewer(host.current!);
    } catch {
      return setBad(true);
    }
    v.onLost = () => setBad(true);
    v.onRestored = () => setBad(false);
    v.canvas.setAttribute('aria-label', '台上的零件。不想拖，可以用左边每一行的「对位…」');
    setViewer(v);
    const off = v.onRender(redraw);
    return () => {
      off();
      setViewer(null);
      if (known.current.length) keep(VIEW_KEY, v.view);
      v.dispose();
    };
  }, []);
  const { insets, geometry, table, parts, section, picked } = p;
  useLayoutEffect(() => viewer?.setInsets(insets), [viewer, insets]);

  // 自动切开的只是正在对的这一处：和它无关的件整个留着
  const held = table.held;
  const inside = held ? [held.id, ...held.mates.flatMap((m) => groupOf(table, m.to.instance))].join() : '';
  // 颜色、显隐变了重摆；只是挪位置，就只挪
  const hot = drag?.id ?? table.held?.id ?? null;
  const spots = useRef(new Map<string, unknown>());
  useEffect(() => {
    if (!viewer || !geometry) return;
    spots.current = new Map(now.current.table.pieces.map((q) => [q.id, q.pose]));
    viewer.setParts(parts.map((part) => ({ part: { ...part, pose: pieceOf(now.current.table, part.name).pose, role: part.name === hot ? 'new' : 'plain', about: asked.split(',').includes(part.name) || (part.name === hover && part.name !== hot), whole: !!inside && !inside.split(',').includes(part.name) }, g: geometry.get(part.mesh)! })));
  }, [viewer, geometry, parts, hot, hover, inside, asked]);
  useLayoutEffect(() => {
    if (!viewer || !geometry) return;
    for (const q of table.pieces) if (spots.current.get(q.id) !== q.pose) viewer.setPose(q.id, q.pose);
    spots.current = new Map(table.pieces.map((q) => [q.id, q.pose]));
  }, [viewer, geometry, table.pieces]);
  // 新来的件有一点在画面外，才退远；都看得见就不动镜头。人转好的角度不动
  useEffect(() => {
    const was = known.current;
    known.current = viewer && geometry ? parts.map((q) => q.name) : [];
    if (!viewer || !geometry) return;
    if (!was.length) viewer.flyTo(keptNow<View>(VIEW_KEY) ?? viewer.fitView(AZ, EL), 0);
    else if (parts.length > was.length && parts.some((q) => !was.includes(q.name) && !now.current.calm.includes(q.name) && !within(frame(viewer, pieceOf(now.current.table, q.name)), open(viewer, now.current.insets)))) viewer.flyTo(viewer.fitView(viewer.view.az, viewer.view.el));
  }, [viewer, geometry, parts.length]);

  const deep = useMemo(() => depthNow(table), [table]);
  // 切面过轴线。插的过程中轴线不动，切面也不重算
  const [mouth, inward] = [deep?.mouth.join(), deep?.inward.join()];
  useEffect(() => {
    if (!viewer || !geometry) return;
    if (!section) return viewer.setSection(null);
    const point = deep?.mouth ?? viewer.view.target.toArray();
    viewer.setSection({ point, normal: cutNormal(deep?.inward ?? [0, 0, -1], viewer.view.az, viewer.view.el) });
  }, [viewer, geometry, section, mouth, inward, settled]);

  const cam = useMemo((): Cam | null => viewer && { project: (at) => viewer.project(at), span: (x, y) => viewer.span(x, y), get toward() { return basis(viewer.view.az, viewer.view.el).z.toArray(); } }, [viewer]);
  p.reach.current = viewer && cam && ((x, y) => {
    const r = host.current!.getBoundingClientRect();
    const mid = viewer.view.target.toArray();
    const c = cam.project(mid);
    return add(mid, cam.span(x - r.left - c.x, y - r.top - c.y));
  });
  p.room.current = viewer && cam && ((fresh, on) => {
    const area = open(viewer, insets);
    const busy = on.map((q) => frame(viewer, q));
    const spots: Vec3[] = [];
    for (const features of fresh) {
      const [x0, y0, x1, y1] = frame(viewer, { pose: HERE, features });
      const at = roomFor([x1 - x0, y1 - y0], area, busy);
      if (!at) return null;
      busy.push([at[0] - (x1 - x0) / 2, at[1] - (y1 - y0) / 2, at[0] + (x1 - x0) / 2, at[1] + (y1 - y0) / 2]);
      const mid = viewer.view.target.toArray();
      const c = cam.project(mid);
      spots.push(add(mid, cam.span(at[0] - c.x, at[1] - c.y)));
    }
    return spots;
  });
  const lookFor = (id: string, t: Table) =>
    groupOf(t, id).length > 1 ? [] : targetsFor(pieceOf(t, id), t.pieces.filter((q) => q.id !== id), (at, out, on) => out.reduce((s, x, i) => s + x * cam!.toward[i], 0) < 0.02 || viewer!.occluded(add(at, out, 0.05), on));

  // 松手以后还选着的件：周围能对的、认不准的照样亮着，能点。镜头动了要重量谁被挡住，停下来再量
  const [rest, setRest] = useState<Target[]>([]);
  useEffect(() => {
    if (!viewer) return;
    let timer = 0;
    const off = viewer.onView(() => {
      clearTimeout(timer);
      timer = window.setTimeout(settle, 150);
    });
    return () => {
      clearTimeout(timer);
      off();
    };
  }, [viewer]);
  useEffect(() => {
    setRest(viewer && geometry && picked && !drag && !table.held ? lookFor(picked, table) : []);
  }, [viewer, geometry, picked, drag, table, settled]);

  // ───────── 手 ─────────
  const press = useRef<{ x: number; y: number; id: string; pointer: number; drag: Drag | null; last: Table | null } | null>(null);
  /** 细小的件不好点：没点中就在旁边几个像素找 */
  const at = (e: { clientX: number; clientY: number }) => {
    const r = host.current!.getBoundingClientRect();
    const [x, y] = [e.clientX - r.left, e.clientY - r.top];
    for (const [dx, dy] of [[0, 0], [-7, 0], [7, 0], [0, -7], [0, 7]]) {
      const hit = viewer?.pick(x + dx, y + dy);
      if (hit) return hit.name;
    }
    return null;
  };
  /** 「对位…」开着时指着的是哪一处：先看孔口，再看点到的那个面、那段圆柱。现在选不了的不算 */
  const spotAt = (e: { clientX: number; clientY: number }): Spot | null => {
    if (!p.aim || !viewer || !cam || !geometry) return null;
    const r = host.current!.getBoundingClientRect();
    const [x, y] = [e.clientX - r.left, e.clientY - r.top];
    const mm = Math.hypot(...cam.span(1, 0));
    let best: { s: Spot; d: number } | null = null;
    for (const q of table.pieces) {
      for (const raw of q.features.features) {
        if (raw.kind !== 'hole') continue;
        const f = onTable(q.pose, raw);
        if (!isRound(f)) continue;
        f.ends.forEach((end, i) => {
          if (i && !(f.either_way && end.kind === 'open')) return;
          const c = cam.project(end.mouth);
          const d = Math.hypot(c.x - x, c.y - y);
          const out = scale(f.axis.dir, i ? 1 : -1);
          if (d > Math.max(8, f.drawn_diameter / 2 / mm) || (best && d >= best.d) || dot(out, cam.toward) < 0.02 || viewer.occluded(add(end.mouth, out, 0.05), q.id)) return;
          const s = { instance: q.id, feature: f.id, side: i as 0 | 1 };
          if (p.aim!.can(s)) best = { s, d };
        });
      }
    }
    if (best) return (best as { s: Spot }).s;
    const hit = viewer.pick(x, y);
    if (!hit) return null;
    const q = pieceOf(table, hit.name);
    const f = featureAt(geometry.get(parts.find((k) => k.name === hit.name)!.mesh)!, q.features, home(q.pose, hit.at));
    if (!f) return null;
    // 剖面切开的地方，射线穿过切面打到了里面的背面：那是看不见的，不算
    const placedF = onTable(q.pose, f);
    let out: Vec3;
    let side: 0 | 1 | undefined;
    if (isRound(placedF)) {
      const { dir, point } = placedF.axis;
      out = scale(flat(sub(hit.at, point), unit(dir)), placedF.kind === 'hole' ? -1 : 1);
      const [e0, e1] = placedF.ends;
      const both = placedF.either_way && e0.kind === 'open' && e1.kind === 'open';
      if (placedF.kind === 'shaft') side = both && len(sub(e0.mouth, hit.at)) < len(sub(e1.mouth, hit.at)) ? 0 : 1;
      else {
        // 视线是不是从第 1 头的口看进来的。剖面里从侧面看到的孔壁不是，算第 0 头
        const k = dot(sub(e1.mouth, hit.at), dir) / dot(cam.toward, dir);
        const by = add(hit.at, cam.toward, k);
        const from1 = dot(dir, cam.toward) > 1e-6 && len(flat(sub(by, point), unit(dir))) < placedF.drawn_diameter / 2 + 0.05;
        if (from1 && !both) return null;
        side = from1 ? 1 : 0;
      }
    } else out = placedF.normal;
    if (dot(out, cam.toward) <= 0) return null;
    const s = { instance: q.id, feature: f.id, side };
    return p.aim.can(s) ? s : null;
  };
  const hollow = useRef<{ x: number; y: number; spot: Spot } | null>(null);
  const down = (e: React.PointerEvent) => {
    if (e.button !== 0 || e.shiftKey || !geometry || press.current || (e.target as Element) !== viewer?.canvas) return;
    const id = at(e);
    if (!id) {
      // 通孔中间是空的，点那里也是点这个孔
      const spot = spotAt(e);
      hollow.current = spot && { x: e.clientX, y: e.clientY, spot };
      if (!spot) p.onPick(null);
      return;
    }
    // 不往下传：这一下是拖件，不是转镜头
    e.stopPropagation();
    e.preventDefault();
    host.current!.setPointerCapture?.(e.pointerId);
    press.current = { x: e.clientX, y: e.clientY, id, pointer: e.pointerId, drag: null, last: null };
  };
  const step = (e: React.PointerEvent | { clientX: number; clientY: number; altKey: boolean }) => {
    const q = press.current!;
    const [dx, dy] = [e.clientX - q.x, e.clientY - q.y];
    if (!q.drag) {
      if (Math.hypot(dx, dy) < FAR || now.current.pointing) return;
      const t = now.current.table;
      if (t.held && t.held.id !== q.id) {
        end();
        return p.onBusy();
      }
      q.drag = grab(t, q.id, groupOf(t, q.id), lookFor(q.id, t));
      setHover(null);
      p.onPick(q.id);
      setDrag(q.drag);
    }
    q.last = dragTo(q.drag, dx, dy, e.altKey, cam!);
    p.onLive(q.last);
  };
  const move = (e: React.PointerEvent) => {
    if (press.current?.pointer === e.pointerId) return step(e);
    if (p.aim && !e.buttons) p.onAim((e.target as Element) === viewer?.canvas ? spotAt(e) : p.point);
    if (e.pointerType === 'mouse' && !e.buttons && geometry) setHover((e.target as Element) === viewer?.canvas ? at(e) : null);
  };
  const end = () => {
    const q = press.current;
    press.current = null;
    setDrag(null);
    return q;
  };
  const up = (e: React.PointerEvent) => {
    // 没挪动才算点；挪了是在转镜头
    const h = hollow.current;
    hollow.current = null;
    if (h && Math.hypot(e.clientX - h.x, e.clientY - h.y) < FAR) return p.onSpot(h.spot);
    if (press.current?.pointer !== e.pointerId) return;
    const q = end()!;
    if (q.last) return p.onDrop(q.last);
    const spot = spotAt(e);
    if (spot) p.onSpot(spot);
    else if (!p.aim) p.onPick(q.id);
  };
  // 半路被系统打断：回到按下以前，不留半截
  const cancel = (e: React.PointerEvent) => {
    hollow.current = null;
    if (press.current?.pointer !== e.pointerId) return;
    end();
    p.onLive(null);
  };

  // 选着的件要量离得多远，只在它附近亮
  const me = picked && !drag && !table.held ? pieceOf(table, picked) : null;
  const near = drag ? (drag.mode === 'free' ? drag.near : []) : me && cam ? rank(me, rest, cam) : [];
  return (
    <div className={drag ? 'as-stage dragging' : hover ? 'as-stage over' : 'as-stage'} onPointerDownCapture={down} onPointerMove={move} onPointerUp={up} onPointerCancel={cancel} onPointerLeave={() => { setHover(null); if (p.aim) p.onAim(null); }} onWheelCapture={(e) => press.current && e.stopPropagation()}>
      <div className="viewer-host" ref={host} hidden={bad} />
      {bad && <NoStage insets={insets} label="台上的零件" />}
      {viewer && cam && geometry && !bad && <Overlay {...p} viewer={viewer} cam={cam} near={near.filter((n) => n.d < AROUND)} dragging={!!drag} deep={deep} hover={hover} />}
    </div>
  );
}
