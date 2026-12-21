// 报告 → 页面用的样子。页面和 3D 只认这里的类型，不直接碰引擎字段。
import { interimPackageName } from './interim';
import type { Bundle, RawAssembly, RawItem, RawStep } from './types';

/** 引擎的四类，和它没归类的 */
export type Category = 'cannot_assemble' | 'hard' | 'cannot_remove' | 'low_margin' | 'other';

export type Status = 'pass' | 'fail' | 'unchecked';

export interface Suggestion {
  kind: 'no_reprint' | 'change_model';
  text: string;
  verified?: boolean;
}

export interface Issue {
  id: string;
  check: string;
  status: Status;
  /** 只有不通过的才有类别 */
  category: Category | null;
  step: number;
  /** 这一步里的第几个动作，从 1 数；报告没写就是 0 */
  action: number;
  title: string;
  heading: string;
  sub: string;
  summary: string;
  /** 未查的原因 */
  reason: string;
  /** undefined：报告没有这个字段。空数组：引擎说没有办法 */
  suggestions?: Suggestion[];
  unknowns: string[];
  raw: RawItem;
}

export interface Action {
  n: number;
  step: number;
  raw: RawStep;
  status: Status;
  /** 这个动作最重的一类；有没查的就不会是通过 */
  mark: Mark;
}

export interface Step {
  n: number;
  name: string;
  desc: string;
  /** 引擎写的一句话结论；报告没写就是空的 */
  conclusion: string;
  /** 至少有一条查出了结果。条条都是未查的不算查过，和引擎数的一样 */
  checked: boolean;
  /** 这一步最重的一类；没查过是 'unchecked' */
  mark: Mark;
}

export type Mark = Category | Status;

export interface Model {
  id: string;
  name: string;
  version: string;
  versionNote: string;
  versionKnown: boolean;
  issues: Issue[];
  actions: Action[];
  steps: Step[];
  /** 装配包写没写全部步骤。没写就不能说「其余 N 步」 */
  planKnown: boolean;
  /** 零件尺寸和要求有没有人确认过。报告没说就是没有 */
  confirmed: boolean;
  /** 引擎写的整份报告的第一行，复制给 AI 时带上 */
  firstLine: string;
  problems: { part: string; text: string }[];
  notes: string[];
  bundle: Bundle;
}

export const CATEGORY_LABEL: Record<Category, string> = {
  cannot_assemble: '装不上',
  hard: '难装',
  cannot_remove: '拆不出',
  low_margin: '余量小',
  other: '不通过',
};
export const MARK_LABEL: Record<Mark, string> = { ...CATEGORY_LABEL, fail: '不通过', unchecked: '未查', pass: '通过' };

const ORDER: Mark[] = ['cannot_assemble', 'other', 'fail', 'hard', 'cannot_remove', 'low_margin', 'unchecked', 'pass'];
export const severity = (m: Mark) => ORDER.indexOf(m);
export const markOf = (i: Issue): Mark => i.category ?? i.status;
export const worst = (marks: Mark[]): Mark =>
  marks.reduce<Mark>((a, b) => (severity(b) < severity(a) ? b : a), marks.length ? 'pass' : 'unchecked');

const CATEGORIES = new Map<unknown, Category>([['cannot_assemble', 'cannot_assemble'], ['hard_to_assemble', 'hard'], ['cannot_remove', 'cannot_remove'], ['low_margin', 'low_margin']]);
/** 问题号的最后一段：哪种检查 */
const checkOf = (id: string) => id.split('.').pop() ?? id;

function toStatus(s: string): Status {
  // 不认识的一律当未查，绝不当通过
  return s === 'pass' || s === 'fail' ? s : 'unchecked';
}

/** 开头的数字：14c 是第 14 步。只在报告没说属于哪一步时用 */
const leading = (id: string) => Number(/^\d+/.exec(id)?.[0] ?? 0);

/** 计划里每一步叫第几步。编号本来就是从小到大的数，照用（引擎的句子里写的也是它）；不是就按先后数 */
function numberRows(report: Bundle['report']): Map<string, number> {
  const rows = report.plan?.steps ?? [];
  const usable = rows.every((r, i) => /^[1-9]\d*$/.test(r.id) && (!i || Number(r.id) > Number(rows[i - 1].id)));
  return new Map(rows.map((r, i) => [r.id, usable ? Number(r.id) : i + 1]));
}

/** 一个动作在哪一步、是第几个 */
interface Place {
  step: number;
  n: number;
}
/** 引擎句子里的编号，页面上怎么叫 */
interface Names {
  /** 计划里的步骤 → 第几步 */
  steps: Map<string, number>;
  actions: Map<string, Place>;
}

export function shortLabel(label: string): string {
  return label.replace(/（.*?）/g, '').trim();
}

export function partLabel(b: Bundle, part: string): string {
  const label = b.assembly.parts[part]?.label;
  return label ? shortLabel(label) : '一个没写名字的零件';
}

/** 引擎在名字前后加空格，两边都是汉字时去掉；挨着字母数字的留着 */
export const tidy = (s: string) => s.replace(/(?<=[\u3400-\u9fff）」：；，、。]) +(?=[\u3400-\u9fff（「])/g, '');

/** 后面紧跟汉字时，字母数字结尾的名字要空一格 */
export const spaced = (name: string) => (/[\w)]$/.test(name) ? `${name} ` : name);

/** 整个编号，不是别的词里的一截 */
const whole = (id: string) => new RegExp(`(?<![\\w.#])${id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w#]|\\.\\w)`, 'g');

/** 引擎的整句里偶尔夹着内部编号（零件名、孔号、文件名、动作号），换成人看得懂的名称 */
export function forHumans(b: Bundle, text: string, names?: Names): string {
  let out = text.replace(/（[^（）]*\.(step|stp)[^（）]*）/gi, '');
  for (const h of b.assembly.holes ?? []) out = out.replaceAll(`（${h.id}）`, '').replace(whole(h.id), h.label);
  out = tidy(nameParts(b, out));
  return names ? nameActions(nameSteps(out, names), names, (id) => `第? ?${id} ?步?`, (at) => `第 ${at.step} 步动作 ${at.n}`) : out;
}

/** 引擎写好的结论照抄，只把里面的编号换成页面上的叫法 */
const quoted = (b: Bundle, text: string | undefined, names: Names) =>
  nameActions(nameSteps(nameParts(b, text ?? ''), names), names, (id) => `(?:动作 )?${id}`, (at) => `动作 ${at.n}`).replace(/(?<=只查了) (?=动作)/g, '');

function nameParts(b: Bundle, text: string): string {
  for (const name of Object.keys(b.assembly.parts).sort((x, y) => y.length - x.length)) text = text.replace(whole(name), partLabel(b, name));
  return text;
}
/** 「第 A、B 步」：每一个都认得才换 */
const nameSteps = (text: string, { steps }: Names) =>
  text.replace(/第 ([^\s、，。；：（）]+(?:、[^\s、，。；：（）]+)*) 步/g, (all, list: string) => {
    const ids = list.split('、');
    return ids.every((id) => steps.has(id)) ? `第 ${ids.map((id) => steps.get(id)).join('、')} 步` : all;
  });
/** 把动作号换成第几个动作。光是数字的不换：分不清是编号还是尺寸 */
function nameActions(text: string, { actions }: Names, around: (id: string) => string, say: (at: Place) => string): string {
  for (const [id, at] of actions) if (!/^[\d.]+$/.test(id)) text = text.replace(new RegExp(around(whole(id).source), 'g'), say(at));
  return text;
}

/** 说明里允许简写：尺寸只写一个数就是「按模型」，孔、零件、动作可以不起名字。这里补全，后面不用再判断 */
function complete(a: RawAssembly): RawAssembly {
  const q = (v: unknown) => (typeof v === 'number' ? { value: v, source: 'model' } : v);
  const sizes = <T extends object>(o: T): T => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, q(v)])) as T;
  const each = <T extends object>(t?: Record<string, T>) => t && Object.fromEntries(Object.entries(t).map(([k, v]) => [k, sizes(v)]));
  return {
    ...a,
    parts: Object.fromEntries(Object.entries(a.parts).map(([k, p]) => [k, { ...p, label: p.label ?? '一个没写名字的零件' }])),
    steps: a.steps.map((s) => ({ ...s, title: s.title ?? '没写名称' })),
    holes: a.holes?.map((h) => ({ ...h, label: h.label ?? '没写名字的孔', diameter: q(h.diameter) as typeof h.diameter })),
    ...(a.standard_parts && { standard_parts: each(a.standard_parts) }),
    ...(a.tools && { tools: each(a.tools) }),
  };
}

export function buildModel(given: Bundle): Model {
  const bundle = { ...given, assembly: complete(given.assembly) };
  const { report, assembly } = bundle;
  const seen = new Map<number, number>();
  const places = new Map<string, Place>();
  const numbers = numberRows(report);
  const names: Names = { steps: numbers, actions: places };
  const rowOf = new Map<string, string>(report.plan?.steps?.flatMap((r) => (r.actions ?? []).map((a): [string, string] => [a, r.id])));
  const stepOf = (action: string, planStep = rowOf.get(action)) => numbers.get(planStep ?? '') ?? leading(action);
  const actionSteps = assembly.steps.filter((s) => s.action !== 'state');
  for (const s of actionSteps) {
    const step = stepOf(s.id);
    const n = (seen.get(step) ?? 0) + 1;
    seen.set(step, n);
    places.set(s.id, { step, n });
  }

  const issues = report.items.map((item): Issue => {
    const status = toStatus(item.status);
    const [heading, ...rest] = item.title.split('：');
    const known = item.status === 'pass' || item.status === 'fail' || item.status === 'unchecked';
    return {
      id: item.id,
      check: checkOf(item.id),
      status,
      category: status === 'fail' ? (CATEGORIES.get(item.category) ?? 'other') : null,
      step: stepOf(item.step, item.plan_step),
      action: places.get(item.step)?.n ?? 0,
      title: item.title,
      heading,
      sub: rest.join('：'),
      summary: forHumans(bundle, item.summary, names),
      reason:
        status !== 'unchecked' ? ''
        : !known ? '引擎给了一个这个页面不认识的结果，按未查算'
        : forHumans(bundle, item.reason || item.summary.replace(/^未查：/, ''), names) || '引擎没写原因',
      suggestions: item.suggestions
        ?.filter((s) => s.kind === 'no_reprint' || s.kind === 'change_model')
        .map((s) => ({ kind: s.kind as Suggestion['kind'], text: forHumans(bundle, s.text, names), verified: s.verified })),
      unknowns: (item.unknowns ?? []).map((t) => forHumans(bundle, t, names)),
      raw: item,
    };
  });

  const actions = actionSteps.map((raw): Action => {
    const mine = issues.filter((i) => i.raw.step === raw.id);
    const own = mine.map((i) => i.status);
    return {
      ...places.get(raw.id)!,
      raw,
      mark: worst(mine.map(markOf)),
      status: own.includes('fail') ? 'fail' : own.length === 0 || own.includes('unchecked') ? 'unchecked' : 'pass',
    };
  });

  const withItems = new Set(issues.map((i) => i.step));
  const plan = (report.plan?.steps ?? []).map((r) => ({
    n: numbers.get(r.id)!,
    name: r.name,
    desc: r.desc ?? '',
    // 有结果、但条条都没查的，结论里已经说了没查什么
    conclusion: quoted(bundle, r.conclusion, names) + (r.reason && !withItems.has(numbers.get(r.id)!) ? `：${forHumans(bundle, r.reason, names)}` : ''),
  }));
  // 查过的步骤不管总表里有没有都要在，不然它的不通过就从页面上消失了。编号不是数字开头的归到 0
  const known = new Set(plan.map((s) => s.n));
  const extra = [...withItems].filter((n) => !known.has(n)).map((n) => ({ n, name: n ? '' : '编号不是数字的步骤', desc: '', conclusion: '' }));
  const base = [...plan, ...extra].sort((a, b) => a.n - b.n);
  const steps = base.map((s): Step => {
    const own = issues.filter((i) => i.step === s.n);
    // 一步里只要有没查的，就不能标成通过：worst() 里未查排在通过前面
    // 说明里有、报告里一条结果都没有的动作（只查了其中一个动作时）也是没查
    const gap = own.length > 0 && actions.some((a) => a.step === s.n && !own.some((i) => i.raw.step === a.raw.id));
    return { ...s, checked: own.some((i) => i.status !== 'unchecked'), mark: worst([...own.map(markOf), ...(gap ? (['unchecked'] as const) : [])]) };
  });

  // 样例表里的名字是我们起的，分得清两版；报告里的是装配包自己写的，改过几个尺寸也还是同一个名字
  const version = bundle.version ?? report.package.version;
  return {
    id: bundle.id,
    name: interimPackageName(report.package.name),
    version: version?.name ?? '没写版本名',
    versionNote: version?.note ?? '',
    versionKnown: !!version?.name,
    issues,
    actions,
    steps,
    planKnown: !!report.plan?.known,
    firstLine: quoted(bundle, report.verdict?.first_line, names),
    confirmed: !!report.verdict?.why_not_pass && !report.verdict.why_not_pass.includes('基准未确认'),
    problems: Object.entries(report.inputs ?? {})
      .filter(([, v]) => v.problem)
      .map(([part, v]) => ({ part, text: `${partLabel(bundle, part)}：${forHumans(bundle, v.problem!)}` })),
    notes: report.notes ?? [],
    bundle,
  };
}

export const issuesOf = (m: Model, step: number) =>
  m.issues.filter((i) => i.step === step).sort((a, b) => severity(markOf(a)) - severity(markOf(b)));
/** 这一步查过，但报告里没有结果的动作 */
export const unseenActions = (m: Model, step: number) =>
  m.actions.filter((a) => a.step === step && !m.issues.some((i) => i.raw.step === a.raw.id)).map((a) => a.n);
export const uncheckedSteps = (m: Model) => m.steps.filter((s) => !s.checked).length;

/** 打开报告先看哪一步：最重的那条在哪就去哪 */
export function firstIssue(m: Model): Issue | null {
  return [...m.issues].sort((a, b) => severity(markOf(a)) - severity(markOf(b)))[0] ?? null;
}
