// 报告 → 页面用的样子。页面和 3D 只认这里的类型，不直接碰引擎字段。
import { type Category, checkOf, interimCategory, interimPackageName, interimPlan } from './interim';
import type { Bundle, PlanStep, RawAssembly, RawItem, RawStep } from './types';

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

export interface Step extends PlanStep {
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

const CATEGORIES = new Set<string>(['cannot_assemble', 'hard', 'cannot_remove', 'low_margin']);
const ENGINE_ALIAS: Record<string, Category> = { hard_to_assemble: 'hard' };

function categoryOf(item: RawItem, all: RawItem[]): Category {
  const c = item.category;
  if (typeof c === 'string') return CATEGORIES.has(c) ? (c as Category) : (ENGINE_ALIAS[c] ?? 'other');
  return interimCategory(item, all);
}

function toStatus(s: string): Status {
  // 不认识的一律当未查，绝不当通过
  return s === 'pass' || s === 'fail' ? s : 'unchecked';
}

export function parseStep(id: string): number {
  const m = /^(\d+)/.exec(id);
  return m ? Number(m[1]) : 0;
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
const whole = (id: string) => new RegExp(`(?<![\\w.])${id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w.])`, 'g');

/** 引擎的整句里偶尔夹着内部编号（零件名、孔号、文件名、动作号），换成人看得懂的名称 */
export function forHumans(b: Bundle, text: string, actionNo?: Map<string, number>): string {
  let out = text.replace(/（[^（）]*\.(step|stp)[^（）]*）/gi, '');
  for (const h of b.assembly.holes ?? []) out = out.replaceAll(`（${h.id}）`, '').replace(whole(h.id), h.label);
  for (const name of Object.keys(b.assembly.parts).sort((x, y) => y.length - x.length)) {
    out = out.replace(whole(name), partLabel(b, name));
  }
  return tidy(out).replace(/第? ?(\d+[a-z]) ?步?/g, (all, id) => {
    const n = actionNo?.get(id);
    return n ? `第 ${parseStep(id)} 步动作 ${n}` : all;
  });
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
    holes: a.holes?.map((h) => ({ ...h, name: h.label ?? h.id, label: h.label ?? '没写名字的孔', diameter: q(h.diameter) as typeof h.diameter })),
    ...(a.standard_parts && { standard_parts: each(a.standard_parts) }),
    ...(a.tools && { tools: each(a.tools) }),
  };
}

export function buildModel(given: Bundle): Model {
  const bundle = { ...given, assembly: complete(given.assembly) };
  const { report, assembly } = bundle;
  const seen = new Map<number, number>();
  const actionNo = new Map<string, number>();
  const actionSteps = assembly.steps.filter((s) => s.action !== 'state');
  for (const s of actionSteps) {
    const step = parseStep(s.id);
    const n = (seen.get(step) ?? 0) + 1;
    seen.set(step, n);
    actionNo.set(s.id, n);
  }

  const issues = report.items.map((item): Issue => {
    const status = toStatus(item.status);
    const [heading, ...rest] = item.title.split('：');
    const known = item.status === 'pass' || item.status === 'fail' || item.status === 'unchecked';
    return {
      id: item.id,
      check: checkOf(item.id),
      status,
      category: status === 'fail' ? categoryOf(item, report.items) : null,
      step: parseStep(item.step),
      action: actionNo.get(item.step) ?? 0,
      title: item.title,
      heading,
      sub: rest.join('：'),
      summary: forHumans(bundle, item.summary, actionNo),
      reason:
        status !== 'unchecked' ? ''
        : !known ? '引擎给了一个这个页面不认识的结果，按未查算'
        : forHumans(bundle, String(item.details?.reason ?? item.summary.replace(/^未查：/, '')), actionNo) || '引擎没写原因',
      suggestions: item.suggestions
        ?.filter((s) => s.kind === 'no_reprint' || s.kind === 'change_model')
        .map((s) => ({ kind: s.kind as Suggestion['kind'], text: forHumans(bundle, s.text, actionNo), verified: s.verified })),
      unknowns: (item.unknowns ?? []).map((t) => forHumans(bundle, t, actionNo)),
      raw: item,
    };
  });

  const actions = actionSteps.map((raw): Action => {
    const mine = issues.filter((i) => i.raw.step === raw.id);
    const own = mine.map((i) => i.status);
    return {
      n: actionNo.get(raw.id)!,
      step: parseStep(raw.id),
      raw,
      mark: worst(mine.map(markOf)),
      status: own.includes('fail') ? 'fail' : own.length === 0 || own.includes('unchecked') ? 'unchecked' : 'pass',
    };
  });

  const plan = report.plan?.steps?.length ? report.plan.steps : interimPlan(report.package.name);
  const checked = new Set(issues.map((i) => i.step));
  // 查过的步骤不管总表里有没有都要在，不然它的不通过就从页面上消失了。编号不是数字开头的归到 0
  const known = new Set(plan?.map((s) => s.n));
  const extra = [...checked].filter((n) => !known.has(n)).map((n) => ({ n, name: n ? '' : '编号不是数字的步骤', desc: '' }));
  const base: PlanStep[] = [...(plan ?? []), ...extra].sort((a, b) => a.n - b.n);
  const steps = base.map((s): Step => {
    const own = issues.filter((i) => i.step === s.n);
    // 一步里只要有没查的，就不能标成通过：worst() 里未查排在通过前面
    // 说明里有、报告里一条结果都没有的动作（只查了其中一个动作时）也是没查
    const gap = own.length > 0 && actions.some((a) => a.step === s.n && !own.some((i) => i.raw.step === a.raw.id));
    return { ...s, checked: own.length > 0, mark: worst([...own.map(markOf), ...(gap ? (['unchecked'] as const) : [])]) };
  });

  const version = report.package.version ?? bundle.version;
  return {
    id: bundle.id,
    name: interimPackageName(report.package.name),
    version: version?.name ?? '没写版本名',
    versionNote: version?.note ?? '',
    versionKnown: !!version?.name,
    issues,
    actions,
    steps,
    planKnown: !!plan,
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
