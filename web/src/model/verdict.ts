// 一句话结论和按类拆开的数。
import { type Mark, type Model, issuesOf, markOf, severity } from './model';

export interface Tally {
  mark: Mark;
  n: number;
}

export function tally(m: Model, step: number): Tally[] {
  const n = new Map<Mark, number>();
  for (const i of issuesOf(m, step)) n.set(markOf(i), (n.get(markOf(i)) ?? 0) + 1);
  return [...n].map(([mark, k]) => ({ mark, n: k })).sort((a, b) => severity(a.mark) - severity(b.mark));
}

/** 整套按步数：每一步算最重的那一类，加起来等于总步数 */
export function tallySteps(m: Model): Tally[] {
  const n = new Map<Mark, number>();
  for (const s of m.steps) n.set(s.mark, (n.get(s.mark) ?? 0) + 1);
  return [...n].map(([mark, k]) => ({ mark, n: k })).sort((a, b) => severity(a.mark) - severity(b.mark));
}

/** 一步的一句话结论：引擎按步写好的，照抄。没写就让人往下看，不替它下结论 */
export function headline(m: Model, step: number): string {
  const s = m.steps.find((x) => x.n === step);
  return s?.conclusion || (issuesOf(m, step).length ? '报告没写这一步的结论，看下面每一条' : '这一步还没查');
}
