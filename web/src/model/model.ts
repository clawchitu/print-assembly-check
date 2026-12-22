// 报告 → 页面用的样子。页面和 3D 只认这里的类型，不直接碰引擎字段。
import { interimPackageName } from './interim';
import { writeOut } from './repeat';
import { lotBase } from './lots';
import { callIt, fastenerOf } from './fastener';
import { laterText, plainWords } from './words';
import type { Bundle, Change, PlanRow, RawAssembly, RawItem, RawStep } from './types';

/** 引擎的五类，和页面还不认识的 */
export type Category = 'cannot_assemble' | 'mismatch' | 'loose' | 'hard' | 'cannot_remove' | 'low_margin' | 'other';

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

/** 零件尺寸和要求有没有人确认过：没有、确认过没变、变了、记录坏了。报告没说，或说的不认识，就是没有 */
export interface Agreed {
  state: 'none' | 'locked' | 'changed' | 'invalid';
  by: string;
  /** 年-月-日，世界标准时间：引擎的第一行也这么写，同一段话里不能出现两个日期 */
  at: string;
  changes: Change[];
  /** 按哪一份确认过的要求 */
  key: string;
}

export interface Model {
  id: string;
  name: string;
  version: string;
  versionNote: string;
  versionKnown: boolean;
  /** 资料有错、正在更正的样例，写给看的人的那句话 */
  fixing: string;
  issues: Issue[];
  actions: Action[];
  steps: Step[];
  /** 装配包写没写全部步骤。没写就不能说「其余 N 步」 */
  planKnown: boolean;
  /** 有零件或孔没写标签，页面上只能显示说明里的代号 */
  codeNames: boolean;
  agreed: Agreed;
  /** 引擎写的整份报告的第一行，复制给 AI 时带上 */
  firstLine: string;
  problems: { part: string; text: string }[];
  notes: string[];
  bundle: Bundle;
}

export const CATEGORY_LABEL: Record<Category, string> = {
  cannot_assemble: '装不上',
  mismatch: '资料对不上',
  loose: '固定不住',
  hard: '难装',
  cannot_remove: '拆不出',
  low_margin: '空隙小',
  other: '有问题',
};
/** 这一条是哪一类不通过。页面不认识的类别照引擎的叫法 */
export const failText = (i: Issue | null | undefined): string => (!i?.category ? '' : (i.category === 'other' && i.raw.category_zh) || CATEGORY_LABEL[i.category]);
/** 说一条结果的：一条没问题，不等于整步能装 */
export const ITEM_LABEL = { pass: '没问题', fail: '有问题', unchecked: '没查' } as const;
/** 引擎自己的叫法，只用来认它的句子 */
export const ENGINE_WORDS = ['装不上', '资料对不上', '留不住', '难装', '拆不出', '余量小', '不通过'];
export const MARK_LABEL: Record<Mark, string> = { ...CATEGORY_LABEL, fail: '有问题', unchecked: '没查', pass: '能装' };

const ORDER: Mark[] = ['cannot_assemble', 'other', 'fail', 'mismatch', 'loose', 'hard', 'cannot_remove', 'low_margin', 'unchecked', 'pass'];
export const severity = (m: Mark) => ORDER.indexOf(m);
/** 比别的不通过轻一档：装得上，只是紧巴 */
export const slightMark = (m: Mark | null | undefined) => (m === 'low_margin' ? ' slight' : '');
export const slight = (i: Issue | null | undefined) => slightMark(i?.category);
export const markOf = (i: Issue): Mark => i.category ?? i.status;
export const worst = (marks: Mark[]): Mark =>
  marks.reduce<Mark>((a, b) => (severity(b) < severity(a) ? b : a), marks.length ? 'pass' : 'unchecked');

const CATEGORIES = new Map<unknown, Category>([['cannot_assemble', 'cannot_assemble'], ['data_mismatch', 'mismatch'], ['comes_loose', 'loose'], ['hard_to_assemble', 'hard'], ['cannot_remove', 'cannot_remove'], ['low_margin', 'low_margin']]);
/** 哪种检查：问题号的最后一段。估的尺寸是 `stackup.<说明里起的名>`，最后一段是名字不是检查 */
const checkOf = (id: string) => (id.startsWith('stackup.') ? 'stackup' : (id.split('.').pop() ?? id));

/** 引擎起的名字太拗口的，换一个 */
const TITLE: Record<string, string> = { held: '固不固定得住' };

function toStatus(s: string): Status {
  // 不认识的一律当未查，绝不当通过
  return s === 'pass' || s === 'fail' ? s : 'unchecked';
}

/** 开头的数字：14c 是第 14 步。只在报告没说属于哪一步时用 */
const leading = (id: string) => Number(/^\d+/.exec(id)?.[0] ?? 0);

/** 确认过的要求里有、这次的说明里没有的步骤。没写完整计划时，步骤是从动作来的，没有动作的就是 */
export function isDropped(report: Bundle['report'], r: PlanRow): boolean {
  if (report.baseline?.status !== 'changed') return false;
  const plan = report.requirements?.entries?.plan;
  return Array.isArray(plan) ? !plan.includes(r.id) : !r.actions?.length;
}

function agreedOf({ baseline: b, fingerprints }: Bundle['report']): Agreed {
  const state = b?.status === 'locked' || b?.status === 'changed' || b?.status === 'invalid' ? b.status : 'none';
  return { state, by: b?.accepted_by ?? '', at: (b?.accepted_at ?? '').slice(0, 10), changes: b?.changes ?? [], key: fingerprints?.baseline ?? '' };
}

/** 计划里每一步叫第几步。编号本来就是从小到大的数，照用（引擎的句子里写的也是它）；不是就按先后数 */
export function stepNumbers(report: Bundle['report']): Map<string, number> {
  const rows = report.plan?.steps ?? [];
  // 确认过、现在说明里没有了的步骤，引擎排在最后：别的步骤怎么编号不看它们
  const kept = rows.filter((r) => !isDropped(report, r));
  const isNumber = (r: PlanRow) => /^[1-9]\d*$/.test(r.id);
  const usable = kept.every((r, i) => isNumber(r) && (!i || Number(r.id) > Number(kept[i - 1].id)));
  const out = new Map(kept.map((r, i) => [r.id, usable ? Number(r.id) : i + 1]));
  const gone = rows.filter((r) => !out.has(r.id));
  // 数字编号的先占号，其余往后排，不会两步同号
  if (usable) for (const r of gone.filter(isNumber)) out.set(r.id, Number(r.id));
  for (const r of gone) if (!out.has(r.id)) out.set(r.id, Math.max(0, ...out.values()) + 1);
  return out;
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

/** 一份说明算一次就够的东西：整条手臂九十多个件、七百多条，每句话都重来一遍要好几秒 */
export const once = <T>(make: (a: RawAssembly) => T) => {
  const kept = new WeakMap<RawAssembly, T>();
  return (a: RawAssembly): T => {
    if (!kept.has(a)) kept.set(a, make(a));
    return kept.get(a)!;
  };
};
const labelsIn = once(() => new Map<string, string>());

export function partLabel(b: Bundle, part: string): string {
  const known = labelsIn(b.assembly);
  if (!known.has(part)) known.set(part, labelOf(b, part));
  return known.get(part)!;
}
function labelOf(b: Bundle, part: string): string {
  const label = b.assembly.parts[part]?.label;
  if (!label) return '一个没写名字的零件';
  // 括号里的备注去掉后和别的零件重名，就留着：分得清谁是谁全靠它
  const short = shortLabel(label);
  const twin = Object.entries(b.assembly.parts).some(([k, p]) => k !== part && shortLabel(p.label) === short);
  return (twin ? label : short || label) + whichOne(b.assembly.parts, part);
}

const squeeze = (s: string) => s.trim().split(/\s+/).join(' ');
/** 标签和别的一模一样时，是其中第几个：成组的照编号 `#3`，不成组的按说明里的先后。不重名就是空的 */
export function whichOne(all: Record<string, { label: string }>, id: string): string {
  const same = Object.keys(all).filter((k) => squeeze(all[k].label) === squeeze(all[id].label));
  if (same.length < 2) return '';
  const base = id.replace(/#\d+$/, '');
  const grouped = same.every((k) => k.startsWith(`${base}#`) && /^\d+$/.test(k.slice(base.length + 1)));
  return `（第 ${grouped ? id.slice(base.length + 1) : same.indexOf(id) + 1} 个）`;
}

/** 引擎在名字前后加空格，两边都是汉字时去掉；挨着字母数字的留着 */
export const tidy = (s: string) => s.replace(/(?<=[\u3400-\u9fff）」：；，、。]) +(?=[\u3400-\u9fff（「])/g, '');

/** 后面紧跟汉字时，字母数字结尾的名字要空一格 */
export const spaced = (name: string) => (/[\w)]$/.test(name) ? `${name} ` : name);

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** 引擎的整句里偶尔夹着内部编号（零件名、孔号、文件名、动作号），换成人看得懂的名称 */
export function forHumans(b: Bundle, text: string, names?: Names): string {
  return tidy(plainWords(quoted(b, laterText(text).replace(/（[^（）]*\.(step|stp)[^（）]*）/gi, ''), names), (p) => (b.assembly.parts[p] ? partLabel(b, p) : undefined)));
}

/** 引擎写好的结论照抄，只把里面的编号换成页面上的叫法。步骤和动作先认：换完只剩数字，后面不会再碰 */
const quoted = (b: Bundle, text: string | undefined, names?: Names) => nameParts(b, nameLots(b, names ? nameSteps(text ?? '', names) : (text ?? '')));

/** 分开装的一摊，说明里只有代号，引擎写「hand 这一摊」：用它最先放好的那个件叫它 */
const nameLots = (b: Bundle, text: string) =>
  text.replace(/(?<![\w.#-])([\w.#-]+) 这一摊/g, (all, name: string) => {
    const base = lotBase(b.assembly, name);
    return base && b.assembly.parts[base] ? `${spaced(partLabel(b, base))}这一摊` : all;
  });

/** 报告里真有的几个编号，长的先认。前面要么是句首，要么是标点 */
export const oneOf = (ids: string[]) => `(?:${ids.sort((x, y) => y.length - x.length).map(esc).join('|')})`;
const AT_START = '(?<=^|[；：，、（])';
/**
 * 零件和孔的内部名换成标签。引擎写的本来就是标签（没写标签的，内部名就是它唯一的名字，照样显示），只在几处固定的说法里带编号：「标签（孔号）」「孔号 在模型里没找到」
 * 「孔号 没有哪根……的销穿过」「零件名：文件有什么问题」。拿说明里的编号去对，不猜它长什么样：引擎不限制写法。
 */
const nameParts = (b: Bundle, text: string): string => swapsIn(b.assembly).reduce((t, [find, put]) => t.replace(find, put), text);
type Swap = [RegExp, (found: string) => string];
const swapsIn = once((assembly): Swap[] => {
  const b = { assembly } as Bundle;
  const { parts, holes = [] } = assembly;
  const out: Swap[] = [];
  const label = new Map(holes.map((h) => [String(h.id), h.label]));
  // 「标签（孔号）」去掉孔号。有一个就在谁的标签里时，这句话说的是谁分不出来，整份都不去，照引擎原句
  const labels = [...Object.values(parts), ...holes].map((x) => x.label);
  const tagged = new Map(holes.flatMap((h) => [h.label, h.id].map((l): [string, string] => [`${l}（${h.id}）`, h.label])));
  if (tagged.size && ![...tagged.keys()].some((t) => labels.some((l) => l.includes(t)))) out.push([new RegExp(oneOf([...tagged.keys()]), 'g'), (t) => tagged.get(t)!]);
  if (holes.length) {
    const id = oneOf([...label.keys()]);
    const each = new RegExp(`(?<=^|、)${id}(?=、|$)`, 'g');
    out.push([new RegExp(`${AT_START}${id}(?:、${id})*(?= (?:在模型里没找到|没有哪根靠这一步对位的销穿过))`, 'g'), (ids) => ids.replace(each, (one) => label.get(one)!)]);
  }
  // 几个零件标签一模一样时，引擎在标签后面加零件名「螺丝 screw#3」：换成第几个
  const alike = new Map(Object.keys(parts).flatMap((k) => (whichOne(parts, k) ? [[`${squeeze(parts[k].label)} ${k}`, partLabel(b, k)]] : [])));
  if (alike.size) out.push([new RegExp(`${oneOf([...alike.keys()])}(?![\\w.#-]) ?`, 'g'), (t) => alike.get(t.trim())!]);
  out.push([new RegExp(`${AT_START}${oneOf(Object.keys(parts))}(?=：(?:缺文件|读不了|文件版本和说明不符|说明里没记文件指纹))`, 'g'), (id) => partLabel(b, id)]);
  return out;
});

/** 步骤号的写法引擎有限制 */
const ID = '[\\w.#-]+';
const STEPS = new RegExp(`第 (${ID}(?:、${ID})*)( ……)? 步`, 'g');
const ONLY = new RegExp(`只查了 ?(?:动作 )?(${ID}(?:、${ID})*)`, 'g');
/** 步骤号、动作号只在引擎固定的两种说法里换：「第 A、B 步」和「只查了 A、B」。别处的字母可能是零件名 */
function nameSteps(text: string, { steps, actions }: Names): string {
  return text
    .replace(ONLY, (all, list: string) => {
      const at = list.split('、').map((id) => actions.get(id)?.n);
      return at.every(Boolean) ? `只查了动作 ${at.join('、')}` : all;
    })
    .replace(STEPS, (all, list: string, more = '') => {
      const ids = list.split('、');
      if (ids.every((id) => steps.has(id))) return `第 ${ids.map((id) => steps.get(id)).join('、')}${more} 步`;
      const at = ids.length === 1 && actions.get(ids[0]);
      return at ? `第 ${at.step} 步动作 ${at.n}` : all;
    })
    .replace(/(步动作 \d+)(?=[\u3400-\u9fff])/g, '$1 ');
}

/** 说明里允许简写：尺寸只写一个数就是「按模型」，孔、零件可以不写标签（引擎拿内部名当标签，这里一样）。这里补全，后面不用再判断 */
function complete(given: RawAssembly): RawAssembly {
  const a = writeOut(given);
  const q = (v: unknown) => (typeof v === 'number' ? { value: v, source: 'model' } : v);
  const sizes = <T extends object>(o: T): T => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, q(v)])) as T;
  const each = <T extends object>(t?: Record<string, T>) => t && Object.fromEntries(Object.entries(t).map(([k, v]) => [k, sizes(v)]));
  return {
    ...a,
    parts: Object.fromEntries(Object.entries(a.parts).map(([k, p]) => [k, { ...p, label: String(p.label ?? '') || k }])),
    steps: a.steps.map((s) => ({ ...s, title: s.title ?? '没写名称' })),
    holes: a.holes?.map((h) => ({ ...h, label: String(h.label ?? '') || String(h.id), diameter: q(h.diameter) as typeof h.diameter })),
    ...(a.standard_parts && { standard_parts: each(a.standard_parts) }),
    ...(a.tools && { tools: each(a.tools) }),
  };
}

/** 没写完整计划时，引擎拿第一个动作的名称当步骤名：说明里没写名称的是动作号，成组的后面还带着「（1/4）」 */
function nameOf(r: PlanRow, known?: boolean): string {
  const first = known ? '' : (r.actions?.[0] ?? '');
  const name = first.endsWith('#1') ? r.name.replace(/（1\/\d+）$/, '') : r.name;
  return [r.id, first.split('#')[0], ...(r.actions ?? [])].includes(name) ? '' : name;
}

export function buildModel(given: Bundle): Model {
  const bundle = { ...given, assembly: complete(given.assembly) };
  const { report, assembly } = bundle;
  const seen = new Map<number, number>();
  const places = new Map<string, Place>();
  const numbers = stepNumbers(report);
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

  const headOf = (item: { id: string; title: string }) => (TITLE[checkOf(item.id)] ?? item.title).split('：')[0].replace(/（.*）$/, '');
  /** 「见 5b.fits」：换成那一条在页面上叫什么；在别的步写明第几步，动作号每步从 1 数，不写会认成这一步的；这一步有几条同名的写明是哪个动作；报告里没有那一条就不说 */
  const seeing = (text: string, here: number, rest: (x: string) => string) => {
    // 先占住位置，别的字换完再填：这里写的已经是页面上的号，不能当成说明里的编号再换一次
    const said: string[] = [];
    const held = text.replace(/（见 ([^（）\s]+)）/g, (_, id: string) => {
      const at = report.items.find((i) => i.id === id);
      if (!at) return '';
      const step = stepOf(at.step, at.plan_step);
      const twins = report.items.filter((i) => stepOf(i.step, i.plan_step) === step && headOf(i) === headOf(at)).length > 1;
      const where = [step !== here && `第 ${step} 步`, (twins || step !== here) && places.has(at.step) && `动作 ${places.get(at.step)!.n} `].filter(Boolean).join('');
      said.push(`（见${where && `${where}的`}「${headOf(at)}」）`);
      return String.fromCharCode(0xe000 + said.length - 1);
    });
    return rest(held).replace(/[\ue000-\uf8ff]/g, (c) => said[c.charCodeAt(0) - 0xe000] ?? c);
  };
  const issues = report.items.map((item): Issue => {
    const kind = fastenerOf(assembly, actionSteps.find((s) => s.id === item.step));
    const say = (text: string) => callIt(assembly, kind, seeing(text, stepOf(item.step, item.plan_step), (x) => forHumans(bundle, x, names)));
    const title = TITLE[checkOf(item.id)] ?? callIt(assembly, kind, item.title);
    const status = toStatus(item.status);
    const [heading, ...rest] = title.split('：');
    const known = item.status === 'pass' || item.status === 'fail' || item.status === 'unchecked';
    return {
      id: item.id,
      check: checkOf(item.id),
      status,
      category: status === 'fail' ? (CATEGORIES.get(item.category) ?? 'other') : null,
      step: stepOf(item.step, item.plan_step),
      action: places.get(item.step)?.n ?? 0,
      title,
      heading,
      sub: rest.join('：'),
      summary: say(item.summary),
      reason:
        status !== 'unchecked' ? ''
        : !known ? '引擎给了一个这个页面不认识的结果，按没查算'
        : say(item.reason || item.summary.replace(/^未查：/, '')) || '引擎没写原因',
      suggestions: item.suggestions
        ?.filter((s) => s.kind === 'no_reprint' || s.kind === 'change_model')
        .map((s) => ({ kind: s.kind as Suggestion['kind'], text: say(s.text), verified: s.verified })),
      unknowns: (item.unknowns ?? []).map((t) => say(t)),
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

  // 结论里也这么叫
  const sayIn = (r: PlanRow, text: string) => {
    const own = actionSteps.filter((s) => s.action === 'insert' && (r.actions ?? []).includes(s.id));
    const kinds = new Set(own.map((s) => fastenerOf(assembly, s)));
    if (kinds.size === 1) return callIt(assembly, [...kinds][0], text);
    // 几种都有的，只换得出是谁的那一句：「底板自攻 1 销的尺寸」
    return own.reduce((t, s) => {
      const name = partLabel(bundle, s.part!);
      return fastenerOf(assembly, s) ? t.replaceAll(`${name}销`, `${name}${fastenerOf(assembly, s)}`).replaceAll(`${name} 销`, `${name} ${fastenerOf(assembly, s)}`) : t;
    }, text);
  };
  const withItems = new Set(issues.map((i) => i.step));
  const plan = (report.plan?.steps ?? []).map((r) => ({
    n: numbers.get(r.id)!,
    // 说明里没写名称时，引擎拿动作号顶上
    name: isDropped(report, r) ? '确认过的步骤，说明里没有了' : nameOf(r, report.plan?.known) || '没写名称',
    desc: r.desc ?? '',
    // 有结果、但条条都没查的，结论里已经说了没查什么
    conclusion: sayIn(r, quoted(bundle, r.conclusion, names)) + (r.reason && !withItems.has(numbers.get(r.id)!) ? `：${forHumans(bundle, r.reason.replace(/^这次只查了第 .+ 步，没选这一步$/, '这次没选这一步').replace('基准里有，这次的说明里没有', '确认过的要求里有这一步，这次的说明里没有'), names)}` : ''),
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
    fixing: bundle.version?.fixing ?? '',
    issues,
    actions,
    steps,
    planKnown: !!report.plan?.known,
    codeNames: [...Object.values(given.assembly.parts), ...(given.assembly.holes ?? [])].some((x) => !x.label),
    firstLine: quoted(bundle, report.verdict?.first_line, names),
    agreed: agreedOf(report),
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
