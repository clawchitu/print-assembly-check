// 拖到哪了、该对哪一处：在画面上量远近，摆的位置只由特征的原值算（mate.ts）。不认识 React 和 3D 库，好单独测。
import type { Vec3 } from '../model/types';
import { type Feature, type Plane, type Round, isRound } from './features';
import { type Mate, type Piece, type Stop, align, alignMore, depthOf, find, fits, onTable, stopsOf, throughOf } from './mate';
import { add, cross, dot, flat, len, moved, placed, scale, spun, sub, unit } from './pose';
import { type Held, type Table, fixedBy, isOpen, pieceOf, railOf, setPose, snap, snapMore } from './table';

export interface Pt {
  x: number;
  y: number;
}
export interface Cam {
  project(p: Vec3): Pt;
  /** 画面上挪这么多像素，在朝着相机的平面里是多少毫米 */
  span(dx: number, dy: number): Vec3;
  /** 指向相机 */
  toward: Vec3;
}

/** 吸上、松开、只亮附近、刻度粘住、刻度合并，都是画面上的像素 */
export const SNAP = 24;
export const LET_GO = 36;
export const AROUND = 200;
const STICK = 8;
/** 被挡住、背对着的孔口，要离得更近才吸：多半只是路过 */
const SNAP_HIDDEN = 12;
/** 比这小的面（平方毫米）不自动贴：销的端面、倒角边，几乎都不是要对的 */
const SMALL_FACE = 20;
const TOP_FACES = 12;

const px = (a: Pt, b: Pt) => Math.hypot(a.x - b.x, a.y - b.y);
function toSegment(p: Pt, a: Pt, b: Pt) {
  const [dx, dy] = [b.x - a.x, b.y - a.y];
  const d = dx * dx + dy * dy;
  const k = d ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / d)) : 0;
  return px(p, { x: a.x + dx * k, y: a.y + dy * k });
}

/** 别的件上能对的一处。孔的两头都进得去时，一头算一处 */
export interface Target {
  key: string;
  instance: string;
  /** 在台上的样子 */
  feature: Feature;
  side: 0 | 1;
  at: Vec3;
  /** 往外伸的方向 */
  out: Vec3;
  hidden: boolean;
}

export const big = (fs: Feature[]): Plane[] =>
  fs
    .filter((f): f is Plane => f.kind === 'plane' && f.certain && f.area >= SMALL_FACE)
    .sort((a, b) => b.area - a.area)
    .slice(0, TOP_FACES);

/** 别的件上、和正拖的件配得上的地方。hidden 由画面那边量 */
export function targetsFor(mine: Piece, others: Piece[], hidden: (at: Vec3, out: Vec3, instance: string) => boolean): Target[] {
  const own = mine.features.features;
  const faces = big(own);
  return others.flatMap((p) => {
    const rounds = p.features.features.filter((f): f is Round => isRound(f) && own.some((m) => isRound(m) && fits(m, f)));
    const flatOnes = faces.length ? big(p.features.features) : [];
    return [
      ...rounds.flatMap((r) => {
        const f = onTable(p.pose, r);
        // 孔从开口进；轴要用尖那头
        const first = f.kind === 'hole' ? 0 : 1;
        const sides = f.either_way && f.ends[1 - first].kind === 'open' ? [first, 1 - first] : [first];
        return sides.map((s) => {
          const at = f.ends[s].mouth;
          const out = unit(sub(f.ends[s].at, f.ends[1 - s].at));
          return { key: `${p.id}|${f.id}|${s}`, instance: p.id, feature: f, side: s as 0 | 1, at, out, hidden: hidden(at, out, p.id) };
        });
      }),
      ...flatOnes.map((r) => {
        const f = onTable(p.pose, r);
        return { key: `${p.id}|${f.id}|0`, instance: p.id, feature: f, side: 0 as const, at: f.point, out: f.normal, hidden: false };
      }),
    ];
  });
}

export interface Way {
  flip: boolean;
  far: boolean;
  /** 轴的哪一头先进、从孔的哪一头进 */
  tip: 0 | 1;
  into: 0 | 1;
}
/** 这根轴进这个孔，有哪几种放法。不能两头用的（螺丝）只有尖先进 */
export function waysOf(mine: Round, other: Round): Way[] {
  const [shaft, hole] = mine.kind === 'shaft' ? [mine, other] : [other, mine];
  const [tail, back] = [shaft.either_way, hole.either_way && hole.ends[1].kind === 'open'];
  return [
    { flip: false, far: false, tip: 1, into: 0 },
    ...(tail ? [{ flip: true, far: false, tip: 0, into: 0 } as Way] : []),
    ...(back ? [{ flip: true, far: true, tip: 1, into: 1 } as Way] : []),
    ...(back && tail ? [{ flip: false, far: true, tip: 0, into: 1 } as Way] : []),
  ];
}
export const wayNow = (h: Held, mine: Round, other: Round) => waysOf(mine, other).find((w) => w.flip === h.mates[0].flip && w.far === h.far);

export interface Near {
  target: Target;
  /** 自己这边的那一处，在台上的样子 */
  mine: Feature;
  /** 两边都认得准，或者人指名要对的。不是的话永远不自动吸 */
  sure: boolean;
  /** 画面上还差多少 */
  d: number;
  /** 排先后用：越小越像是要对它 */
  score: number;
}

/** 每一处还差多远，由近到远。人指名要对的（allowed）和认得准的一样算 */
export function rank(mine: Piece, targets: Target[], cam: Cam, allowed: string[] = []): Near[] {
  const rounds = mine.features.features.filter(isRound).filter((f) => f.certain);
  const faces = big(mine.features.features).map((f) => onTable(mine.pose, f));
  // 自己这边全认不准的，照样指给人看能对哪里，但不算认得准
  const own = (rounds.length ? rounds : mine.features.features.filter(isRound)).map((f) => onTable(mine.pose, f));
  const out: Near[] = [];
  for (const t of targets) {
    const f = t.feature;
    let best: Near | null = null;
    const at = cam.project(t.at);
    const put = (m: Feature, d: number, score: number) => {
      if (!best || score < best.score) best = { target: t, mine: m, sure: (m.certain && f.certain) || allowed.includes(t.key), d, score };
    };
    if (isRound(f)) {
      for (const m of own) {
        if (!fits(m, f)) continue;
        const [shaft, hole] = m.kind === 'shaft' ? [m, f] : [f, m];
        const [a, b] = shaft.ends.map((e) => cam.project(e.mouth));
        const mouths = m.kind === 'shaft' ? [at] : hole.ends.slice(0, hole.either_way ? 2 : 1).map((e) => cam.project(e.mouth));
        for (const p of mouths) {
          const d = toSegment(p, a, b);
          const tip = shaft.either_way ? Math.min(px(p, a), px(p, b)) : px(p, b);
          // 一样近时：挑尖对着的、看得见的、粗细最像的
          put(m, d, d + tip * 0.15 + (t.hidden ? 30 : 0) + Math.min(30, 8 * Math.abs(hole.drawn_diameter - shaft.drawn_diameter)));
        }
      }
    } else {
      // 贴面：两个面已经差不多朝着对方才算，免得一靠近就翻过来。排在孔后面
      for (const m of faces) if (dot(m.normal, f.normal) < -0.9) put(m, px(cam.project(m.point), at), 1000 + px(cam.project(m.point), at));
    }
    if (best) out.push(best);
  }
  return out.sort((a, b) => Number(b.sure) - Number(a.sure) || a.score - b.score);
}

/** 该吸哪一处。认不准的永远不自动吸 */
export const pull = (list: Near[]): Near | null =>
  list.find((n) => n.sure && n.d < (n.target.hidden ? SNAP_HIDDEN : SNAP)) ?? null;

/** 吸上去：几种放法里挑转得最少的 */
export function snapTo(t: Table, id: string, mine: Feature, target: Pick<Target, 'instance' | 'feature' | 'side'> & { exact?: boolean }, picked: boolean): Table {
  const piece = pieceOf(t, id);
  // mine 可能已经是台上的样子，位置一律从件自己的特征重算
  const own = piece.features.features.find((f) => f.id === mine.id)!;
  const m = onTable(piece.pose, own);
  const f = target.feature;
  let way = { flip: false, far: false };
  if (isRound(m) && isRound(f)) {
    const all = waysOf(m, f);
    // 拖的是轴：人对着哪个孔口就从哪个进。拖的是孔：套轴的哪一头都行，不为了那一头翻过来
    // exact：人点的就是那一头，要翻也照办
    const here = m.kind === 'shaft' ? all.filter((w) => w.into === target.side) : target.exact ? all.filter((w) => w.tip === target.side) : all;
    const turn = (w: Way) => (w.flip ? -1 : 1) * dot(m.axis.dir, f.axis.dir);
    // 转得一样多的，套人对着的那一头
    const other = (w: Way) => Number(m.kind === 'hole' && w.tip !== target.side);
    way = (here.length ? here : all).sort((a, b) => (Math.abs(turn(b) - turn(a)) > 1e-9 ? turn(b) - turn(a) : other(a) - other(b)))[0];
  }
  const next = snap(t, id, { kind: isRound(f) ? 'coaxial' : 'flush', mine: mine.id, to: { instance: target.instance, feature: f.id }, flip: way.flip }, way.far, picked);
  if (isRound(f)) return next;
  // 贴面先对着面的中间：只贴平不挪过去，画面上挨着、其实隔着老远，会悬在空处
  const now = onTable(pieceOf(next, id).pose, own as Plane);
  return slideBy(next, flat(sub(f.point, now.point), unit(f.normal)));
}

// ───────── 吸上以后 ─────────

const parts = (t: Table, m: Mate) => {
  const piece = t.pieces.find((p) => p.id === t.held!.id)!;
  return { piece, mine: piece.features.features.find((f) => f.id === m.mine)!, other: find(t.pieces, m.to)! };
};
export interface Depth {
  now: number;
  stops: Stop[];
  /** 最深到这里：有台肩、有底就是它，通孔随便穿 */
  max: number;
  /** 孔口、往里的方向 */
  mouth: Vec3;
  inward: Vec3;
  /** 件往哪边挪是更深：动的是孔时和 inward 反着 */
  sense: 1 | -1;
}
/** 插多深：现在多少、能停的几处。没有轴对孔就是 null */
export function depthNow(t: Table): Depth | null {
  const m = t.held?.mates[0];
  if (!m || m.kind !== 'coaxial') return null;
  const { piece, mine, other } = parts(t, m);
  if (!isRound(mine) || !isRound(other)) return null;
  const way = wayNow(t.held!, mine, other)!;
  const on = { mine: piece.features, other: pieceOf(t, m.to.instance).features };
  const stops = stopsOf(mine, other, m.flip, t.held!.far, on);
  const hole = mine.kind === 'shaft' ? other : onTable(piece.pose, mine);
  const hard = stops.filter((s) => s.kind === 'shoulder' || s.kind === 'tip_at_bottom').map((s) => s.depth);
  const inward = unit(sub(hole.ends[1 - way.into].at, hole.ends[way.into].at));
  return {
    now: depthOf(piece.pose, mine, other, m.flip, t.held!.far),
    stops,
    max: hard.length ? Math.min(...hard) : throughOf(mine, other, m.flip, t.held!.far, on),
    mouth: hole.ends[way.into].mouth,
    inward,
    sense: mine.kind === 'shaft' ? 1 : -1,
  };
}
export function setDepth(t: Table, depth: number): Table {
  const m = t.held!.mates[0];
  const { piece, mine, other } = parts(t, m);
  const d = depthNow(t)!;
  return setPose(t, piece.id, align(piece.pose, mine, other, m.flip, Math.max(0, Math.min(d.max, depth)), t.held!.far));
}

/** 转多少：绕着哪根线转 */
export function pivotOf(t: Table): { at: Vec3; dir: Vec3 } | null {
  if (!t.held || !isOpen(t.held, 'turn')) return null;
  const { mine, piece, other } = parts(t, fixedBy(t.held));
  if (isRound(other)) return { at: other.axis.point, dir: unit(other.axis.dir) };
  return { at: (onTable(piece.pose, mine) as Plane).point, dir: unit((other as Plane).normal) };
}

/** 还没定的那几样，能不能再对上一处孔把它定住：画面上够近就对 */
export function second(t: Table, cam: Cam): Table | null {
  const h = t.held!;
  if (!isOpen(h, 'slide_on') && !isOpen(h, 'turn')) return null;
  const first = parts(t, fixedBy(h));
  const along = isRound(first.other) ? unit(first.other.axis.dir) : unit((first.other as Plane).normal);
  let best: { d: number; mine: string; to: Mate['to'] } | null = null;
  for (const mine of first.piece.features.features) {
    if (!isRound(mine) || !mine.certain || h.mates.some((m) => m.mine === mine.id)) continue;
    const m = onTable(first.piece.pose, mine);
    if (len(cross(unit(m.axis.dir), along)) > 1e-6) continue;
    for (const p of t.pieces) {
      if (p.id === h.id) continue;
      for (const raw of p.features.features) {
        if (!isRound(raw) || !raw.certain) continue;
        const o = onTable(p.pose, raw);
        if (len(cross(unit(o.axis.dir), along)) > 1e-6 || Math.abs(o.drawn_diameter - m.drawn_diameter) > 0.5) continue;
        const gap = flat(sub(o.axis.point, m.axis.point), along);
        const d = px(cam.project(m.axis.point), cam.project(add(m.axis.point, gap)));
        // 顺着面看过去时，画面上很近、实际很远的不算
        if (d >= SNAP || len(gap) > len(cam.span(SNAP * 2, 0)) || (best && d >= best.d)) continue;
        const got = alignMore(first.piece, first, h.open, mine, o, railOf(t));
        if (got && got.off < 0.5) best = { d, mine: mine.id, to: { instance: p.id, feature: raw.id } };
      }
    }
  }
  return best && snapMore(t, best.mine, best.to);
}

// ───────── 一次拖动 ─────────

export interface Drag {
  id: string;
  /** 按下时台上的样子 */
  start: Table;
  /** 一起挪的几个件 */
  group: string[];
  targets: Target[];
  allowed: string[];
  mode: 'free' | 'slide' | 'face' | 'turn' | 'fixed';
  /** 进到这个状态时台上的样子、鼠标走到哪 */
  base: Table;
  from: Pt;
  /** 吸上那一刻离轴线还有多远（画面上，带方向） */
  off: number;
  /** 吸到面上那一刻，离那个面的中间还有多远（画面上） */
  gap: Pt;
  /** 这一下拖动里刚吸上的：拉开就松。以前就吸着的面，在面上怎么拖都行 */
  fresh: boolean;
  /** 离得近的，由近到远；画圈用 */
  near: Near[];
}
const modeOf = (h: Held): Drag['mode'] => (isOpen(h, 'slide') ? 'slide' : isOpen(h, 'slide_on') ? 'face' : isOpen(h, 'turn') ? 'turn' : 'fixed');

export function grab(t: Table, id: string, group: string[], targets: Target[], allowed: string[] = []): Drag {
  return { id, start: t, group, targets, allowed, mode: t.held?.id === id ? modeOf(t.held) : 'free', base: t, from: { x: 0, y: 0 }, off: 0, gap: { x: 0, y: 0 }, fresh: false, near: [] };
}

/** 轴线在画面上的方向和一毫米几个像素。快要正对着看时用上下当深浅 */
function onScreen(cam: Cam, at: Vec3, dir: Vec3) {
  const [a, b] = [cam.project(at), cam.project(add(at, dir, 10))];
  const [x, y] = [(b.x - a.x) / 10, (b.y - a.y) / 10];
  const n = Math.hypot(x, y);
  const full = 1 / len(cam.span(1, 0));
  return n > full * 0.15 ? { u: { x: x / n, y: y / n }, perMm: n } : { u: { x: 0, y: 1 }, perMm: full };
}

/** 鼠标从按下走了 dx、dy：台上该是什么样。d 会跟着改 */
export function dragTo(d: Drag, dx: number, dy: number, alt: boolean, cam: Cam): Table {
  const go: Pt = { x: dx - d.from.x, y: dy - d.from.y };
  if (d.mode === 'slide') {
    const deep = depthNow(d.base)!;
    const { u, perMm } = onScreen(cam, deep.mouth, deep.inward);
    const along = deep.sense * (go.x * u.x + go.y * u.y);
    const aside = d.off + go.x * -u.y + go.y * u.x;
    if (!alt && Math.abs(aside) <= LET_GO && deep.now * perMm + along >= -LET_GO) {
      const want = deep.now + along / perMm;
      const stop = deep.stops.filter((s) => s.depth <= deep.max + 1e-9).sort((a, b) => Math.abs(a.depth - want) - Math.abs(b.depth - want))[0];
      return setDepth(d.base, Math.abs(stop.depth - want) * perMm < STICK ? stop.depth : want);
    }
  } else if (d.mode === 'face') {
    if (!d.fresh || (!alt && Math.hypot(d.gap.x + go.x, d.gap.y + go.y) <= LET_GO)) {
      const m = d.base.held!.mates[0];
      const next = slideOn(d.base, go, unit((find(d.base.pieces, m.to) as Plane).normal), cam);
      return (!d.fresh && !alt && second(next, cam)) || next;
    }
  } else if (d.mode === 'turn') {
    const { at, dir } = pivotOf(d.base)!;
    const c = cam.project(at);
    const up = dot(dir, cam.toward);
    const spot = cam.project(middle(d.base));
    const ang = (p: Pt) => Math.atan2(c.y - p.y, p.x - c.x);
    // 斜得厉害就看不出圈了，改成左右拖
    const by = Math.abs(up) > 0.2 && px(spot, c) > 12 ? Math.sign(up) * (ang({ x: spot.x + go.x, y: spot.y + go.y }) - ang(spot)) : go.x * 0.01;
    const next = turnBy(d.base, by);
    return (!alt && second(next, cam)) || next;
  } else if (d.mode === 'fixed') return d.base;

  // 没吸着：跟着鼠标走，靠近了就吸
  if (d.mode !== 'free') d.mode = 'free';
  const by = cam.span(dx, dy);
  const loose: Table = { ...d.start, held: null, pieces: d.start.pieces.map((p) => (d.group.includes(p.id) ? { ...p, pose: moved(p.pose, by) } : p)) };
  if (d.group.length > 1) return loose;
  const me = loose.pieces.find((p) => p.id === d.id)!;
  d.near = rank(me, d.targets, cam, d.allowed);
  const hit = alt ? null : pull(d.near);
  if (!hit) return loose;
  const before = d.start.held?.id === d.id ? d.start.held.before : d.start.pieces.find((p) => p.id === d.id)!.pose;
  const next = snapTo(loose, d.id, hit.mine, hit.target, d.allowed.includes(hit.target.key));
  Object.assign(d, { base: { ...next, held: { ...next.held!, before } }, from: { x: dx, y: dy }, fresh: true, mode: isRound(hit.mine) ? 'slide' : 'face', off: 0 });
  if (isRound(hit.mine)) {
    // 从旁边吸过去的那一段也算在「拉开多远」里
    const deep = depthNow(d.base)!;
    const { u } = onScreen(cam, deep.mouth, deep.inward);
    const m = hit.mine as Round;
    const [a, b] = [cam.project(deep.mouth), cam.project(m.ends[m.kind === 'shaft' ? 1 : 0].mouth)];
    d.off = Math.max(-SNAP, Math.min(SNAP, (b.x - a.x) * -u.y + (b.y - a.y) * u.x));
  } else {
    const [a, b] = [cam.project(hit.target.at), cam.project((hit.mine as Plane).point)];
    d.gap = { x: b.x - a.x, y: b.y - a.y };
  }
  return d.base;
}

const middle = (t: Table): Vec3 => {
  const p = t.pieces.find((x) => x.id === t.held!.id)!;
  const { min, max } = p.features.box;
  return placed(p.pose, min.map((v, i) => (v + max[i]) / 2) as Vec3);
};

/** 在面上挪：画面上走多少就在面里走多少；快要侧着看时只走看得出的那个方向 */
function slideOn(t: Table, go: Pt, n: Vec3, cam: Cam): Table {
  const a = unit(flat(Math.abs(n[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0], n));
  const b = cross(n, a);
  const o = cam.project([0, 0, 0]);
  const [pa, pb] = [a, b].map((v) => cam.project(v)).map((p) => ({ x: p.x - o.x, y: p.y - o.y }));
  const det = pa.x * pb.y - pb.x * pa.y;
  const full = 1 / len(cam.span(1, 0));
  let by: Vec3;
  if (Math.abs(det) > 0.1 * full * full) by = add(add([0, 0, 0], a, (go.x * pb.y - go.y * pb.x) / det), b, (go.y * pa.x - go.x * pa.y) / det);
  else by = flat(cam.span(go.x, go.y), n);
  return slideBy(t, by);
}
export const slideBy = (t: Table, by: Vec3): Table => {
  const id = t.held!.id;
  const rail = railOf(t);
  return setPose(t, id, moved(pieceOf(t, id).pose, rail ? scale(rail, dot(by, rail)) : by));
};
export function turnBy(t: Table, angle: number): Table {
  const { at, dir } = pivotOf(t)!;
  const id = t.held!.id;
  return setPose(t, id, spun(t.pieces.find((p) => p.id === id)!.pose, at, dir, angle));
}
