// 关节转到几度、动作放到第几秒，每个件在哪。写法和算法照 docs/motion-format.md；和引擎差不超过 1e-9，tests/motion.test.ts 守着。
// 这里只管摆，不下任何结论。
import type { Pose, Vec3 } from '../model/types';
import { HERE, add, cross, dot, scale, sub, unit } from '../assemble/pose';

export interface Joint {
  id: string;
  label?: string;
  axis: { point: Vec3; dir: Vec3 };
  base: string;
  moves: string[];
  drawn?: number;
  limits?: [number, number];
  servo?: string;
  follows?: { joint: string; ratio: number };
  from?: Partial<Record<'axis' | 'moves' | 'limits', 'person' | 'guess'>>;
}
/** 关节 → 几度 */
export type Angles = Record<string, number>;
export interface Row {
  to: string | Angles;
  seconds?: number;
  speed?: number;
  hold?: number;
}
export interface Motion {
  schema: 'pac.motion/1';
  name: string;
  start?: string | Angles;
  rows: Row[];
  /** 手上拿的：几克（可以带来源和范围）、拿在哪个件上、重心在哪（按画的样子） */
  load?: { grams: unknown; on?: string; at?: Vec3; [k: string]: unknown };
}

/** 人能动的：自己不跟着别人转的 */
export const driven = (js: Joint[]) => js.filter((j) => !j.follows);
export const nameOf = (j: Pick<Joint, 'id' | 'label'>) => j.label || j.id;

/** 每个关节几度：没写的停在画的样子，跟着转的算出来 */
export function anglesOf(js: Joint[], pose: Angles): Angles {
  const drawn = (id: string) => js.find((j) => j.id === id)?.drawn ?? 0;
  return Object.fromEntries(js.map((j) => {
    const lead = j.follows?.joint;
    return [j.id, lead === undefined ? pose[j.id] ?? drawn(j.id) : drawn(j.id) + j.follows!.ratio * ((pose[lead] ?? drawn(lead)) - drawn(lead))];
  }));
}

/** 绕过 at、朝 dir 的轴转 deg 度 */
function turn({ point, dir }: Joint['axis'], deg: number): Pose {
  const n = unit(dir);
  const [c, s] = [Math.cos((deg * Math.PI) / 180), Math.sin((deg * Math.PI) / 180)];
  const rot = (v: Vec3): Vec3 => add(add(scale(v, c), cross(n, v), s), n, dot(n, v) * (1 - c));
  const [x, y, z, t] = [rot([1, 0, 0]), rot([0, 1, 0]), rot([0, 0, 1]), sub(point, rot(point))];
  return [x[0], y[0], z[0], t[0], x[1], y[1], z[1], t[1], x[2], y[2], z[2], t[2]];
}
/** 先做 b 再做 a */
export const times = (a: Pose, b: Pose): Pose => {
  const at = (r: number, c: number) => a[r * 4] * b[c] + a[r * 4 + 1] * b[4 + c] + a[r * 4 + 2] * b[8 + c] + (c === 3 ? a[r * 4 + 3] : 0);
  return [0, 1, 2].flatMap((r) => [0, 1, 2, 3].map((c) => at(r, c))) as unknown as Pose;
};

/** 每个关节带着的那一节在哪：从底座往外，一路上的变换依次乘起来 */
export function linksOf(js: Joint[], angles: Angles): Map<string, Pose> {
  const held = new Map(js.flatMap((j) => j.moves.map((p) => [p, j])));
  const done = new Map<string, Pose>();
  const link = (j: Joint): Pose => {
    const known = done.get(j.id);
    if (known) return known;
    const own = turn(j.axis, angles[j.id] - (j.drawn ?? 0));
    const base = held.get(j.base);
    const m = base ? times(link(base), own) : own;
    done.set(j.id, m);
    return m;
  };
  js.forEach(link);
  return done;
}
/** 每个件在哪；哪个关节都没写的不动 */
export function posesOf(js: Joint[], angles: Angles): (part: string) => Pose {
  const links = linksOf(js, angles);
  const held = new Map(js.flatMap((j) => j.moves.map((p) => [p, links.get(j.id)!])));
  return (part) => held.get(part) ?? HERE;
}

/** 一行从第几秒到第几秒，两头各几度。只有人能动的关节 */
export interface Leg {
  from: Angles;
  to: Angles;
  /** 开始走、走到、停完 */
  t0: number;
  t1: number;
  t2: number;
}
export function legsOf(js: Joint[], poses: Record<string, Angles>, m: Pick<Motion, 'start' | 'rows'>): Leg[] {
  const own = driven(js);
  const full = (p: string | Angles | undefined, was: Angles): Angles => ({ ...was, ...(typeof p === 'string' ? poses[p] : p) });
  const drawn: Angles = Object.fromEntries(own.map((j) => [j.id, j.drawn ?? 0]));
  let at = full(m.start, drawn);
  let t = 0;
  return m.rows.map((r) => {
    // 没写的关节停在原处，写姿势名的也一样
    const to = full(r.to, at);
    const far = Math.max(0, ...own.map((j) => Math.abs(to[j.id] - at[j.id])));
    const [t0, t1] = [t, t + (r.seconds ?? (r.speed ? far / r.speed : 0))];
    const leg = { from: at, to, t0, t1, t2: t1 + (r.hold ?? 0) };
    [at, t] = [to, leg.t2];
    return leg;
  });
}
export const secondsOf = (legs: Leg[]) => legs.at(-1)?.t2 ?? 0;
/** 第 t 秒走在哪一行 */
export const legAt = (legs: Leg[], t: number) => legs.find((l) => t < l.t2) ?? legs.at(-1);
/** 第 t 秒各几度：同时出发、同时到，各自匀速 */
export function angleAt(legs: Leg[], t: number): Angles {
  const l = legAt(legs, t);
  if (!l) return {};
  const k = l.t1 > l.t0 ? Math.min(1, Math.max(0, (t - l.t0) / (l.t1 - l.t0))) : 1;
  return Object.fromEntries(Object.keys(l.to).map((id) => [id, l.from[id] + (l.to[id] - l.from[id]) * k]));
}
