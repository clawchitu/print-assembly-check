// 两份报告按检查项对齐，和两版要求的差别。
import { detailOf, fitName, playText } from './detail';
import { type Issue, type Model, issuesOf } from './model';
import type { Quantity, RawAssembly } from './types';

export type Group = 'changed' | 'appeared' | 'remains' | 'solved' | 'unchecked' | 'always_pass';
export interface Pair {
  id: string;
  group: Group;
  left: Issue | null;
  right: Issue | null;
  /** 拿来显示标题的那一边 */
  show: Issue;
  /** 这条受要求变化影响时的附注 */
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
    if (!mine.length) return { id, group, left: l, right: r, show, note: '' };
    const what = mine.map((c) => c.short).join('；');
    // 零件一点没动，只改了要求就过了：不是修好
    if (group === 'solved' && sameFiles(left, right, show)) {
      return { id, group: 'changed', left: l, right: r, show, note: `不算修好：零件没改，这条是要求改了才过的（${what}）。` };
    }
    const note =
      group === 'solved' ? `这一处的要求也改了：${what}。这个改动有人认可，才算真解决。`
      : group === 'appeared' && sameFiles(left, right, show) ? `要求改了以后才有：${what}。`
      : `这一处的要求也改了：${what}。`;
    return { id, group, left: l, right: r, show, note };
  });
}

function groupOf(l: Issue | null, r: Issue | null): Group {
  // 新版里没有这一项，或任一边没查：都不能算解决
  if (!r || r.status === 'unchecked') return 'unchecked';
  if (r.status === 'fail') return l?.status === 'fail' ? 'remains' : l?.status === 'unchecked' ? 'unchecked' : 'appeared';
  if (!l || l.status === 'unchecked') return 'unchecked';
  return l.status === 'fail' ? 'solved' : 'always_pass';
}

/** 不能放在一起比的原因；能比返回空串 */
export function incomparable(left: Model, right: Model): string {
  const [a, b] = [left.bundle.report, right.bundle.report];
  if (a.package.name !== b.package.name) return '这两份报告查的不是同一套零件，没法对比。';
  if (a.schema !== b.schema || a.engine !== b.engine) return '两份报告是不同版本的引擎查的，规则可能不一样，不能直接对比。用同一版重查一遍再比。';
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
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const quantity = (q?: Quantity) => (q ? `${q.value}${q.range ? `（${q.range[0]}～${q.range[1]}）` : ''}，${sourceName(q.source)}` : '没写');

/** 只比人定的要求：孔的配合和用途、判定界限、尺寸来源、工具、要查的动作。孔挪了位置、多了零件是改设计，不算。 */
export function requirementChanges(left: Model, right: Model): Requirement[] {
  const [a, b] = [left.bundle.assembly, right.bundle.assembly];
  const out: Requirement[] = [];
  const add = (hole: string | null, what: string, from: string, to: string, tail = '') =>
    out.push({ hole, text: `${what}：${from} → ${to}${tail}`, short: `${what}从${from}改成${to}` });

  const B = new Map((b.holes ?? []).map((h) => [h.id, h]));
  for (const h of a.holes ?? []) {
    const n = B.get(h.id);
    B.delete(h.id);
    if (!n) {
      add(h.id, `${h.label}孔`, '要查', '说明里没有了');
      continue;
    }
    if (h.fit !== n.fit) {
      const [d0, d1] = [h.diameter?.value, n.diameter?.value];
      const size = d0 !== undefined && d1 !== undefined && d0 !== d1 ? `（Ø${d0.toFixed(1)} → Ø${d1.toFixed(1)}）` : '';
      const moved = a.parts[h.part]?.sha256 !== b.parts[n.part]?.sha256;
      add(h.id, `${h.label}孔`, fitName(h.fit), fitName(n.fit), `${size}，${moved ? '零件模型也跟着改了' : '零件模型没有改'}`);
    } else if (h.purpose !== n.purpose) add(h.id, `${h.label}孔的用途`, h.purpose ?? '没写', n.purpose ?? '没写');
    if (h.diameter?.source !== n.diameter?.source) add(h.id, `${h.label}孔径的来源`, sourceName(h.diameter?.source), sourceName(n.diameter?.source));
  }
  for (const h of B.values()) add(h.id, `${h.label}孔`, '说明里没有', '要查');

  if (!same(a.fit_rules, b.fit_rules)) out.push({ hole: null, text: '紧配合、滑配合的判定界限改了', short: '判定界限改了' });
  for (const [k, p] of Object.entries(a.standard_parts ?? {})) {
    const n = b.standard_parts?.[k];
    const name = p.label ?? '标准件';
    if (!n) continue;
    if (!same(p.diameter, n.diameter)) add(null, `${name} 的直径`, quantity(p.diameter), quantity(n.diameter));
    if (!same(p.length, n.length)) add(null, `${name} 的长度`, quantity(p.length), quantity(n.length));
  }
  for (const [k, t] of Object.entries(a.tools ?? {})) {
    const n = b.tools?.[k];
    const name = t.label ?? '工具';
    if (!n) continue;
    if (!same(t.diameter, n.diameter)) add(null, `${name} 的直径`, quantity(t.diameter), quantity(n.diameter));
    if (!same(t.reach, n.reach)) add(null, `${name} 能伸多长`, quantity(t.reach), quantity(n.reach));
  }
  if (!same(actions(a), actions(b))) out.push({ hole: null, text: '要查的动作不一样了', short: '要查的动作改了' });
  return out;
}
const actions = (x: RawAssembly) => x.steps.filter((s) => s.action !== 'state').map((s) => [s.id, s.action, s.part, s.through, s.for_holes, s.axis?.dir]);

const actionOf = (m: Model, i: Issue) => m.actions.find((x) => x.raw.id === i.raw.step)?.raw;

/** 孔的配合只管「每层配合」和「压不压得动」；用途、来源也归到这两项 */
function affects(c: Requirement, m: Model, i: Issue): boolean {
  if (i.status === 'unchecked') return false;
  if (c.hole === null) return true;
  return (i.check === 'press' || i.check === 'fits') && !!actionOf(m, i)?.through?.includes(c.hole);
}

/** 这个动作牵涉到的零件，两版是不是同一个文件 */
function sameFiles(left: Model, right: Model, i: Issue): boolean {
  const names = (m: Model) => {
    const a = actionOf(m, i);
    const holes = [...(a?.through ?? []), ...(a?.for_holes ?? [])].map((id) => m.bundle.assembly.holes?.find((h) => h.id === id)?.part);
    return [a?.part, ...holes].filter((x): x is string => !!x);
  };
  const all = [...new Set([...names(left), ...names(right)])];
  return all.length > 0 && all.every((p) => {
    const [x, y] = [left.bundle.assembly.parts[p]?.sha256, right.bundle.assembly.parts[p]?.sha256];
    return !!x && x === y;
  });
}

/** 顶上那句：能指到具体几条的只说那几条，指不到的才说整页只供参考 */
export function requirementNotice(changes: Requirement[], pairs: Pair[]): string {
  if (!changes.length) return '';
  if (changes.some((c) => c.hole === null)) return '两版的要求不一样，下面的对比只供参考。';
  const n = pairs.filter((p) => p.note).length;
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
/** 后面紧跟汉字时，字母数字结尾的名字要空一格 */
export const spaced = (name: string) => (/[\w)]$/.test(name) ? `${name} ` : name);

/** 哪些步骤两版都查了、有没有只查了一边的 */
export function compareCoverage(left: Model, right: Model): { steps: number[]; text: string } {
  const of = (m: Model) => m.steps.filter((s) => s.checked).map((s) => s.n);
  const [a, b] = [of(left), of(right)];
  const steps = [...new Set([...a, ...b])].sort((x, y) => x - y);
  const list = (x: number[]) => (x.length ? `第 ${x.join('、')} 步` : '一步都没查');
  const who = same(a, b) ? `两版都只查了${list(a)}` : `${spaced(versionName(left, 'left'))}查了${list(a)}，${spaced(versionName(right, 'right'))}查了${list(b)}`;
  if (!left.planKnown || !right.planKnown) return { steps, text: `${who}，报告里没有的步骤都没查` };
  const rest = right.steps.filter((s) => !steps.includes(s.n)).length;
  if (!rest && same(a, b)) return { steps, text: '' };
  return { steps, text: rest ? `${who}，其余 ${rest} 步未查` : who };
}

