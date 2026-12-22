// 台上现在是什么样：每个件摆在哪，正在对哪一个，记了哪几步。每次改都给一份新的，撤销就是换回旧的那份。
import { type Mate, type Open, type OpenKind, type Piece, align, alignMore, find, onTable, openOf } from './mate';
import type { Vec3 } from '../model/types';
import { type Pose, cross, dot, len, unit } from './pose';
import type { Feature } from './features';
import type { Air } from './air';
import type { Book } from './package';
import type { Said } from './ask';

/** 吸上了、还没记成一步的那个件 */
export interface Held {
  id: string;
  /** 拖它以前摆在哪：松开就回到这里 */
  before: Pose;
  mates: Mate[];
  open: Open[];
  /** 从孔的另一头进 */
  far: boolean;
  /** 对的是认不准的地方，人指定的 */
  picked: boolean;
  /** 第二处对上以后还差多少毫米：两边的孔距不一样 */
  off: number;
}
export interface Step extends Omit<Held, 'before'> {
  n: number;
  /** 引擎还要知道、人说过的 */
  said?: Said;
  /** 贴着的那个面退开了多少 */
  air?: Air;
}
export interface Table {
  pieces: Piece[];
  held: Held | null;
  steps: Step[];
  /** 从装配包打开的：包里关于整套的 */
  book?: Book;
}

export const tableOf = (pieces: Piece[]): Table => ({ pieces, held: null, steps: [] });
export const pieceOf = (t: Table, id: string) => t.pieces.find((p) => p.id === id)!;
export const setPose = (t: Table, id: string, pose: Pose): Table => ({ ...t, pieces: t.pieces.map((p) => (p.id === id ? { ...p, pose } : p)) });
export const isOpen = (h: Pick<Held, 'open'>, k: OpenKind) => h.open.some((o) => o.kind === k && o.settled_by === null);
/** 还没定的有几样 */
export const openCount = (h: Pick<Held, 'open'>) => h.open.filter((o) => o.settled_by === null).length;
/** 哪几样是人摆的 */
export const byPerson = (h: Pick<Held, 'open'>) => h.open.filter((o) => o.settled_by === 'person').length;
/** 剩下能动的，绕着、沿着哪一处：对上过孔就是孔的轴线 */
export const fixedBy = (h: Held): Mate => h.mates.findLast((m) => m.kind === 'coaxial') ?? h.mates[0];

/** 面贴着、侧面也贴着时，只剩顺着两个面的交线能挪；不是这种就是 null */
export function railOf(t: Table): Vec3 | null {
  const ns = (t.held?.mates ?? []).flatMap((m) => {
    const f = m.kind === 'flush' ? find(t.pieces, m.to) : null;
    return f?.kind === 'plane' ? [unit(f.normal)] : [];
  });
  const line = ns.length > 1 ? cross(ns[0], ns[1]) : null;
  return line && len(line) > 1e-6 ? unit(line) : null;
}

/** 把 id 这个件的一处对到别处。插多深先停在孔口 */
export function snap(t: Table, id: string, mate: Mate, far: boolean, picked: boolean): Table {
  const me = pieceOf(t, id);
  const mine = me.features.features.find((f) => f.id === mate.mine);
  const other = find(t.pieces, mate.to);
  if (!mine || !other) return t;
  const before = t.held?.id === id ? t.held.before : me.pose;
  const held: Held = { id, before, mates: [mate], open: openOf(me.features, mine), far, picked, off: 0 };
  return { ...setPose(t, id, align(me.pose, mine, other, mate.flip, 0, far)), held };
}

/** 再对上一处；对不上就是 null */
export function snapMore(t: Table, mine: string, to: Mate['to'], picked = false): Table | null {
  const h = t.held;
  if (!h) return null;
  const me = pieceOf(t, h.id);
  const f = fixedBy(h);
  const pair = (m: string, o: Mate['to']): { mine: Feature; other: Feature } => ({ mine: me.features.features.find((x) => x.id === m)!, other: find(t.pieces, o)! });
  const [first, more] = [pair(f.mine, f.to), pair(mine, to)];
  const got = alignMore(me, first, h.open, more.mine, more.other, railOf(t));
  if (!got) return null;
  // 两根轴反着的照实写
  const m = onTable(got.pose, more.mine);
  const against = m.kind !== 'plane' && more.other.kind !== 'plane' && dot(m.axis.dir, more.other.axis.dir) < 0;
  const mate: Mate = { kind: more.mine.kind === 'plane' ? 'flush' : 'coaxial', mine, to, flip: against };
  return { ...setPose(t, h.id, got.pose), held: { ...h, mates: [...h.mates, mate], open: got.open, picked: h.picked || picked, off: Math.max(h.off, got.off) } };
}

/** 不对，松开：件回到拖它以前的地方 */
export const letGo = (t: Table): Table => (t.held ? { ...setPose(t, t.held.id, t.held.before), held: null } : t);

/** 记成一步。还没定的那几样，从这时起算人摆的 */
export function record(t: Table): Table {
  if (!t.held) return t;
  const { before: _, ...rest } = t.held;
  const step: Step = { ...rest, n: t.steps.length + 1, open: rest.open.map((o) => (o.settled_by === null ? { ...o, settled_by: 'person' } : o)) };
  return { ...t, held: null, steps: [...t.steps, step] };
}
/** 改这一步里人说的 */
export const say = (t: Table, n: number, said: Said): Table => ({ ...t, steps: t.steps.map((s) => (s.n === n ? { ...s, said: { ...s.said, ...said } } : s)) });
export const stepOf = (t: Table, id: string) => t.steps.find((s) => s.id === id);

/** 记过步的件连在一起，要挪一起挪 */
export function groupOf(t: Table, id: string): string[] {
  const seen = [id];
  for (const at of seen) {
    for (const s of t.steps) {
      const all = [s.id, ...s.mates.map((m) => m.to.instance)];
      if (all.includes(at)) for (const x of all) if (!seen.includes(x)) seen.push(x);
    }
  }
  return seen;
}

/** 撤销、重做 */
export interface History<T = Table> {
  past: T[];
  now: T;
  next: T[];
}
export const start = <T>(now: T): History<T> => ({ past: [], now, next: [] });
export const commit = <T>(h: History<T>, now: T): History<T> => (now === h.now ? h : { past: [...h.past, h.now], now, next: [] });
export const undo = <T>(h: History<T>): History<T> => (h.past.length ? { past: h.past.slice(0, -1), now: h.past.at(-1)!, next: [h.now, ...h.next] } : h);
export const redo = <T>(h: History<T>): History<T> => (h.next.length ? { past: [...h.past, h.now], now: h.next[0], next: h.next.slice(1) } : h);
/** 新放进来的件：以前、以后的每一张台面上都有，撤销不会把它们带走 */
export function arrive(h: History, pieces: Piece[]): History {
  const add = (t: Table): Table => ({ ...t, pieces: [...t.pieces, ...pieces] });
  return { past: h.past.map(add), now: add(h.now), next: h.next.map(add) };
}
/** 没装上的件才拿得走，能撤销 */
export const canTake = (t: Table, id: string) => t.held?.id !== id && !t.held?.mates.some((m) => m.to.instance === id) && groupOf(t, id).length === 1;
export const takeAway = (t: Table, id: string): Table => (canTake(t, id) ? { ...t, pieces: t.pieces.filter((p) => p.id !== id) } : t);
