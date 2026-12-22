// 零件一开始怎么摆：最大的在中间当底座，别的在画面上往两边排开，不重叠。朝向照文件里的，不转。
import { AZ, EL } from '../model/cut';
import type { Vec3 } from '../model/types';
import { type Features, isRound } from './features';
import { type Piece, fits, openOf } from './mate';
import { HERE, add, dot, moved, placed, scale, sub } from './pose';

const GAP = 7;
const [a, e] = [(AZ * Math.PI) / 180, (EL * Math.PI) / 180];
/** 画面的右、上、朝着人 */
const RIGHT: Vec3 = [-Math.sin(a), Math.cos(a), 0];
const NEAR: Vec3 = [Math.cos(e) * Math.cos(a), Math.cos(e) * Math.sin(a), Math.sin(e)];
const UP: Vec3 = [NEAR[1] * RIGHT[2] - NEAR[2] * RIGHT[1], NEAR[2] * RIGHT[0] - NEAR[0] * RIGHT[2], NEAR[0] * RIGHT[1] - NEAR[1] * RIGHT[0]];

const sizeOf = ({ box: { min, max } }: Features) => Math.hypot(...sub(max, min));
const seen = ({ box: { min, max } }: Features) => {
  const c = scale(add(min, max), 0.5);
  const half = scale(sub(max, min), 0.5);
  const wide = (v: Vec3) => 2 * (Math.abs(v[0]) * half[0] + Math.abs(v[1]) * half[1] + Math.abs(v[2]) * half[2]);
  return { c, w: wide(RIGHT), h: wide(UP) };
};

/** 台上的几个件一共占多大地方：画面上的横、竖，和离人多远 */
function taken(pieces: Piece[]) {
  const all = pieces.flatMap(({ pose, features: { box: { min, max } } }) =>
    [0, 1, 2, 3, 4, 5, 6, 7].map((i) => placed(pose, [i & 1 ? max[0] : min[0], i & 2 ? max[1] : min[1], i & 4 ? max[2] : min[2]])));
  const span = (v: Vec3) => {
    const d = all.map((p) => dot(p, v));
    return [Math.min(...d), Math.max(...d)];
  };
  const [x, y, z] = [span(RIGHT), span(UP), span(NEAR)];
  const mid = (s: number[]) => (s[0] + s[1]) / 2;
  return { c: add(add(scale(RIGHT, mid(x)), UP, mid(y)), NEAR, mid(z)), w: x[1] - x[0], h: y[1] - y[0] };
}

/** first 摆在底座右手边第一个。on：已经在台上的，新来的排在它们外面 */
export function spread(parts: { id: string; features: Features }[], first?: string, on: Piece[] = []): Piece[] {
  if (on.length) return around(parts, taken(on), first);
  const base = parts.reduce((x, y) => (sizeOf(y.features) > sizeOf(x.features) ? y : x));
  return around(parts, seen(base.features), first, base.id);
}
function around(parts: { id: string; features: Features }[], mid: { c: Vec3; w: number; h: number }, first?: string, base?: string): Piece[] {
  const rest = parts.filter((p) => p.id !== base).sort((x, y) => Number(y.id === first) - Number(x.id === first) || seen(y.features).h - seen(x.features).h);
  // 比底座高一截：多摞几个，整台就窄，件在画面上就大
  const room = Math.max(mid.h * 1.8, ...rest.map((p) => seen(p.features).h));
  /** 一边一边地排，一列放不下另起一列 */
  const sides = [1, -1].map((to) => ({ to, edge: mid.w / 2 + GAP, w: 0, used: Infinity }));
  const spots = new Map(base ? [[base, { x: 0, y: 0 }]] : []);
  for (const p of rest) {
    const { w, h } = seen(p.features);
    let s = p.id === first ? sides[0] : (sides.find((q) => q.used + h <= room) ?? sides.reduce((x, y) => (y.edge + y.w < x.edge + x.w ? y : x)));
    if (s.used + h > room) Object.assign(s, { edge: s.edge + (s.w ? s.w + GAP : 0), w: 0, used: 0 });
    // 一列里件宽不一样时靠里对齐
    spots.set(p.id, { x: s.to * (s.edge + w / 2), y: room / 2 - s.used - h / 2 });
    s.w = Math.max(s.w, w);
    s.used += h + GAP;
  }
  return parts.map((p) => {
    const { x, y } = spots.get(p.id)!;
    const want = add(add(mid.c, RIGHT, x), UP, y);
    return { id: p.id, features: p.features, pose: moved(HERE, sub(want, seen(p.features).c)) };
  });
}

/** 画面上的一块：左、上、右、下 */
export type Frame = [number, number, number, number];
/** 正好挨着的，不因为小数最后一位算压着 */
const EVEN = 1e-6;
/** 这么大的件放得进露出来的哪一处：不压着别的，离画面中间最近的。放不下是 null。单位都是像素 */
export function roomFor([w, h]: [number, number], [left, top, right, bottom]: Frame, busy: Frame[], gap = 16): [number, number] | null {
  const [cx, cy] = [(left + right) / 2, (top + bottom) / 2];
  let best: [number, number] | null = null;
  let near = Infinity;
  // 离中间最近的空处，要么正对着中间，要么紧挨着哪个件或者边：只试这些，窄缝也不漏
  const tries = (mid: number, half: number, lo: number, hi: number, sides: number[][]) =>
    [mid, lo + half + gap, hi - half - gap, ...sides.flatMap(([a, b]) => [a - gap - half, b + gap + half])].filter((v) => v - half - gap >= lo - EVEN && v + half + gap <= hi + EVEN);
  for (const x of tries(cx, w / 2, left, right, busy.map((b) => [b[0], b[2]]))) {
    for (const y of tries(cy, h / 2, top, bottom, busy.map((b) => [b[1], b[3]]))) {
      const far = Math.hypot(x - cx, y - cy);
      if (far < near && busy.every((b) => x + w / 2 + gap <= b[0] + EVEN || x - w / 2 - gap >= b[2] - EVEN || y + h / 2 + gap <= b[1] + EVEN || y - h / 2 - gap >= b[3] - EVEN)) [best, near] = [[x, y], far];
    }
  }
  return best;
}

/**
 * 先拖哪个试手：身上有轴、对得上底座某个孔的件里，吸上以后要人定的最少的，再挑最小的。
 * 都没有轴就是 null，引导退回泛泛的那句话
 */
export function firstTry(parts: { id: string; features: Features }[]): { id: string; base: string } | null {
  const base = parts.reduce((x, y) => (sizeOf(y.features) > sizeOf(x.features) ? y : x));
  const holes = base.features.features.filter((f) => f.kind === 'hole' && f.certain);
  const rank = parts
    .filter((p) => p !== base)
    .flatMap((p) => {
      const shafts = p.features.features.filter((f) => isRound(f) && f.kind === 'shaft' && f.certain && holes.some((h) => fits(f, h)));
      return shafts.length ? [{ id: p.id, open: Math.min(...shafts.map((f) => openOf(p.features, f).filter((o) => !o.settled_by).length)), size: sizeOf(p.features) }] : [];
    })
    .sort((x, y) => x.open - y.open || x.size - y.size);
  return rank.length ? { id: rank[0].id, base: base.id } : null;
}

/** 画面方向上的一维投影，测重叠用 */
export const onScreenBox = (p: Piece) => {
  const { c, w, h } = seen(p.features);
  const at = add(c, [p.pose[3], p.pose[7], p.pose[11]]);
  return { x: dot(at, RIGHT), y: dot(at, UP), w, h };
};
export const EYE = { RIGHT, UP, NEAR };
