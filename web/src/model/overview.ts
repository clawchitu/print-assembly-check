// 全部步骤的总览：每一步算哪一种、一句原因。原因都是引擎写的话，这里只挑哪一句、数有几条。
import { first } from './gist';
import { ENGINE_WORDS, type Mark, type Model, type Step, issuesOf, severity } from './model';
import { type Tally, tally } from './verdict';
import { reasonsOf } from './unchecked';

/** 一步的结果分六种。`rest`：引擎会查的都通过，只剩它不查的那两样，还是未查，只是和大半没查的分开 */
export type Kind = 'fail' | 'small' | 'gap' | 'rest' | 'none' | 'pass';
export const KIND_LABEL: Record<Kind, string> = { fail: '有问题', small: '空隙小', gap: '没查完', rest: '只剩视线、打印后松紧没查', none: '没查', pass: '能装' };
export const KIND_MARK: Record<Kind, Mark> = { fail: 'fail', small: 'low_margin', gap: 'unchecked', rest: 'unchecked', none: 'unchecked', pass: 'pass' };

export interface Row {
  step: Step;
  kind: Kind;
  /** 一句原因 */
  why: string;
  /** 这句占几条里的几条；没有就是空的 */
  share: string;
  /** 按类拆开的数 */
  tally: Tally[];
}

export function rowOf(m: Model, step: Step): Row {
  const all = issuesOf(m, step.n);
  const base = { step, share: '', tally: tally(m, step.n) };
  if (step.mark === 'pass') return { ...base, kind: 'pass', why: step.conclusion || '检查过的都没问题' };
  const bad = all.filter((i) => i.status === 'fail');
  if (bad.length) {
    // 引擎的结论里第一句说的是不通过，后面是还有几项没查，那个有数可看
    const said = step.conclusion.split('；')[0];
    // 件名里可以有换行，点号要连换行一起认
    const [, core, part] = /^(.*?)(（只查了动作 .*）)?$/s.exec(said)!;
    // 只说了是哪一类、没说为什么（或者被什么挡住）时，把最重那一条的标题和原话接上
    const bare = core.split('，').every((t) => !t || t === '被挡住' || [...ENGINE_WORDS, ...bad.map((i) => i.raw.category_zh)].includes(t.replace(/^装上后/, '')));
    return { ...base, kind: step.mark === 'low_margin' ? 'small' : 'fail', why: bare ? `${bad[0].heading}：${first(bad[0].summary)}${part ?? ''}` : said, share: bad.length > 1 ? `${bad.length} 条里最重的一条` : '' };
  }
  const reasons = reasonsOf(m, step.n);
  const real = reasons.filter((r) => !r.never);
  const un = all.filter((i) => i.status === 'unchecked').length;
  if (!all.length || !step.checked) return { ...base, kind: 'none', why: real[0]?.text ?? (step.conclusion.replace(/^未查：/, '') || '报告没写原因'), share: real[0] && real[0].issues.length < un ? `${un} 条里的 ${real[0].issues.length} 条` : '' };
  if (real.length) return { ...base, kind: 'gap', why: real[0].text, share: real[0].issues.length < un ? `没查的 ${un} 条里有 ${real[0].issues.length} 条` : '' };
  // 条条有结果，可说明里还有动作一条结果都没有
  if (!un) return { ...base, kind: 'gap', why: step.conclusion || '有的动作没查' };
  const gap = m.actions.some((a) => a.step === step.n && !all.some((i) => i.raw.step === a.raw.id));
  return gap ? { ...base, kind: 'gap', why: step.conclusion } : { ...base, kind: 'rest', why: `能查的都没问题，只剩${reasons[0].text.replace('，', ` ${un} 条，`)}` };
}

export const overviewOf = (m: Model): Row[] => m.steps.map((s) => rowOf(m, s));

const KINDS: Kind[] = ['fail', 'small', 'gap', 'rest', 'none', 'pass'];
/** 列出来时不通过的在最前（装不上的先），通过的在最后；一样的按步骤的先后 */
export const worstFirst = (rows: Row[]) => [...rows].sort((a, b) => KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind) || severity(a.step.mark) - severity(b.step.mark));
export const countKinds = (rows: Row[]) => KINDS.map((kind) => ({ kind, n: rows.filter((r) => r.kind === kind).length })).filter((x) => x.n);

/** 查过不止一步的报告，打开先看总览；只查了一步的直接看那一步 */
export const hasOverview = (m: Model) => m.steps.filter((s) => s.checked).length > 1;
