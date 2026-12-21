// 成组的几颗结果一样时合成一行。一样不一样按引擎写 summary.md 的规矩（`report.py` 的 `_alike`、`_meant`）：
// 同一组、同一种检查、状态和说法都一样，数字四舍五入到两位小数；同名但不是同一个件的分开。拿不准就不合。
import { detailOf } from './detail';
import { type Issue, type Model, whichOne } from './model';

const own = (i: Issue) => i.raw.step.split('#')[1] ?? '';

/** 说到的件和出问题的孔里，光看名字分不清是谁的那几个：同一根销两层孔的标签可以一样。每颗自己的件、自己的孔算一样 */
function meant(m: Model, i: Issue): string[] {
  const { parts } = m.bundle.assembly;
  const found = new Set<string>();
  const mine = (x: string) => (x.endsWith(`#${own(i)}`) ? x.slice(0, x.lastIndexOf('#')) : x);
  for (const h of i.raw.where?.holes ?? []) found.add(`孔 ${mine(h)}`);
  const look = (x: unknown): void => {
    if (typeof x === 'string') {
      if (Object.hasOwn(parts, x) && whichOne(parts, x)) found.add(mine(x));
    } else if (x && typeof x === 'object') {
      // 后面还要装哪些件，每颗都比前一颗少一个
      for (const [k, v] of Object.entries(x)) if (k !== 'installed_later') look(v);
    }
  };
  look([i.raw.where, i.raw.details]);
  return [...found].sort();
}

/** 正好卡在 5 上的（0.125），引擎和这里进位不一样，原样留着，宁可不合 */
const two = (n: string) => (Math.abs((Number(n) * 8) % 2) === 1 ? n : Number(n).toFixed(2));

function keyOf(m: Model, i: Issue): string {
  const group = m.bundle.report.actions?.[i.raw.step]?.repeat_of;
  if (!group) return i.id;
  const d = detailOf(m, i);
  // 证据里的数也要一样（四舍五入以后）：都通过，一颗余量 0.10、一颗只剩 0.02，不能说结果一样。这一条比引擎严。
  // 引擎的原句也要一样：页面上去掉了孔号，两层孔标签相同时只有原句分得开。自己的号先去掉
  const { summary, reason, suggestions, unknowns } = i.raw;
  const said = JSON.stringify([i.title, i.summary, i.reason, d.body, d.remedies, d.noRemedy, d.evidence, summary, reason, suggestions, unknowns])
    .replaceAll(`（第 ${own(i)} 个）`, '')
    .replace(new RegExp(`#${own(i)}(?!\\d)`, 'g'), '#')
    .replace(/\d+\.\d+/g, two);
  return JSON.stringify([group, i.check, i.status, i.category, said, meant(m, i)]);
}

/** 一样的放一起，先后照第一颗的 */
export function alike(m: Model, issues: Issue[]): Issue[][] {
  const out = new Map<string, Issue[]>();
  for (const i of issues) {
    const k = keyOf(m, i);
    out.set(k, [...(out.get(k) ?? []), i]);
  }
  return [...out.values()];
}

/** 这一行说的是哪几颗：一组全一样写「4 颗」，只有几颗一样的写明是哪几个动作 */
export function whichText(m: Model, same: Issue[]): string {
  const named = same.filter((i) => i.action > 0).map((i) => i.action).sort((a, b) => a - b);
  if (!named.length) return '';
  const { actions } = m.bundle.report;
  const group = actions?.[same[0].raw.step]?.repeat_of;
  const size = group ? Object.values(actions!).filter((a) => a.repeat_of === group).length : 0;
  return same.length > 1 && same.length === size ? `${size} 颗` : `动作 ${named.join('、')}`;
}
