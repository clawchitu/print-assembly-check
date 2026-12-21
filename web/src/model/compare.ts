// 两版对比。归到哪一组、要求变没变、要不要停下来，都照引擎 `pac compare --json` 写的（见 docs/report-format.md「对比两份报告」），
// 页面不自己比；这里只换成人话，并核对结果和两份报告对得上。
import { detailOf, playText } from './detail';
import { CATEGORY_LABEL, type Issue, type Model, isDropped, spaced, stepNumbers } from './model';
import { changeText } from './requirements';
import type { Change } from './types';
import { same } from './words';

export type Group = 'changed' | 'appeared' | 'remains' | 'solved' | 'unchecked' | 'always_pass';
export interface Pair {
  id: string;
  /** 新版里的第几步。旧版才有的步骤写成负数：-2 是旧版的第 2 步，不和新版的第 2 步混 */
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
  not_comparable_reason?: string | null;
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
  stop_reasons?: string[];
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

/** 不能比的原因。认得的两种说成人话，别的照抄引擎 */
export function incomparable(left: Model, right: Model, reason?: string | null): string {
  const rules = (m: Model) => m.bundle.report.versions?.rules;
  if (rules(left) !== rules(right)) return '两份报告是按不同版本的检查规则查的，结果不能直接比。用同一版引擎把两版都重查一遍，再对比。';
  if (reason && !reason.startsWith('没有一条对得上')) return `引擎说：${reason}`;
  return '两份报告里没有一条检查对得上：可能不是同一套零件，或者查的不是同一步。先看是不是选错了；是同一套的话，两版查同一步再对比。';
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

/** 从两份报告的状态就看得出来的几个记号，也要对得上：少一个，页面就会漏说「原来通过、这次没查成」 */
function marksFit(g: Group, marks: string[], l?: Issue, r?: Issue): boolean {
  const want = {
    was_unchecked: g === 'appeared' && l?.status !== 'pass',
    regressed: g === 'unchecked' && l?.status === 'pass',
    lost: g === 'unchecked' && l?.status === 'fail',
    no_baseline: g === 'unchecked' && r?.status === 'pass',
    dropped: !r,
  };
  return Object.entries(want).every(([m, on]) => marks.includes(m) === on);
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
      if (!(l || r) || !fits(group, l, r) || !marksFit(group, marks, l, r)) return null;
      // 要求变没变，决定算不算解决：两组的状态一样，只差这一样
      if ((group === 'solved' && requirements.length) || (group === 'changed' && !requirements.length)) return null;
      for (const m of marks) marked.set(m, [...(marked.get(m) ?? []), id]);
      pairs.push({
        id, group, left: l ?? null, right: r ?? null, show: (r ?? l)!,
        step: r?.step ?? sameStep(left, right, l!.step) ?? -l!.step,
        affected: group === 'changed' || marks.includes('requirements_changed'),
        note: noteOf(group, marks, requirements.map((x) => said.get(x)).filter((x) => !!x) as string[], l, r),
      });
    }
  }
  // 每一条都要在、只在一组
  if (new Set(pairs.map((p) => p.id)).size !== pairs.length || pairs.length !== new Set([...L.keys(), ...R.keys()]).size) return null;

  const of = (g: Group) => pairs.filter((p) => p.group === g).map((p) => p.id);
  const mark = (m: string) => marked.get(m) ?? [];
  const gone = c.coverage_change?.dropped_items ?? [];
  if (!same([...gone].sort(), mark('dropped').sort())) return null;
  // 新版还有的步骤按新版的号说，没有的说是原来的第几步
  const lost = (c.coverage_change?.dropped_steps ?? []).flatMap((id) => stepNumbers(left.bundle.report).get(id) ?? []);
  const still = lost.flatMap((n) => sameStep(left, right, n) ?? []);
  const only = lost.filter((n) => sameStep(left, right, n) === undefined);
  const steps = [...(still.length ? [`第 ${still.join('、')} 步`] : []), ...only.map((n) => `原来的第 ${n} 步（${left.steps.find((s) => s.n === n)?.name || '没写名称'}）`)];
  const why: [unknown, string, string[]?, string[]?][] = [
    [of('appeared').length, `新冒出来 ${of('appeared').length} 条不通过`, of('appeared')],
    [mark('regressed').length, `${mark('regressed').length} 条原来通过，这次没查成`, mark('regressed')],
    [mark('lost').length, `${mark('lost').length} 条原来不通过，这次没查成，不算解决`, mark('lost')],
    [steps.length, `${steps.join('、')}原来查了，这次没查`],
    [gone.length, `${gone.length} 条原来有，新的这份报告里没有了`, gone],
    [mark('worse').length, `${mark('worse').length} 条比原来更严重`, mark('worse')],
    [mark('moved').length, `${mark('moved').length} 条牵涉到的零件或孔比原来多了`, mark('moved')],
    [changes.length, `两版的要求有 ${changes.length} 处不一样，要人确认`, [], [...said.values()]],
    [c.baseline_changed, '两版确认过的要求不是同一份，或者只有一版确认过'],
    [c.same_version, '两份查的是同一版，没有改东西'],
  ];
  const stop = why.filter(([on]) => on).map(([, text, ids = [], list]): Reason => ({ text, ids, ...(list && { changes: list }) }));
  if (c.stop === false && stop.length) return null;
  if ((c.stop !== false && !stop.length) || (c.stop_reasons?.length ?? 0) > stop.length) stop.push({ text: '引擎还写了别的要停的原因，这个页面不认识，用 pac compare 看原文', ids: [] });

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
    has('worse') && `比原来更严重：原来${CATEGORY_LABEL[l?.category ?? 'other']}，现在${CATEGORY_LABEL[r?.category ?? 'other']}。`,
    has('moved') && '牵涉到的零件或孔比原来多了。',
    has('regressed') && `原来通过，${now}，不能当它还通过。`,
    has('lost') && `原来不通过，${now}，不算解决。`,
    has('no_baseline') && `原来${l ? '没查' : '没有这一项'}，这次通过，没法比。`,
    has('dropped') && !has('regressed') && !has('lost') && `${now}。`,
    has('requirements_changed') && (asked.length ? `这一处的要求也改了：${brief(asked)}。` : '这一处的要求也改了。'),
  ].filter(Boolean).join('');
}

/** 这一版的第 n 步，在另一版里是第几步。没写计划的按同一个号；另一版没有就是 undefined */
export function sameStep(from: Model, to: Model, n: number): number | undefined {
  const id = [...stepNumbers(from.bundle.report)].find(([, k]) => k === n)?.[0];
  if (id === undefined) return n;
  // 只在确认过的要求里留着、说明里已经没有的，不算还有
  const { report } = to.bundle;
  return report.plan?.steps.some((s) => s.id === id && !isDropped(report, s)) ? stepNumbers(report).get(id) : undefined;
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

/** 一条都没查出结果的动作：报告里没有它，或者有、条条都是未查。和引擎说「只查了一部分」是同一个意思 */
const untouched = (m: Model, step: number) =>
  m.actions.filter((a) => a.step === step && !m.issues.some((i) => i.raw.step === a.raw.id && i.status !== 'unchecked')).map((a) => a.n);

/** 哪些步骤两版都查了、有没有只查了一边的 */
export function compareCoverage(left: Model, right: Model): string {
  const of = (m: Model) => m.steps.filter((s) => s.checked).map((s) => s.n);
  const [a, b] = [of(left), of(right)];
  const steps = [...new Set([...a, ...b])].sort((x, y) => x - y);
  const did = (x: number[]) => (x.length ? `查了第 ${x.join('、')} 步` : '一步都没查');
  // 步骤分法不一样时，同一个号可能不是同一步，各说各的
  const plan = (m: Model) => m.bundle.report.plan?.steps.map((s) => s.id);
  const aligned = same(plan(left), plan(right));
  const seen = aligned && same(a, b) ? `两版${a.length ? '都只' : ''}${did(a)}` : `${spaced(versionName(left, 'left'))}${did(a)}，${spaced(versionName(right, 'right'))}${did(b)}`;
  // 一步里只查了几个动作的，也要说
  const holes = steps.flatMap((n) => {
    const [l, r] = [a.includes(n) ? untouched(left, n) : [], b.includes(n) ? untouched(right, n) : []];
    const say = (name: string, gap: number[]) => (gap.length ? [`${name}第 ${n} 步的动作 ${gap.join('、')} 没查`] : []);
    return aligned && same(l, r) ? say('', l) : [...say(spaced(versionName(left, 'left')), l), ...say(spaced(versionName(right, 'right')), r)];
  });
  const who = [seen, ...holes].join('，');
  if (!left.planKnown || !right.planKnown) return `${who}，报告里没有的步骤都没查`;
  // 两版都没查的才算，步骤分法不一样时按新版的步骤数
  const rest = right.steps.filter((s) => !s.checked && !left.steps.find((x) => x.n === sameStep(right, left, s.n))?.checked).length;
  // 两版每一步、每个动作都查过，没有要提醒的。分法一样不一样都是
  if (!holes.length && [left, right].every((m) => m.steps.every((s) => s.checked))) return '';
  // 两版一步都没查时，「其余」就是全部，不再说一遍
  return rest && steps.length ? `${who}，其余 ${rest} 步未查` : who;
}

