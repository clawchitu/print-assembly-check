// 两份报告按检查项对齐，和两版要求的差别。
import { detailOf, fitName, playText } from './detail';
import { type Issue, type Model, issuesOf, partLabel as labelIn, shortLabel, spaced, unseenActions } from './model';
import type { Bundle, RawAssembly } from './types';

export type Group = 'changed' | 'appeared' | 'remains' | 'solved' | 'unchecked' | 'always_pass';
export interface Pair {
  id: string;
  group: Group;
  left: Issue | null;
  right: Issue | null;
  /** 拿来显示标题的那一边 */
  show: Issue;
  affected: boolean;
  /** 要求变了、原来没查时的附注 */
  note: string;
}

export const GROUPS: Group[] = ['changed', 'appeared', 'remains', 'solved', 'unchecked', 'always_pass'];
export const GROUP_LABEL: Record<Group, string> = {
  changed: '要求变了',
  appeared: '新冒出来',
  remains: '还在',
  solved: '解决了',
  unchecked: '未查',
  always_pass: '一直通过',
};

export function comparePairs(left: Model, right: Model, step: number): Pair[] {
  const L = new Map(issuesOf(left, step).map((i) => [i.id, i]));
  const R = new Map(issuesOf(right, step).map((i) => [i.id, i]));
  const ids = [...new Set([...R.keys(), ...L.keys()])];
  const changes = requirementChanges(left, right);
  return ids.map((id) => {
    const l = L.get(id) ?? null;
    const r = R.get(id) ?? null;
    const show = (r ?? l)!;
    const group = groupOf(l, r);
    const mine = changes.filter((c) => affects(c, right, show) || affects(c, left, show));
    const before = group === 'appeared' && l?.status !== 'pass' ? (l ? '原来那版没查这一项，不能说是这次改坏的，但一样要处理。' : '原来那版没有这一项，不能说是这次改坏的，但一样要处理。') : '';
    if (!mine.length) return { id, group, left: l, right: r, show, note: before, affected: false };
    const what = mine.map((c) => c.short).join('；');
    // 要求也改了的，不算解决（和引擎的对比同一条规矩）：是零件修好了还是要求放松了，从两份报告分不出来
    if (group === 'solved') {
      const why = sameFiles(left, right) ? '零件没改，这条是要求改了才过的' : '零件和要求都改了，用新要求把原来那版也查一遍，才知道算不算修好';
      return { id, group: 'changed', left: l, right: r, show, note: `不算解决：${why}（${what}）。`, affected: true };
    }
    const note = group === 'appeared' && sameFiles(left, right) ? `要求改了以后才有：${what}。` : `这一处的要求也改了：${what}。`;
    return { id, group, left: l, right: r, show, note: before + note, affected: true };
  });
}

function groupOf(l: Issue | null, r: Issue | null): Group {
  // 新版里没有这一项、没查：不能算解决
  if (!r || r.status === 'unchecked') return 'unchecked';
  // 以前没查、现在不通过也放这组：一样要处理，不能埋在「未查」里
  if (r.status === 'fail') return l?.status === 'fail' ? 'remains' : 'appeared';
  if (!l || l.status === 'unchecked') return 'unchecked';
  return l.status === 'fail' ? 'solved' : 'always_pass';
}

/** 不能放在一起比的原因；能比返回空串 */
export function incomparable(left: Model, right: Model): string {
  const [a, b] = [left.bundle.report, right.bundle.report];
  if (a.package.name !== b.package.name) return '这两份报告查的不是同一套零件，没法对比。';
  if (a.schema !== b.schema || a.engine !== b.engine || !same(a.versions, b.versions)) return '两份报告是不同版本的引擎查的，规则可能不一样，不能直接对比。用同一版重查一遍再比。';
  return '';
}

// ───────── 要求变了 ─────────

export interface Requirement {
  /** 整行：哪一项、原来、现在 */
  text: string;
  /** 附注里用的短说法 */
  short: string;
  /** 能定位到的孔；null 是整份说明都受影响 */
  hole: string | null;
}

const SOURCE: Record<string, string> = { measured: '实测', drawing: '图纸', model: '模型', estimated: '估的' };
export const sourceName = (s: unknown): string => (typeof s === 'string' ? (SOURCE[s] ?? '没写清来源') : '没写来源');
const same = (a: unknown, b: unknown) => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b));
const sorted = (v: any): any =>
  Array.isArray(v) ? v.map(sorted) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, sorted(v[k])])) : v;
/** 只是给人看的字，改了不算改要求 */
const WORDS = new Set(['label', 'name', 'title', 'note', 'id']);
const strip = (v: any): any =>
  Array.isArray(v) ? v.map(strip) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).filter(([k]) => !WORDS.has(k)).map(([k, x]) => [k, strip(x)])) : v;
const show = (v: any): string =>
  v === undefined || v === null ? '没写'
  : typeof v === 'object' && 'value' in v ? `${v.value}${v.range ? `（${v.range[0]}～${v.range[1]}）` : ''}，${sourceName(v.source)}`
  : String(v);

const partIn = (a: RawAssembly, p: string) => labelIn({ assembly: a } as Bundle, p);
const HOLE_KEY: Record<string, string> = { purpose: '用途', diameter: '孔径', from: '起点', to: '终点', part: '所在零件' };
const SIZE_KEY: Record<string, string> = { diameter: '直径', length: '长度', reach: '能伸多长', tip_chamfer: '倒角' };
const STEP_KEY: Record<string, string> = {
  action: '做法', part: '零件', through: '要穿过的孔', for_holes: '要对准的孔', axis: '插入的方向和位置', approach_mm: '从多高开始插',
  aligned_by: '靠哪一步对位', removal_tool: '拆卸工具', secured_by: '靠什么固定',
};

/**
 * 两份说明里人定的要求哪里不一样。除了给人看的字，写了的都比，不挑字段：漏比一项，只改说明就过了的会被当成修好。
 * 跟着模型走的（孔径、孔的位置）在零件文件也换了时算改设计，不算改要求。多出来的零件、孔不算：查得更多不是放松。
 */
export function requirementChanges(left: Model, right: Model): Requirement[] {
  const [a, b] = [left.bundle.assembly, right.bundle.assembly];
  const out: Requirement[] = [];
  const add = (hole: string | null, what: string, from: string, to: string, tail = '') =>
    out.push({ hole, text: `${what}：${from} → ${to}${tail}`, short: `${what}从${from}改成${to}` });
  const say = (text: string) => out.push({ hole: null, text, short: text });
  const keys = (x: object, y: object) => [...new Set([...Object.keys(x), ...Object.keys(y)])];

  for (const h of a.holes ?? []) {
    const n = b.holes?.find((x) => x.id === h.id);
    if (!n) {
      add(h.id, `${h.label}孔`, '要查', '说明里没有了');
      continue;
    }
    const moved = a.parts[h.part]?.sha256 !== b.parts[n.part]?.sha256;
    const [x, y]: [any, any] = [strip(h), strip(n)];
    for (const k of keys(x, y)) {
      if (same(x[k], y[k])) continue;
      if (k === 'fit') {
        const [d0, d1] = [h.diameter?.value, n.diameter?.value];
        const size = d0 !== undefined && d1 !== undefined && d0 !== d1 ? `（Ø${d0.toFixed(1)} → Ø${d1.toFixed(1)}）` : '';
        add(h.id, `${h.label}孔`, fitName(h.fit), fitName(n.fit), `${size}，${moved ? '零件模型也跟着改了' : '零件模型没有改'}`);
      } else if (moved && (k === 'from' || k === 'to' || (k === 'diameter' && same({ ...x[k], value: 0 }, { ...y[k], value: 0 }) && x[k]?.source === 'model'))) {
        continue;
      } else if (k === 'part') {
        add(h.id, `${h.label}孔的所在零件`, partIn(a, h.part), partIn(b, n.part));
      } else if (k === 'from' || k === 'to') {
        const text = `${h.label}孔在说明里的${HOLE_KEY[k]}改了`;
        out.push({ hole: h.id, text, short: text });
      } else add(h.id, `${h.label}孔的${HOLE_KEY[k] ?? '写法'}`, show(x[k]), show(y[k]));
    }
  }

  if (!same(a.fit_rules, b.fit_rules)) say('紧配合、滑配合的判定界限改了');
  for (const [table, word] of [['standard_parts', '标准件'], ['tools', '工具']] as const) {
    for (const [k, p] of Object.entries(a[table] ?? {}) as [string, any][]) {
      const n: any = (b[table] as any)?.[k];
      const name = p.label ?? word;
      if (!n) {
        say(`${word}「${name}」说明里没有了，或换了一种`);
        continue;
      }
      const [x, y] = [strip(p), strip(n)];
      for (const d of keys(x, y)) if (!same(x[d], y[d])) add(null, `${name}的${SIZE_KEY[d] ?? '尺寸'}`, show(x[d]), show(y[d]));
    }
  }
  for (const [k, p] of Object.entries(a.parts)) {
    const n = b.parts[k];
    const name = shortLabel(p.label);
    if (!n) say(`说明里没有「${name}」了`);
    else if (p.kind !== n.kind || p.spec !== n.spec) say(`「${name}」的种类或规格改了`);
  }

  // 动作：前后次序也算，先装后装会改变查的时候装着哪些件
  const [s, t] = [a.steps, b.steps];
  for (const x of s) {
    const y: any = t.find((z) => z.id === x.id);
    const what = x.action === 'state' ? '开始时' : `动作「${x.title}」`;
    if (!y) {
      say(`${what}${x.action === 'state' ? '装着哪些件' : ''}，说明里没有了`);
      continue;
    }
    const [u, v]: [any, any] = [strip(x), strip(y)];
    for (const k of keys(u, v)) {
      if (k === 'installed') {
        const gone = ((u[k] ?? []) as string[]).filter((p) => !(v[k] ?? []).includes(p));
        if (gone.length) say(`开始时装着的件里少了${gone.map((p) => `「${partIn(a, p)}」`).join('')}`);
        // 新加的零件算改设计；原来就有、现在说成开始时已经装好的，算改要求
        const more = ((v[k] ?? []) as string[]).filter((p) => a.parts[p] && !(u[k] ?? []).includes(p));
        if (more.length) say(`开始时装着的件里多了${more.map((p) => `「${partIn(a, p)}」`).join('')}`);
      } else if (!same(u[k], v[k])) say(`${what}的${STEP_KEY[k] ?? '写法'}改了`);
    }
  }
  for (const y of t) if (!s.some((x) => x.id === y.id) && (!y.part || a.parts[y.part])) say(`说明里多了动作「${y.title}」`);
  const order = (x: RawAssembly, y: RawAssembly) => x.steps.map((z) => z.id).filter((id) => y.steps.some((z) => z.id === id));
  if (!same(order(a, b), order(b, a))) say('动作的先后改了');
  return out;
}

const actionOf = (m: Model, i: Issue) => m.actions.find((x) => x.raw.id === i.raw.step)?.raw;

/** 孔的要求改了，要穿过它、对准它的动作，每一项都算受影响；别的改动算全都受影响。宁可多标，不漏标 */
function affects(c: Requirement, m: Model, i: Issue): boolean {
  if (i.status === 'unchecked') return false;
  if (c.hole === null) return true;
  const a = actionOf(m, i);
  // 扶着的件，同一根销穿过它的每一段孔都要对得上，不管 for_holes 列没列
  const part = m.bundle.assembly.holes?.find((h) => h.id === c.hole)?.part;
  return !a || [...(a.through ?? []), ...(a.for_holes ?? [])].includes(c.hole) || (!!part && a.part === part);
}

/** 两版的零件文件是不是一个都没换。挡路的件换了也算换 */
function sameFiles(left: Model, right: Model): boolean {
  const [a, b] = [left.bundle.assembly.parts, right.bundle.assembly.parts];
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].every((p) => !!a[p]?.sha256 && a[p].sha256 === b[p]?.sha256);
}

/** 顶上那句：能指到具体几条的只说那几条，指不到的才说整页只供参考 */
export function requirementNotice(changes: Requirement[], pairs: Pair[]): string {
  if (!changes.length) return '';
  if (changes.some((c) => c.hole === null)) return '两版的要求不一样，下面的对比只供参考。';
  const n = pairs.filter((p) => p.affected).length;
  return `两版有 ${changes.length} 处要求不一样，${n ? `受影响的 ${n} 条已标出，其余对比不受影响` : '没有影响到下面的结果'}。`;
}

// ───────── 一条里写什么 ─────────

/** 原来 → 现在，一句话 */
export function pairText(p: Pair, left: Model, right: Model): string {
  const { left: l, right: r } = p;
  if (p.group === 'unchecked') {
    const side = (i: Issue | null, name: string) =>
      !i ? `${name}没有这一项` : i.status === 'unchecked' ? `${name}没查：${i.reason}` : `${name}${i.status === 'pass' ? '通过' : '不通过'}`;
    if (l?.status === 'unchecked' && r?.status === 'unchecked') return l.reason === r.reason ? `两版都没查：${r.reason}` : `两版都没查。${versionName(left, 'left')}：${l.reason}；${versionName(right, 'right')}：${r.reason}`;
    return `${side(l, spaced(versionName(left, 'left')))}；${side(r, spaced(versionName(right, 'right')))}`;
  }
  if (p.group === 'solved' || p.group === 'changed') {
    const [a, b] = [l?.raw.details, r?.raw.details];
    if (p.show.check === 'locating' && a?.play && b?.play) return `不扶能跑 ${playText(a.play)} → 最多 ${playText(b.play)}`;
    if (p.show.check === 'press' && a?.tight_layers && b?.tight_layers) return `${a.tight_layers.length} 处紧配合 → ${b.tight_layers.length} 处`;
  }
  if (p.show.status === 'fail') return detailOf(r ? right : left, p.show).short;
  return p.show.summary;
}

/** 没写版本名时按位置叫，不把编号当名字 */
export const versionName = (m: Model, side: 'left' | 'right') => (m.versionKnown ? m.version : side === 'left' ? '左边那版' : '右边那版');

/** 哪些步骤两版都查了、有没有只查了一边的 */
export function compareCoverage(left: Model, right: Model): { steps: number[]; text: string } {
  const of = (m: Model) => m.steps.filter((s) => s.checked).map((s) => s.n);
  const [a, b] = [of(left), of(right)];
  const steps = [...new Set([...a, ...b])].sort((x, y) => x - y);
  const list = (x: number[]) => (x.length ? `第 ${x.join('、')} 步` : '一步都没查');
  const seen = same(a, b) ? `两版都只查了${list(a)}` : `${spaced(versionName(left, 'left'))}查了${list(a)}，${spaced(versionName(right, 'right'))}查了${list(b)}`;
  // 一步里只查了几个动作的，也要说
  const holes = steps.flatMap((n) => {
    const gap = [...new Set([...unseenActions(left, n), ...unseenActions(right, n)])].filter(() => a.includes(n) || b.includes(n)).sort((x, y) => x - y);
    return gap.length ? [`第 ${n} 步的动作 ${gap.join('、')} 没查全`] : [];
  });
  const who = [seen, ...holes].join('，');
  if (!left.planKnown || !right.planKnown) return { steps, text: `${who}，报告里没有的步骤都没查` };
  const rest = right.steps.filter((s) => !steps.includes(s.n)).length;
  if (!rest && same(a, b) && !holes.length) return { steps, text: '' };
  return { steps, text: rest ? `${who}，其余 ${rest} 步未查` : who };
}

