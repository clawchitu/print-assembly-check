// 一句话结论和按类拆开的数。
import { type Issue, type Mark, type Model, issuesOf, markOf, partLabel, severity, spaced, unseenActions } from './model';

/** 不通过就会装不上的检查：没查时要点名，别的没查只报数 */
const DECIDES: Record<string, string> = {
  final_clear: '到位后碰不碰',
  path: '放入路线',
  holes: '孔的位置',
  pin: '销的尺寸',
  fits: '配合松紧',
  press: '压不压得动',
  entry: '找孔',
};
const MAX = 30;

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

/**
 * 一句话结论，引擎的 headline 用同一套规则：「已证的结论；没查的点名」。
 * 前半只写不通过的，不写「能装上」「压得进去」；后半点名最靠前的一条要紧的没查项，其余收成数。
 */
export function headline(m: Model, step: number): string {
  const own = issuesOf(m, step);
  if (!own.length) return '这一步还没查';
  if (m.bundle.report.headline) return m.bundle.report.headline;
  const has = (k: Mark) => own.some((i) => markOf(i) === k);
  const un = own.filter((i) => i.status === 'unchecked').sort((a, b) => a.action - b.action);
  // 整个动作都没有结果：比缺一两项更要紧，先说
  const gaps = unseenActions(m, step);
  const skipped = gaps.length ? `动作 ${gaps.join('、')} 没查` : '';
  const join = (a: string, b: string) => (b ? `${a}；${b}` : a);

  if (has('cannot_assemble')) {
    const hit = own.find((i) => i.category === 'cannot_assemble' && i.raw.details?.first_contact?.part);
    const contact = hit?.raw.details?.first_contact;
    const part = hit && partOf(m, hit);
    const rest = [skipped, un.length ? `另有 ${un.length} 项没查` : ''].filter(Boolean).join('，');
    if (!contact) return join('装不上', rest);
    const by = `被${spaced(partLabel(m.bundle, contact.part))}挡住，装不上`;
    const full = join(`${part ? spaced(part) : ''}${by}`, rest);
    return full.length > MAX ? join(by, rest) : full;
  }

  const bad = [has('other') && '有不通过的项', has('hard') && '难装', has('cannot_remove') && '装上后拆不出', has('low_margin') && '余量小'].filter(Boolean).join('，');
  if (skipped) return `${bad ? `${bad}；` : '还不能下结论：'}${skipped}${un.length ? `，另有 ${un.length} 项没查` : ''}`;
  if (!un.length) return bad || '这一步检查全部通过';
  const key = un.find((i) => i.check in DECIDES);
  const tail = un.length > 1 ? `等 ${un.length} 项没查` : '没查';
  const say = (name: boolean) => {
    const rest = key ? spaced(named(m, key, name)) + tail : `${bad ? '另' : ''}有 ${un.length} 项没查`;
    return bad ? `${bad}；${rest}` : `还不能下结论：${rest}`;
  };
  return say(true).length > MAX ? say(false) : say(true);
}

const partOf = (m: Model, i: Issue) => {
  const part = m.actions.find((a) => a.raw.id === i.raw.step)?.raw.part;
  return part ? partLabel(m.bundle, part) : '';
};
function named(m: Model, i: Issue, withPart: boolean): string {
  if (i.check !== 'path') return DECIDES[i.check];
  const insert = m.actions.find((a) => a.raw.id === i.raw.step)?.raw.action === 'insert';
  return `${withPart ? spaced(partOf(m, i)) : ''}${insert ? '插入路线' : '放入路线'}`;
}
