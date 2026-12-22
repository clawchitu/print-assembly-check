// 面对着面、不贴死：留多少空。页面只会贴平，设计里常留一点；贴死了撞、留一点不撞，是摆法的事，不是零件装不上。
import { type Checked, ServiceError } from './service';
import { type Asked, actionOf, lotOf } from './ask';
import { type Mate, find } from './mate';
import { cross, dot, len, moved, scale, unit } from './pose';
import { type Step, type Table, pieceOf, setPose } from './table';
import type { Vec3 } from '../model/types';

export interface Air {
  mm: number;
  by: 'guess' | 'person';
  /** 离开的是哪个面 */
  at: Mate['to'];
  /** 猜的：为了哪一步不撞 */
  for?: number;
}
/** 试这几种，从小的试起 */
export const TRY = [0.1, 0.2, 0.3, 0.4, 0.5];
export const MOST = 5;

/** 从哪个面上退开、往哪边（台上的方向）。退开会把别处对好的弄歪，就不能退；已经留了空的只认原来那个面，不换到别的面上 */
export function airOf(t: Table, s: Step): { at: Mate['to']; out: Vec3 } | null {
  if (actionOf(t, s) !== 'place') return null;
  const lines = t.steps.flatMap((q) => q.mates.filter((m) => q.id === s.id || m.to.instance === s.id).map((m) => ({ q, m })));
  const way = ({ m }: (typeof lines)[number]) => {
    const f = find(t.pieces, m.to);
    return f && unit(f.kind === 'plane' ? f.normal : f.axis.dir);
  };
  for (const one of lines) {
    if (one.q.id !== s.id || one.m.kind !== 'flush') continue;
    if (s.air?.mm && !(s.air.at.instance === one.m.to.instance && s.air.at.feature === one.m.to.feature)) continue;
    const out = way(one);
    // 孔轴顺着退的方向，别的面和它垂直：退开以后都还对着
    const kept = out && lines.every((x) => {
      const d = x === one ? null : way(x);
      return x === one || (d && (x.m.kind === 'flush' ? Math.abs(dot(d, out)) < 1e-6 : len(cross(d, out)) < 1e-6));
    });
    if (out && kept) return { at: one.m.to, out };
  }
  return null;
}
/** 第 n 步留这么多空；退不了就是 null */
export function withAir(t: Table, n: number, air: Omit<Air, 'at'>): Table | null {
  const s = t.steps.find((x) => x.n === n);
  const way = s && airOf(t, s);
  if (!s || !way) return null;
  const mm = Math.min(MOST, Math.max(0, Math.round(air.mm * 100) / 100));
  const next = setPose(t, s.id, moved(pieceOf(t, s.id).pose, scale(way.out, mm - (s.air?.mm ?? 0))));
  return { ...next, steps: next.steps.map((x) => (x.n === n ? { ...x, air: { ...air, mm, at: way.at } } : x)) };
}
/** 到第 n 步为止，留的空里有几处是猜的，写法和引擎的一样 */
export const airGuesses = (t: Table, n: number) => lotOf(t, n).steps.filter((s) => s.n <= n && s.air?.by === 'guess').map((s) => `steps.${s.n}.air`);

/** 扶着件压的步，报告里拆成 3a、3b，plan_step 才是这一步的号 */
const mineIn = (got: Checked) => got.report?.items.filter((x) => (x.plan_step ?? x.step) === got.step) ?? [];
const homeOf = (got: Checked) => mineIn(got).find((x) => x.id.endsWith('.final_clear'));
/** 到位后重叠，或者路上过不去 */
export const blocked = (got: Checked) => mineIn(got).some((x) => /\.(final_clear|path)$/.test(x.id) && x.status === 'fail');
/** 到位后和哪几个件重叠；没有就是空的 */
export function clashOf(got: Checked): string[] {
  const i = homeOf(got);
  return ((i?.status === 'fail' && i.details?.overlaps || []) as { part?: string }[]).flatMap((o) => o.part ?? []);
}
/** 可以退的几步：撞到的那个件的，和它自己的。人定过的不动 */
export function airSteps(t: Table, n: number, clash: string[]): Step[] {
  const lot = lotOf(t, n).steps.filter((s) => s.n <= n);
  return [...lot.filter((s) => s.n < n && clash.includes(s.id)), ...lot.filter((s) => s.n === n)].filter((s) => s.air?.by !== 'person' && airOf(t, s));
}

export interface Found {
  step: number;
  mm: number;
}
/** 试到第几种、共几种、这一种留多少 */
export interface Trying {
  no: number;
  of: number;
  mm: number;
  /** 正在查第几步 */
  step: number;
  /** 那一步的件。试的时候人可能把那一步撤了，或者换了别的 */
  id: string;
}
/** 一种一种试，头一个不撞的就是它。退的是前面那步时，那一步自己也不能撞上别的；它后面本来放得进去的那几步，也不能因为退开变得放不进 */
export async function findAir(t: Table, n: number, clash: string[], ask: (t: Table, n: number) => Asked, check: (a: Asked) => Promise<Checked>, tell: (x: Trying) => void = () => {}): Promise<Found | null> {
  const steps = airSteps(t, n, clash);
  let no = 0;
  // 放得进去、引擎也没退回来。连不上的照旧停下
  const fine = async (table: Table, k: number) => {
    try {
      return !blocked(await check(ask(table, k)));
    } catch (e) {
      if (e instanceof ServiceError && e.kind === 'refused') return false;
      throw e;
    }
  };
  for (const mm of TRY) {
    for (const s of steps) {
      no++;
      const at = (step: number) => tell({ no, of: TRY.length * steps.length, mm, step, id: t.steps[step - 1].id });
      at(n);
      const table = withAir(t, s.n, { mm, by: 'guess', for: n });
      if (!table) continue;
      let clear = true;
      for (const k of new Set([n, s.n])) {
        at(k);
        // 没查成的不算不撞
        clear = homeOf(await check(ask(table, k)))?.status === 'pass';
        if (!clear) break;
      }
      for (const k of clear ? t.steps.map((x) => x.n).filter((x) => x > s.n && x !== n) : []) {
        at(k);
        // 退开以前就放不进、查不成的，不怪退开；查过的引擎马上就回
        clear = (await fine(table, k)) || !(await fine(t, k));
        if (!clear) break;
      }
      if (clear) return { step: s.n, mm };
    }
  }
  return null;
}
