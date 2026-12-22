// 一句话结论和按类拆开的数。
import { gistOf } from './gist';
import { type Mark, type Model, failText, issuesOf, markOf, severity } from './model';

export interface Tally {
  mark: Mark;
  n: number;
  /** 页面不认识的那一类，引擎怎么叫它 */
  label?: string;
}

export function tally(m: Model, step: number): Tally[] {
  const n = new Map<Mark, number>();
  const all = issuesOf(m, step);
  for (const i of all) n.set(markOf(i), (n.get(markOf(i)) ?? 0) + 1);
  const odd = [...new Set(all.filter((i) => i.category === 'other').map(failText))];
  return [...n].map(([mark, k]): Tally => ({ mark, n: k, ...(mark === 'other' && odd.length === 1 && { label: odd[0] }) })).sort((a, b) => severity(a.mark) - severity(b.mark));
}

/** 整套按步数：每一步算最重的那一类，加起来等于总步数 */
export function tallySteps(m: Model): Tally[] {
  const n = new Map<Mark, number>();
  for (const s of m.steps) n.set(s.mark, (n.get(s.mark) ?? 0) + 1);
  return [...n].map(([mark, k]) => ({ mark, n: k })).sort((a, b) => severity(a.mark) - severity(b.mark));
}

/** 引擎的结论里，第一个分号前单独成段的几个词换成页面的叫法；别的照抄 */
const SAY: Record<string, string> = { 余量小: '空隙小', 留不住: '固定不住', 装上后留不住: '装上后固定不住', 未查: '没查', 不通过: '有问题', 已查的都通过: '查过的都没问题', 这一步检查全部通过: '能装' };
/** 一步的一句话结论：引擎按步写好的，照抄。没写就让人往下看，不替它下结论 */
export function headline(m: Model, step: number): string {
  const s = m.steps.find((x) => x.n === step);
  return s?.conclusion.replace(/^[^；：（]+/, (t) => t.split('，').map((x) => SAY[x] ?? x).join('，')) || (issuesOf(m, step).length ? '报告没写这一步的结论，看下面每一条' : '这一步还没查');
}
/** 顶上那一行：有问题的抄引擎说的那半句，还有几项没查另起一行说；没有的，和卡片上一个说法 */
export function topLine(m: Model, step: number): string {
  const s = m.steps.find((x) => x.n === step);
  const bad = !!s && severity(s.mark) < severity('unchecked');
  return bad && s.conclusion ? headline(m, step).split('；')[0] : gistOf(m, step).word;
}
