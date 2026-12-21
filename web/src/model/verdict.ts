// 一句话结论和按类拆开的数。
import { type Issue, type Mark, type Model, issuesOf, markOf, partLabel, severity } from './model';

/** 这几项都通过了才敢说「能装上」 */
const MUST_PASS = new Set(['final_clear', 'path', 'holes', 'pin', 'fits']);
/** 压不压得动：不通过只是难装（压不进的另归「装不上」），但没查就不知道能不能装上 */
const provesAssembly = (i: Issue) => (i.check === 'press' ? i.status !== 'unchecked' : i.status === 'pass');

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

export function headline(m: Model, step: number): string {
  const own = issuesOf(m, step);
  if (!own.length) return '这一步还没查';
  if (m.bundle.report.headline) return m.bundle.report.headline;
  const has = (k: Mark) => own.some((i) => markOf(i) === k);
  const unchecked = own.some((i) => i.status === 'unchecked');

  if (has('cannot_assemble')) {
    const hit = own.find((i) => i.category === 'cannot_assemble' && i.raw.details?.first_contact?.part);
    const contact = hit?.raw.details?.first_contact;
    const part = hit && m.actions.find((a) => a.raw.id === hit.raw.step)?.raw.part;
    if (!contact || !part) return '装不上';
    const by = partLabel(m.bundle, contact.part);
    return `装不上：${partLabel(m.bundle, part)} 半路被${by}挡住`;
  }

  const bad = [
    has('other') && '有不通过的项',
    has('hard') && '难装',
    has('cannot_remove') && '装上拆不出',
    has('low_margin') && '余量小',
  ].filter(Boolean) as string[];
  const gate = own.filter((i) => MUST_PASS.has(i.check) || i.check === 'press');
  const sure = gate.length > 0 && gate.every(provesAssembly);
  // 有一项没查，就不能说「能装上」
  if (!bad.length) return unchecked ? '查过的没发现问题，还有没查的' : '查过的都通过';
  return sure ? `能装上，但${bad.join('，')}` : `${bad.join('，')}；能不能装上还没查全`;
}
