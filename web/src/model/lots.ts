// 分开装的几摊（docs/assembly-format.md「分开装的几摊」）：每个动作在哪一摊上做、那一摊上已经有哪些件。
// 和引擎 `pac/package.py` 的 `_in_place`、`brings` 一样，不然画出来的和它查的不是一回事。
import type { RawAssembly, RawStep } from './types';

export interface Lot {
  /** 做这个动作之前，这一摊上已经有的件 */
  there: string[];
  /** 这个动作带来的件；并进来一摊时是那一摊的全部 */
  brings: string[];
}

const whereOf = (s: RawStep) => s.in ?? 'main';

function bringsOf(s: RawStep): string[] {
  if (s.action === 'state') return s.installed ?? [];
  return s.part && (s.action === 'place' || s.action === 'insert') ? [s.part, ...(s.with ?? [])] : [];
}

/** 动作号 → 它那一摊。`end`：全部装完后在位的件 */
export function lotsOf(a: RawAssembly): { at: Map<string, Lot>; end: string[] } {
  const now = new Map<string, string[]>();
  const at = new Map<string, Lot>();
  for (const s of a.steps) {
    const there = now.get(whereOf(s)) ?? [];
    let brings = bringsOf(s);
    if (s.action === 'join') {
      brings = now.get(s.sub ?? '') ?? [];
      now.delete(s.sub ?? '');
    }
    at.set(s.id, { there, brings });
    now.set(whereOf(s), [...new Set([...there, ...brings])]);
  }
  return { at, end: [...now.values()].flat() };
}

/** 一摊叫什么：说明里只有代号，用它最先放好的那个件叫它 */
export function lotBase(a: RawAssembly, name: string): string | undefined {
  return a.steps.filter((s) => whereOf(s) === name).flatMap(bringsOf)[0];
}
