// 两版对比。归到哪一组、要求变没变、要不要停下来，都照引擎 `pac compare --json` 写的（见 docs/report-format.md「对比两份报告」），
// 页面不自己比；这里只换成人话，并核对结果和两份报告对得上。
import { detailOf, playText } from './detail';
import { CATEGORY_LABEL, type Issue, type Model, spaced, stepNumbers, unseenActions } from './model';
import { changeText } from './requirements';
import type { Change } from './types';
import { same } from './words';

export type Group = 'changed' | 'appeared' | 'remains' | 'solved' | 'unchecked' | 'always_pass';
export interface Pair {
  id: string;
  /** 新版里的第几步；新版没有的按旧版 */
  step: number;
  group: Group;
  left: Issue | null;
  right: Issue | null;
  /** 拿来显示标题的那一边 */
  show: Issue;
  /** 用到的要求也改了 */
  affected: boolean;
  /** 附注：是不是这次改坏的、要求变没变 */
  note: string;
}

interface RawPair {
  id: string;
  marks?: string[];
  /** 用到的要求里变了的几条 */
  requirements?: string[];
}
export interface RawCompare {
  base: string;
  head: string;
  comparable: boolean;
  new?: RawPair[];
  still?: RawPair[];
  resolved?: RawPair[];
  requirement_changed?: RawPair[];
  unchecked?: RawPair[];
  always_pass?: (RawPair | string)[];
  coverage_change?: { dropped_steps?: string[]; dropped_items?: string[] } | null;
  requirement_changes?: Change[];
  baseline_changed?: boolean;
  same_version?: boolean;
  engine_differs?: boolean;
  stop?: boolean;
}

/** 要停下来让人看的一件事 */
export interface Reason {
  text: string;
  /** 说的是哪几条，点了跳过去 */
  ids: string[];
  /** 要求变了哪里 */
  changes?: string[];
}
export interface Comparison {
  pairs: Pair[];
  stop: Reason[];
  /** 不用停、但要说一声的 */
  notes: string[];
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
const FROM_ENGINE = [['new', 'appeared'], ['still', 'remains'], ['resolved', 'solved'], ['requirement_changed', 'changed'], ['unchecked', 'unchecked'], ['always_pass', 'always_pass']] as const;

/** 不能比的原因。引擎只写了一句话，这里按同样的两条说成人话 */
export function incomparable(left: Model, right: Model): string {
  const rules = (m: Model) => m.bundle.report.versions?.rules;
  return rules(left) !== rules(right)
    ? '两份报告是按不同版本的检查规则查的，结果不能直接比。用同一版引擎把两版都重查一遍，再对比。'
    : '两份报告里没有一条检查对得上：可能不是同一套零件，或者查的不是同一步。先看是不是选错了；是同一套的话，两版查同一步再对比。';
}

/** 对比结果里这一组，和两份报告自己写的状态合不合。合不上就是文件坏了或放错了，不能照着说「解决了」 */
function fits(g: Group, l?: Issue, r?: Issue): boolean {
  const [a, b] = [l?.status, r?.status];
  if (g === 'appeared') return b === 'fail' && a !== 'fail';
  if (g === 'remains') return a === 'fail' && b === 'fail';
  if (g === 'solved' || g === 'changed') return a === 'fail' && b === 'pass';
  if (g === 'always_pass') return a === 'pass' && b === 'pass';
  return b === 'pass' ? a !== 'pass' && a !== 'fail' : b !== 'fail';
}

/** 引擎的对比 → 页面用的样子。和两份报告对不上时返回 null */
export function readCompare(c: RawCompare, left: Model, right: Model): Comparison | null {
  const [L, R] = [left, right].map((m) => new Map(m.issues.map((i) => [i.id, i])));
  const changes = c.requirement_changes ?? [];
  const said = new Map(changes.map((x) => [x.ref, changeText(right, x, left)]));
  const marked = new Map<string, string[]>();
  const pairs: Pair[] = [];
  for (const [key, group] of FROM_ENGINE) {
    for (const row of c[key] ?? []) {
      const { id, marks = [], requirements = [] }: RawPair = typeof row === 'string' ? { id: row } : row;
      const [l, r] = [L.get(id), R.get(id)];
      if (!(l || r) || !fits(group, l, r)) return null;
      for (const m of marks) marked.set(m, [...(marked.get(m) ?? []), id]);
      pairs.push({
        id, group, left: l ?? null, right: r ?? null, show: (r ?? l)!,
        step: r?.step ?? sameStep(left, right, l!.step) ?? l!.step,
        affected: group === 'changed' || marks.includes('requirements_changed'),
        note: noteOf(group, marks, requirements.map((x) => said.get(x)).filter((x) => !!x) as string[], l, r),
      });
    }
  }
  // 每一条都要在、只在一组
  if (new Set(pairs.map((p) => p.id)).size !== pairs.length || pairs.length !== new Set([...L.keys(), ...R.keys()]).size) return null;

  const of = (g: Group) => pairs.filter((p) => p.group === g).map((p) => p.id);
  const mark = (m: string) => marked.get(m) ?? [];
  const steps = (c.coverage_change?.dropped_steps ?? []).map((id) => stepNumbers(left.bundle.report).get(id)).filter((n) => n !== undefined);
  const gone = c.coverage_change?.dropped_items ?? [];
  const why: [unknown, string, string[]?, string[]?][] = [
    [of('appeared').length, `新冒出来 ${of('appeared').length} 条不通过`, of('appeared')],
    [mark('regressed').length, `${mark('regressed').length} 条原来通过，这次没查成`, mark('regressed')],
    [mark('lost').length, `${mark('lost').length} 条原来不通过，这次没查成，不算解决`, mark('lost')],
    [steps.length, `第 ${steps.join('、')} 步原来查了，这次没查`],
    [gone.length, `${gone.length} 条原来有，新的这份报告里没有了`, gone],
    [mark('worse').length, `${mark('worse').length} 条比原来更重`, mark('worse')],
    [mark('moved').length, `${mark('moved').length} 条牵涉到的零件或孔比原来多了`, mark('moved')],
    [changes.length, `两版的要求有 ${changes.length} 处不一样，要人确认`, [], [...said.values()]],
    [c.baseline_changed, '两版按的不是同一份确认过的要求'],
    [c.same_version, '两份查的是同一版，没有改东西'],
  ];
  const stop = why.filter(([on]) => on).map(([, text, ids = [], list]): Reason => ({ text, ids, ...(list && { changes: list }) }));
  if (c.stop !== false && !stop.length) stop.push({ text: '引擎说要先让人看，原因这个页面不认识', ids: [] });

  const plan = (m: Model) => m.bundle.report.plan?.steps.map((s) => s.id);
  return {
    pairs, stop,
    notes: [
      ...(same(plan(left), plan(right)) ? [] : ['两版的步骤分法不一样，下面按新版的步骤排。']),
      ...(c.engine_differs ? ['两份不是同一版引擎查的，规则版本一样，可以比。'] : []),
    ],
  };
}

/** 一条里最多写两处要求，全部的在顶上列着 */
const brief = (list: string[]) => list.slice(0, 2).join('；') + (list.length > 2 ? ` 等 ${list.length} 处` : '');

function noteOf(group: Group, marks: string[], asked: string[], l?: Issue, r?: Issue): string {
  if (group === 'changed') return `不算解决：这条用到的要求也改了${asked.length ? `（${brief(asked)}）` : ''}，是修好了还是要求放松了，要人看一眼。`;
  const has = (m: string) => marks.includes(m);
  const now = has('dropped') ? '新的这份报告里没有这一条' : '这次没查成';
  return [
    has('was_unchecked') && `原来那版没${l ? '查' : '有'}这一项，不能说是这次改坏的，但一样要处理。`,
    has('worse') && `比原来更重：原来${CATEGORY_LABEL[l?.category ?? 'other']}，现在${CATEGORY_LABEL[r?.category ?? 'other']}。`,
    has('moved') && '牵涉到的零件或孔比原来多了。',
    has('regressed') && `原来通过，${now}，不能当它还通过。`,
    has('lost') && `原来不通过，${now}，不算解决。`,
    has('no_baseline') && '原来没查，这次通过，没有可比的。',
    has('dropped') && !has('regressed') && !has('lost') && `${now}。`,
    has('requirements_changed') && (asked.length ? `这一处的要求也改了：${brief(asked)}。` : '这一处的要求也改了。'),
  ].filter(Boolean).join('');
}

/** 这一版的第 n 步，在另一版里是第几步。没写计划的按同一个号；另一版没有就是 undefined */
export function sameStep(from: Model, to: Model, n: number): number | undefined {
  const id = [...stepNumbers(from.bundle.report)].find(([, k]) => k === n)?.[0];
  return id === undefined ? n : stepNumbers(to.bundle.report).get(id);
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
export function compareCoverage(left: Model, right: Model): string {
  const of = (m: Model) => m.steps.filter((s) => s.checked).map((s) => s.n);
  const [a, b] = [of(left), of(right)];
  const steps = [...new Set([...a, ...b])].sort((x, y) => x - y);
  const list = (x: number[]) => (x.length ? `第 ${x.join('、')} 步` : '一步都没查');
  const seen = same(a, b) ? `两版都只查了${list(a)}` : `${spaced(versionName(left, 'left'))}查了${list(a)}，${spaced(versionName(right, 'right'))}查了${list(b)}`;
  // 一步里只查了几个动作的，也要说
  const holes = steps.flatMap((n) => {
    const [l, r] = [a.includes(n) ? unseenActions(left, n) : [], b.includes(n) ? unseenActions(right, n) : []];
    const say = (name: string, gap: number[]) => (gap.length ? [`${name}第 ${n} 步的动作 ${gap.join('、')} 没查`] : []);
    return same(l, r) ? say('', l) : [...say(spaced(versionName(left, 'left')), l), ...say(spaced(versionName(right, 'right')), r)];
  });
  const who = [seen, ...holes].join('，');
  if (!left.planKnown || !right.planKnown) return `${who}，报告里没有的步骤都没查`;
  const rest = right.steps.filter((s) => !steps.includes(s.n)).length;
  if (!rest && same(a, b) && !holes.length) return '';
  return rest ? `${who}，其余 ${rest} 步未查` : who;
}

