// 没查的条目按原因合起来：一步里几十条，原因往往只有三四个。原因照抄引擎的话，只有说的是同一句才合。
import { type Issue, type Model, issuesOf, once, oneOf, partLabel } from './model';
import type { Bundle } from './types';

export interface Reason {
  /** 引擎写的原因 */
  text: string;
  issues: Issue[];
  /** 这一版引擎本来就不查的（视线、打印后松紧），每颗销都有，不和别的混在一起 */
  never: boolean;
}

/** 引擎这一版一律报未查的两种检查（`report.py`：结论里也是单独说的）。原因也要对上：以后引擎会查了、因为缺东西才没查的，照普通的没查说 */
const NEVER: Record<string, string> = { sight: '视线', print_fit: '打印后松紧' };
const NEVER_WHY: Record<string, string> = { sight: '视线本轮不做', print_fit: '没有同机同料的试片数据' };
const isNever = (i: Issue) => i.raw.status === 'unchecked' && Object.hasOwn(NEVER, i.check) && !!i.raw.reason?.startsWith(NEVER_WHY[i.check]);
const neverText = (issues: Issue[]) => `${Object.keys(NEVER).filter((k) => issues.some((i) => i.check === k)).map((k) => NEVER[k]).join('、')}，这一版引擎不查`;

/** 成组的几颗，名字只差在第几个：「螺丝 1」「螺丝 2」都换成「螺丝」。只认说明里真有的名字，别的数不动 */
const numbered = once((assembly): [RegExp, Map<string, string>] | null => {
  const all = Object.keys(assembly.parts).filter((k) => /#\d+$/.test(k)).map((k) => partLabel({ assembly } as Bundle, k));
  const bare = new Map(all.map((l) => [l, l.replace(/（第 \d+ 个）$| ?\d+$/, '')]));
  return bare.size ? [new RegExp(`${oneOf([...bare.keys()])}(?!\\d) ?`, 'g'), bare] : null;
});
export function sameWords(m: Model, s: string): string {
  const names = numbered(m.bundle.assembly);
  return names ? s.replace(names[0], (t) => names[1].get(t.trimEnd())!) : s;
}

/** 条数多的在前，引擎不查的放最后 */
export function byReason(m: Model, issues: Issue[]): Reason[] {
  const out = new Map<string, Reason>();
  for (const i of issues) {
    if (i.status !== 'unchecked') continue;
    const never = isNever(i);
    const key = never ? 'never' : sameWords(m, i.reason);
    const r = out.get(key);
    if (r) r.issues.push(i);
    else out.set(key, { text: i.reason, issues: [i], never });
  }
  return [...out.values()].map((r) => ({ ...r, text: r.never ? neverText(r.issues) : common(m, r.issues) })).sort((a, b) => Number(a.never) - Number(b.never) || b.issues.length - a.issues.length);
}

/** 几条的话只差在是第几个：不写第几个，免得像是只说其中一颗 */
const common = (m: Model, issues: Issue[]) => (issues.every((i) => i.reason === issues[0].reason) ? issues[0].reason : sameWords(m, issues[0].reason));

/** 一步里没查的，按原因 */
export const reasonsOf = (m: Model, step: number) => byReason(m, issuesOf(m, step));
