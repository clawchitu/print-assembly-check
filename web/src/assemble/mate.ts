// 把一个件的一处对到别的件的一处上：算出摆在哪，还有哪几样没定。只做算术，不认识画面。
import type { Vec3 } from '../model/types';
import type { Feature, Features, Plane, Round } from './features';
import { featureOf, isRound } from './features';
import { type Pose, add, angleTo, cross, dot, facing, flat, len, moved, placed, scale, spun, sub, turned, unit } from './pose';

/** 台上的一个件 */
export interface Piece {
  id: string;
  features: Features;
  pose: Pose;
}
export interface Mate {
  kind: 'coaxial' | 'flush';
  /** 正在摆的件上的哪一处 */
  mine: string;
  to: { instance: string; feature: string };
  /** 两根轴反着：人翻了个头，或者从孔的另一头进 */
  flip: boolean;
}
export type OpenKind = 'slide' | 'turn' | 'flip' | 'slide_on';
export interface Open {
  kind: OpenKind;
  settled_by: null | 'mate' | 'person' | 'same_shape';
}

/** 特征在台上的样子 */
export function onTable<F extends Feature>(p: Pose, f: F): F {
  if (f.kind === 'plane') return { ...f, point: placed(p, f.point), normal: turned(p, f.normal) };
  const r = f as Round;
  return { ...f, axis: { point: placed(p, r.axis.point), dir: turned(p, r.axis.dir) }, ends: r.ends.map((e) => ({ ...e, at: placed(p, e.at), mouth: placed(p, e.mouth) })) } as unknown as F;
}

/** 轴比孔粗这么多以上的，差得离谱，不当候选 */
const TOO_THICK = 0.5;
/** 两处能不能对：轴对孔，面对面 */
export function fits(a: Feature, b: Feature): boolean {
  if (!isRound(a) || !isRound(b)) return !isRound(a) && !isRound(b);
  if (a.kind === b.kind) return false;
  const [shaft, hole] = a.kind === 'shaft' ? [a, b] : [b, a];
  return shaft.drawn_diameter - hole.drawn_diameter < TOO_THICK;
}

/** 轴比孔粗多少；不粗就是 0 */
export function thicker(a: Feature, b: Feature): number {
  if (!isRound(a) || !isRound(b)) return 0;
  const [shaft, hole] = a.kind === 'shaft' ? [a, b] : [b, a];
  return Math.max(0, shaft.drawn_diameter - hole.drawn_diameter);
}

interface Pair {
  shaft: Round;
  hole: Round;
  /** 正在摆的是轴还是孔 */
  mine: 'shaft' | 'hole';
}
const pairOf = (mine: Round, other: Round): Pair => (mine.kind === 'shaft' ? { shaft: mine, hole: other, mine: 'shaft' } : { shaft: other, hole: mine, mine: 'hole' });

/** 轴的哪一头先进、从孔的哪一头进。两根 dir 同向：尖那头从开口进；反着时，两头都行的件自己不翻、从孔的另一头进 */
function lead({ shaft, hole }: Pair, flip: boolean, far: boolean): { tip: 0 | 1; into: 0 | 1 } {
  if (!flip) return far && hole.either_way && shaft.either_way ? { tip: 0, into: 1 } : { tip: 1, into: 0 };
  return far && hole.either_way ? { tip: 1, into: 1 } : { tip: 0, into: 0 };
}

export interface Stop {
  /** 尖过了孔口多深，毫米 */
  depth: number;
  kind: 'tip_at_mouth' | 'top_flush' | 'shoulder' | 'tip_at_bottom';
}
/** 一根轴线上的一段：离量的起点多远开始、多粗 */
interface Seg {
  from: number;
  to: number;
  d: number;
  near: Round['ends'][0]['kind'];
  far: Round['ends'][0]['kind'];
}
/** 件上和 r 同一根轴线、同一种（都是孔或都是轴）的各段。从 r 的 start 那头往另一头量 */
function along(f: Features, r: Round, start: 0 | 1): { own: Seg; all: Seg[] } {
  const own = featureOf(f, r.id) as Round;
  const o = own.ends[start].mouth;
  const dir = unit(sub(own.ends[1 - start].at, own.ends[start].at));
  const seg = (x: Round): Seg => {
    const [a, b] = x.ends.map((e) => ({ kind: e.kind, z: dot(sub(e.kind === 'open' ? e.mouth : e.at, o), dir) })).sort((p, q) => p.z - q.z);
    return { from: a.z, to: b.z, d: x.drawn_diameter, near: a.kind, far: b.kind };
  };
  const all = f.features.filter((x): x is Round => isRound(x) && x.kind === own.kind && x.line === own.line);
  return { own: seg(own), all: all.map((x) => seg(x)) };
}
type On = { mine: Features; other: Features };
function linesOf(mine: Round, other: Round, flip: boolean, far: boolean, on: On) {
  const p = pairOf(mine, other);
  const { tip, into } = lead(p, flip, far);
  const [sf, hf] = p.mine === 'shaft' ? [on.mine, on.other] : [on.other, on.mine];
  return { p, tip, shaft: along(sf, p.shaft, tip), hole: along(hf, p.hole, into) };
}
/** 没有东西挡时最深到哪：整根轴从最里面那段孔穿出去为止 */
export function throughOf(mine: Round, other: Round, flip: boolean, far: boolean, on: On): number {
  const { shaft, hole } = linesOf(mine, other, flip, far, on);
  return Math.max(...shaft.all.map((x) => x.to)) + Math.max(...hole.all.map((x) => x.to));
}
const TOUCH = 0.01;
/**
 * 插多深能停的几处。整根轴线上各段的粗细都看：轴上哪一段先碰到孔里进不去的地方，就停在哪。通孔没有「到底」。
 * 比孔粗一点还硬要对上的（紧配合），别处一样紧的孔也当进得去
 */
export function stopsOf(mine: Round, other: Round, flip: boolean, far: boolean, on: On): Stop[] {
  const { p, tip, shaft, hole } = linesOf(mine, other, flip, far, on);
  const out: Stop[] = [{ depth: 0, kind: 'tip_at_mouth' }];
  const back = p.shaft.ends[1 - tip];
  if (back.kind === 'open') out.push({ depth: len(sub(p.shaft.ends[tip].mouth, back.mouth)), kind: 'top_flush' });

  const segs = shaft.all.map((x) => ({ from: x.from, to: x.to, d: x.d }));
  // 肩膀那边量不出是多粗的（不是圆的）：当它进不去孔，多长也不知道。
  // 台阶根部有圆角时两段接不上，中间空一小截：后面那段更粗、这一头又是敞着的，肩膀就是它
  for (const s of shaft.all) {
    if (s.far !== 'shoulder') continue;
    const next = shaft.all.filter((x) => x.from > s.to - TOUCH).sort((a, b) => a.from - b.from)[0];
    if (!(next && next.d > s.d && (next.near === 'open' || next.from - s.to < TOUCH))) segs.push({ from: s.to, to: Infinity, d: Infinity });
  }
  // 每段孔的口，和没有再往里的底
  const walls = hole.all.flatMap((h) => {
    const shut = h.far === 'bottom' || (h.far === 'narrows' && !hole.all.some((x) => Math.abs(x.from - h.to) < TOUCH && x.d < h.d));
    return [{ at: h.from, to: h.to, d: h.d }, ...(shut ? [{ at: h.to, to: h.to, d: 0 }] : [])];
  });
  const tight = Math.max(0, p.shaft.drawn_diameter - p.hole.drawn_diameter) + 1e-6;
  const hits = segs.flatMap((s) =>
    walls
      // 尖在孔口时，这一段已经整个过了外面那层的，就挡不着它了
      .filter((w) => s.d > w.d + tight && !(w.at < -TOUCH && (s.from <= TOUCH || -s.to > w.to - TOUCH)))
      .map((w): Stop => ({ depth: Math.max(0, w.at + s.from), kind: s.from > TOUCH ? 'shoulder' : 'tip_at_bottom' })));
  if (hits.length) out.push(hits.reduce((a, b) => (b.depth < a.depth ? b : a)));
  return out.sort((a, b) => a.depth - b.depth);
}

/** 吸上一处以后摆在哪。depth 只对轴和孔有用。转多少、在面上挪到哪都照原来的，转得最少 */
export function align(pose: Pose, mine: Feature, other: Feature, flip = false, depth = 0, far = false): Pose {
  if (isRound(mine) && isRound(other)) {
    const m = onTable(pose, mine);
    const want: Vec3 = flip ? [-other.axis.dir[0], -other.axis.dir[1], -other.axis.dir[2]] : other.axis.dir;
    const next = facing(pose, m.axis.dir, want, m.axis.point);
    const p = pairOf(onTable(next, mine), other);
    const { tip, into } = lead(p, flip, far);
    const inward = unit(sub(p.hole.ends[1 - into].at, p.hole.ends[into].at));
    // 尖该在的地方减尖现在在的地方；动的是孔的话反过来
    const by = sub(add(p.hole.ends[into].mouth, inward, depth), p.shaft.ends[tip].mouth);
    return moved(next, p.mine === 'shaft' ? by : [-by[0], -by[1], -by[2]]);
  }
  const [a, b] = [mine as Plane, other as Plane];
  const m = onTable(pose, a);
  const next = facing(pose, m.normal, [-b.normal[0], -b.normal[1], -b.normal[2]], m.point);
  const now = onTable(next, a);
  const n = unit(b.normal);
  return moved(next, [n[0], n[1], n[2]].map((x) => x * dot(sub(b.point, now.point), n)) as Vec3);
}

/** 现在插了多深 */
export function depthOf(pose: Pose, mine: Round, other: Round, flip: boolean, far = false): number {
  const p = pairOf(onTable(pose, mine), other);
  const { tip, into } = lead(p, flip, far);
  return dot(sub(p.shaft.ends[tip].mouth, p.hole.ends[into].mouth), unit(sub(p.hole.ends[1 - into].at, p.hole.ends[into].at)));
}

const SAME = 1e-6;
/** 再对一处时，差得比这多就是对不上，不硬凑 */
const OFF = 0.5;
/** 销这样的件：整根怎么转都一样，两头也一样 */
const bothEndsSame = (f: Features, r: Round) => {
  const line = f.lines.find((l) => l.id === r.line);
  const [a, b] = r.ends;
  return !!line?.turned_part && line.features.length === 1 && a.kind === b.kind && Math.abs((a.chamfer?.depth ?? 0) - (b.chamfer?.depth ?? 0)) < SAME && Math.abs((a.chamfer?.diameter ?? 0) - (b.chamfer?.diameter ?? 0)) < SAME;
};

/** 吸上第一处以后还有哪几样没定 */
export function openOf(features: Features, mine: Feature): Open[] {
  if (!isRound(mine)) return [{ kind: 'slide_on', settled_by: null }, { kind: 'turn', settled_by: null }];
  const same = features.lines.find((l) => l.id === mine.line)?.turned_part;
  return [
    { kind: 'slide', settled_by: null },
    { kind: 'turn', settled_by: same ? 'same_shape' : null },
    ...(mine.either_way ? [{ kind: 'flip', settled_by: bothEndsSame(features, mine) ? 'same_shape' : null } as Open] : []),
  ];
}

export interface Solved {
  pose: Pose;
  open: Open[];
  /** 再对上的那一处差多少毫米；两边的孔距不一样时就对不准，要写给人看 */
  off: number;
}
const settle = (open: Open[], ...kinds: OpenKind[]) => open.map((o) => (kinds.includes(o.kind) && o.settled_by !== 'same_shape' ? { ...o, settled_by: 'mate' as const } : o));
const pending = (open: Open[], k: OpenKind) => open.some((o) => o.kind === k && (o.settled_by === null || o.settled_by === 'person'));

/**
 * 已经吸上 first，再对一处。只动还没定的那几样，不碰已经定的。对不上（方向不平行、那一样早就定了）返回 null。
 * rail：面贴面、侧面也贴着时，只剩顺着这个方向能挪
 */
export function alignMore(piece: Piece, first: { mine: Feature; other: Feature }, open: Open[], mine: Feature, other: Feature, rail: Vec3 | null = null): Solved | null {
  const along = isRound(first.other) ? unit(first.other.axis.dir) : unit(first.other.normal);
  const [f, m] = [onTable(piece.pose, first.mine), onTable(piece.pose, mine)];
  const at = isRound(f) ? f.axis.point : f.point;
  const parallel = (a: Vec3, b: Vec3) => len(cross(unit(a), unit(b))) < 1e-6;

  if (isRound(m) && isRound(other)) {
    // 轴和轴不能插在一起；孔对孔可以：等着同一根销穿过去
    if (m.kind === other.kind ? m.kind === 'shaft' : !fits(m, other)) return null;
    if (!parallel(m.axis.dir, along) || !parallel(other.axis.dir, along)) return null;
    // 面贴着再对一个孔：在面上挪过去，还能绕着这个孔转
    if (pending(open, 'slide_on')) {
      const by = flat(sub(other.axis.point, m.axis.point), along);
      const go = rail ? scale(rail, dot(by, rail)) : by;
      const off = len(sub(by, go));
      return off < OFF ? { pose: moved(piece.pose, go), open: settle(open, 'slide_on'), off } : null;
    }
    if (!pending(open, 'turn')) return null;
    // 轴线定了再对一个孔：绕着第一根轴转过去
    const [from, to] = [flat(sub(m.axis.point, at), along), flat(sub(other.axis.point, at), along)];
    if (len(from) < SAME || len(to) < SAME) return null;
    const off = Math.abs(len(from) - len(to));
    return off < OFF ? { pose: spun(piece.pose, at, along, angleTo(from, to, along)), open: settle(open, 'turn'), off } : null;
  }
  if (isRound(m) || isRound(other)) return null;
  if (!parallel(m.normal, along) || !parallel(other.normal, along)) {
    // 侧面已经贴着一个了，再贴一个：顺着那条线推过去
    if (rail && pending(open, 'slide_on')) {
      const n = unit(other.normal);
      if (!parallel(m.normal, n) || dot(m.normal, n) > 0 || Math.abs(dot(n, rail)) < SAME) return null;
      return { pose: moved(piece.pose, scale(rail, dot(sub(other.point, m.point), n) / dot(n, rail))), open: settle(open, 'slide_on'), off: 0 };
    }
    // 侧面贴侧面：转到平行，再推过去。只剩顺着两个面的交线能挪
    if (!pending(open, 'turn') || !pending(open, 'slide_on')) return null;
    const [a, b] = [flat(m.normal, along), flat(other.normal, along)];
    if (Math.abs(dot(unit(m.normal), along)) > SAME || Math.abs(dot(unit(other.normal), along)) > SAME) return null;
    const pose = spun(piece.pose, at, along, angleTo(a, [-b[0], -b[1], -b[2]], along));
    const n = unit(other.normal);
    const gap = dot(sub(other.point, onTable(pose, mine as Plane).point), n);
    return { pose: moved(pose, [n[0] * gap, n[1] * gap, n[2] * gap]), open: settle(open, 'turn'), off: 0 };
  }
  // 台肩的面抵住孔口的面：定插多深
  if (!pending(open, 'slide') || dot(m.normal, other.normal) > 0) return null;
  const gap = dot(sub(other.point, m.point), along);
  return { pose: moved(piece.pose, [along[0] * gap, along[1] * gap, along[2] * gap]), open: settle(open, 'slide'), off: 0 };
}

export const find = (pieces: Piece[], at: { instance: string; feature: string }): Feature | null => {
  const p = pieces.find((x) => x.id === at.instance);
  const f = p && featureOf(p.features, at.feature);
  return p && f ? onTable(p.pose, f) : null;
};

/** 和这一处同一根轴线上的别的孔（别的件上的也算），由近到远：销插到底会穿过它们 */
export function sameLine(pieces: Piece[], hole: Round, skip: { instance: string; feature: string }[]): { instance: string; feature: Round }[] {
  const d = unit(hole.axis.dir);
  return pieces
    .flatMap((p) => p.features.features.flatMap((f) => (isRound(f) && f.kind === 'hole' && !skip.some((s) => s.instance === p.id && s.feature === f.id) ? [{ instance: p.id, feature: onTable(p.pose, f) }] : [])))
    .filter(({ feature: f }) => len(cross(d, unit(f.axis.dir))) < 1e-6 && len(flat(sub(f.axis.point, hole.axis.point), d)) < 0.01)
    .sort((a, b) => Math.abs(dot(sub(a.feature.axis.point, hole.axis.point), d)) - Math.abs(dot(sub(b.feature.axis.point, hole.axis.point), d)));
}
