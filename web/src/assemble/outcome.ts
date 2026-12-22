// 引擎查完一步回来的东西 → 页面上写什么。没有报告、看不懂、缺东西的都算没查。
import { gistOf, shortWord } from '../model/gist';
import { MARK_LABEL, type Mark, type Model, buildModel, severity } from '../model/model';
import { BASE } from './ask';
import type { State } from './checker';
import type { Checked, Hole } from './service';
import { dia } from './words';

/** 引擎说「没法按整圆判」的孔（有缺口的，或者不是圆柱面画的）：改说明、重新答都消不掉，要人自己看。「件/哪个孔」 */
export function gapped(got: Checked): string[] {
  const all = got.report?.items.flatMap((i) => (i.id.endsWith('.holes') && (i.plan_step ?? i.step) === got.step ? (i.details as { holes?: { hole?: unknown; problems?: unknown }[] } | null)?.holes ?? [] : [])) ?? [];
  return all.filter((h) => Array.isArray(h.problems) && h.problems.some((p) => /没法按整圆判/.test(String(p)))).map((h) => String(h.hole).replace(/~.*/, ''));
}

export interface Outcome {
  mark: Mark;
  /** null：这一步没有报告 */
  model: Model | null;
  text: string;
  /** 里面还有没查的：空隙小也好，都不能说「能装」 */
  open: boolean;
  /** 靠了几处猜的 */
  guessed: number;
  /** 人说了靠它定位、所以没判的：和哪个件之间，量到空多少 */
  waived: { part: string; gap: number | null }[];
}
const waivedIn = (details: unknown): Outcome['waived'] => {
  const all = (details as { located_by?: unknown } | null)?.located_by;
  return Array.isArray(all) ? all.filter((x) => typeof x?.part === 'string').map((x) => ({ part: x.part, gap: typeof x.gap_mm === 'number' ? x.gap_mm : null })) : [];
};
const seen = new WeakMap<Checked, Outcome>();
export function outcomeOf(got: Checked): Outcome {
  if (!seen.has(got)) seen.set(got, read(got));
  return seen.get(got)!;
}
type At = Pick<Hole, 'instance' | 'feature' | 'drawn_diameter' | 'named'>;
/** 一根销穿过的几个孔叫什么。同一个件上粗细一样的分不出来，按先后数；认不准的引擎列在最后，不跟着数 */
export function holeNames(holes: At[], nameOf: (id: string) => string): Map<string, string> {
  const plain = holes.map((h) => `${nameOf(h.instance)} 的孔 ${dia(h.drawn_diameter)}${h.named === false ? '（认不准的）' : ''}`);
  return new Map(holes.map((h, i) => {
    const same = plain.flatMap((p, j) => (p === plain[i] ? [j] : []));
    return [`${h.instance}/${h.feature}`, same.length > 1 ? h.named === false ? `${plain[i].slice(0, -1)}，第 ${same.indexOf(i) + 1} 个）` : `${plain[i]}（先后第 ${same.indexOf(i) + 1} 个）` : plain[i]];
  }));
}

/** 检查程序退回时的话：件号换成名字；里面有字段名的是写给程序看的，不给人看 */
export function plainWords(s: string, nameOf: (id: string) => string): string {
  const ref = /(?<![\w/-])(?:i|own-)\d+(?:\/[hsp]\d+)?(?![\w/])/g;
  // 换名字以前看：名字是人起的，里面有什么词都行
  if (/\b(?:way|fits|hold|place|insert|shaft|state|instances?|steps?|from|kind|schema|h\d+|s\d+)\b/.test(s.replace(ref, ''))) return '';
  return s.replace(/(?<![\w/-])((?:i|own-)\d+)\/[hsp]\d+/g, (_, id: string) => `${nameOf(id)} 的一处`).replace(/(?<![\w/-])(?:i|own-)\d+(?![\w/])/g, (id) => nameOf(id));
}

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
/** 引擎的话里，孔写的是「件号 的 特征号」「标签 特征号」「件号/特征号」：换成人看得懂的叫法。方向写的是一串坐标，换成一句话 */
function humanly({ report, assembly, holes }: Checked): Pick<Checked, 'report' | 'assembly'> {
  const label = (id: string) => assembly!.parts[id]?.label || '一个件';
  const mine = holeNames(holes, label);
  const all = (assembly!.holes ?? []).map((h) => {
    const [, feature = ''] = /\/([^~]+)/.exec(String(h.id)) ?? [];
    const d = typeof h.diameter === 'number' ? h.diameter : h.diameter?.value;
    return { h, feature, name: mine.get(`${h.part}/${feature}`) ?? `${label(h.part)} 的孔${d ? ` ${dia(d)}` : ''}` };
  });
  // 两个孔同名的，光看名字分不出是哪个：不换
  const twice = (label: unknown) => all.some((a) => a.h.label === label && a.name !== all.find((b) => b.h.label === label)!.name);
  const put = new Map(all.flatMap(({ h, feature, name }) => [`${h.part} 的 ${feature}`, `${h.label}（${h.id}）`, ...(twice(h.label) ? [] : [`${h.label}`]), `${h.id}`, `${h.part}/${feature}`].map((k): [string, string] => [k, name])));
  const find = put.size ? new RegExp(`(?<![\\w.#-])(?:${[...put.keys()].sort((a, b) => b.length - a.length).map(esc).join('|')})(?![\\w~.#-])`, 'g') : null;
  const ids = new RegExp(`（(${Object.keys(assembly!.parts).map(esc).join('|')})）`, 'g');
  const bare = new RegExp(`(?<![\\w/.-])(${Object.keys(assembly!.parts).filter((k) => /^(?:i|own-)\d+$/.test(k)).map(esc).join('|') || '(?!)'})(?![\\w/.-])`, 'g');
  const say = (s: string) => (find ? s.replace(find, (k) => put.get(k)!) : s).replace(/（-?[\d.]+(?:, ?-?[\d.]+){2}）\s*方向/g, '另一个方向').replace(/[+−-][XYZ] ?方向/g, '另一个方向')
    .replace(/要在 through 里补上，不然/, '还没点名，').replace(/在说明里写进 located_by（[^（）]*）/g, '点下面「和它之间的空不判」')
    .replace(/写明靠 .+? 定位；是两个齿轮的齿咬在一起的，写明它们是一对/g, '点下面「和它之间的空不判」；两个齿轮咬在一起的也这样点').replace(ids, (_, id: string) => `（${label(id)}）`).replace(bare, label);
  // 只换给人看的字段，编号、件号留着：页面要靠它们对
  const TEXT = new Set(['title', 'summary', 'reason', 'text', 'conclusion', 'unknowns', 'label', 'headline', 'message']);
  const walk = (x: any, text = false): any =>
    typeof x === 'string' ? (text ? say(x) : x) : Array.isArray(x) ? x.map((v) => walk(v, text)) : x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).map(([k, v]) => [k, walk(v, TEXT.has(k))])) : x;
  const said = walk(report);
  // 有一处没判的，不能和全查过的写得一样
  const items = said.items.map((i: { title: string; details?: unknown }) => {
    const free = waivedIn(i.details);
    return free.length ? { ...i, title: `${i.title}（和 ${free.map((w) => label(w.part)).join('、')} 之间的空不判）` } : i;
  });
  return {
    // 备注里列着猜的几处，写的是字段名；页面自己有一张能改的
    report: { ...said, items, notes: (report!.notes ?? []).filter((n) => !/steps\./.test(n)).map(say) },
    assembly: { ...assembly!, holes: all.map(({ h, name }) => ({ ...h, label: name })) },
  };
}

/** 还缺东西的、有孔等人点名的，查出来的都过了也不能写通过。引擎自己多半也报未查，这里再保一道：页面写了「没答就是未查」 */
export const lacks = (got: Checked) => got.missing.some((m) => m.step === got.step) || got.holes.some((h) => h.named === false) || !!got.skipped?.length;
const NONE: Outcome = { mark: 'unchecked', model: null, text: MARK_LABEL.unchecked, open: true, guessed: 0, waived: [] };
function read(got: Checked): Outcome {
  if (!got.report || !got.assembly) return NONE;
  let model: Model;
  try {
    const { report: said, assembly } = humanly(got);
    // 底座那一步没有动作，页面也没有它的号：留着会把后面的步都重新编号
    const plan = said!.plan && { ...said!.plan, steps: said!.plan.steps.filter((r) => r.id !== BASE) };
    const report = { ...said!, plan };
    model = buildModel({ id: got.key, report, assembly: assembly!, meshes: {} });
  } catch {
    return NONE;
  }
  const n = Number(got.step);
  const step = model.steps.find((s) => s.n === n);
  const g = gistOf(model, n, lacks(got));
  const { mark } = g;
  return { mark, model, text: shortWord(model, n, mark), open: mark === 'unchecked' || g.open !== '',
    // 一项都没查成的，没有靠猜的结论
    guessed: step?.checked ? got.guessed.length : 0, waived: got.report.items.filter((i) => i.step === got.step).flatMap((i) => waivedIn(i.details)) };
}

/** 这一步现在的记号和两三个字：步骤轨、零件清单、念出来的都用它 */
export function brief(s: State | null): Pick<Outcome, 'text' | 'open' | 'guessed' | 'waived'> & { mark: Mark | 'busy' } {
  if (s?.at === 'busy') return { mark: 'busy', text: '正在查', open: true, guessed: 0, waived: [] };
  if (s?.at === 'done') return outcomeOf(s.got);
  return NONE;
}
/** 结论打了什么折扣：「1 处不判，有猜的」。没有就是空的。几处猜的、是哪几处，点开细节看 */
export const doubtsOf = (b: Pick<Outcome, 'guessed' | 'waived'>) => [b.waived.length && `${b.waived.length} 处不判`, b.guessed && '有猜的'].filter(Boolean).join('，');
/** 连着折扣一起说 */
export const fullText = (b: ReturnType<typeof brief>, by = '，') => [b.text, doubtsOf(b)].filter(Boolean).join(by);

export type Now = ReturnType<typeof brief>;
/** 顶上那一句：拼了几步，只说最重的一件事。没查完的不说「能装」 */
export function stateText(all: Now[]): string {
  const n = all.length;
  const at = (f: (a: Now) => boolean) => all.flatMap((a, i) => (f(a) ? [i + 1] : []));
  const bad = [...all].filter((a) => a.mark !== 'busy' && a.mark !== 'low_margin' && severity(a.mark) < severity('unchecked')).sort((a, b) => severity(a.mark as Mark) - severity(b.mark as Mark))[0];
  if (bad) return `拼了 ${n} 步：第 ${at((a) => a.text === bad.text).join('、')} 步${bad.text}`;
  const [busy, open, small] = [at((a) => a.mark === 'busy'), at((a) => a.mark === 'unchecked'), at((a) => a.mark === 'low_margin')];
  if (all.every((a) => a.text === MARK_LABEL.unchecked)) return `拼了 ${n} 步，都没查`;
  if (busy.length) return `拼了 ${n} 步，正在查第 ${busy.join('、')} 步`;
  const tight = small.length ? `${small.length} 步${all[small[0] - 1].text}` : '';
  if (open.length) {
    const none = at((a) => a.text === MARK_LABEL.unchecked).length;
    return `拼了 ${n} 步，${[tight || '查过的没问题', open.length > none && `${open.length - none} 步没查完`, none && `${none} 步没查`].filter(Boolean).join('，')}`;
  }
  // 空隙小的那几步里还有没查的，就不说「能装」
  if (all.some((a) => a.open)) return small.length === n ? `拼了 ${n} 步：${n > 1 ? '都' : ''}${all[0].text}` : `拼了 ${n} 步，${tight || '还有没查的'}`;
  return `拼了 ${n} 步，都能装${tight && `，${tight}`}`;
}
/** 各有几步，和头一个是第几步 */
export function countNow(all: Now[]): { now: Now; n: number; at: number }[] {
  const by = new Map<string, { now: Now; n: number; at: number }>();
  all.forEach((now, i) => by.set(now.text, { now, at: i + 1, ...by.get(now.text), n: (by.get(now.text)?.n ?? 0) + 1 }));
  return [...by.values()].sort((a, b) => (a.now.mark === 'busy' ? 99 : severity(a.now.mark)) - (b.now.mark === 'busy' ? 99 : severity(b.now.mark)));
}
/** 等整套装完才能判的，每一步都有：整页只说一次 */
export const waitsForAll = (model: Model | null) => !!model?.issues.some((i) => i.check === 'held' && i.status === 'unchecked' && /等整套装完/.test(i.reason));
