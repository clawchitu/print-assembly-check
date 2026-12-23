// 两版对比。归到哪一组、要求变没变、要不要停下来，都照引擎 `pac compare --json` 写的（见 docs/report-format.md「对比两份报告」），
// 页面不自己比；这里只换成人话，并核对结果和两份报告对得上。
import { detailOf, playText } from './detail';
import { type Issue, type Model, failText, isDropped, spaced, stepNumbers } from './model';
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
  /** 牵涉到的零件或孔比原来多了 */
  wider: boolean;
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
  /** 两份报告的规则版本之间改了哪几条，一条一句 */
  rules_changed?: string[];
  new?: RawPair[];
  still?: RawPair[];
  resolved?: RawPair[];
  requirement_changed?: RawPair[];
  unchecked?: RawPair[];
  always_pass?: (RawPair | string)[];
  coverage_change?: { dropped_steps?: string[]; dropped_items?: string[] } | null;
  requirement_changes?: Change[];
  baseline_changed?: boolean;
  /** 件换过，有没有没画进来的东西要重新说；平时空 */
  say_again?: string | null;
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
  unchecked: '没查',
  always_pass: '一直没问题',
};
const FROM_ENGINE = [['new', 'appeared'], ['still', 'remains'], ['resolved', 'solved'], ['requirement_changed', 'changed'], ['unchecked', 'unchecked'], ['always_pass', 'always_pass']] as const;

/** 不能比的原因。认得的两种说成人话，别的照抄引擎 */
export function incomparable(left: Model, right: Model, reason?: string | null): string {
  const rules = (m: Model) => m.bundle.report.versions?.rules;
  if (rules(left) !== rules(right)) return '检查规则变过，不能直接比。用同一版引擎把两版都重查一遍，再对比。';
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
        wider: marks.includes('moved'),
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
  const dropped = (c.coverage_change?.dropped_steps ?? []).flatMap((id) => stepNumbers(left.bundle.report).get(id) ?? []);
  // 换过号的，看它现在的那一步查了没有；查了就不是漏查
  const seen = (n: number) => right.steps.some((s) => s.checked && s.n === n);
  // 引擎按号对，号被别的步骤占了就看不出漏查，按名字再对一遍
  const missed = left.steps.filter((s) => { const to = movedTo(left, right, s.n); return s.checked && to !== undefined && !seen(to); }).map((s) => s.n);
  const lost = [...new Set([...dropped.filter((n) => { const to = movedTo(left, right, n); return to === undefined || !seen(to); }), ...missed])];
  const nowAt = (n: number) => movedTo(left, right, n) ?? (goneSteps(left, right).includes(n) ? undefined : sameStep(left, right, n));
  const still = [...new Set(lost.flatMap((n) => nowAt(n) ?? []))];
  const only = lost.filter((n) => nowAt(n) === undefined);
  const steps = [...(still.length ? [`第 ${still.join('、')} 步`] : []), ...only.map((n) => `原来的第 ${n} 步（${left.steps.find((s) => s.n === n)?.name || '没写名称'}）`)];
  const why: [on: unknown, text: string, ids?: string[], changes?: string[], engine?: number][] = [
    [of('appeared').length, `新冒出来 ${of('appeared').length} 条有问题的`, of('appeared')],
    [mark('regressed').length, `${mark('regressed').length} 条原来没问题，这次没查成`, mark('regressed')],
    [mark('lost').length, `${mark('lost').length} 条原来有问题，这次没查成，不算解决`, mark('lost')],
    [steps.length, `${steps.join('、')}原来查了，这次没查`, [], undefined, dropped.length],
    [gone.length, `${gone.length} 条原来有，新的这份报告里没有了`, gone],
    [mark('worse').length, `${mark('worse').length} 条比原来更严重`, mark('worse')],
    [mark('moved').length, `${mark('moved').length} 条牵涉到的零件或孔比原来多了`, mark('moved')],
    [changes.length, `两版的要求有 ${changes.length} 处不一样，要人确认`, [], [...said.values()]],
    [c.baseline_changed, '两版确认过的要求不是同一份，或者只有一版确认过'],
    [c.same_version, '两份查的是同一版，没有改东西'],
  ];
  // 换过号的步骤，引擎拿两件不同的事对，这几条不能当成改好或改坏
  const adrift = new Set(pairs.filter((p) => otherStep(left, right, p.step)).map((p) => p.id));
  const aside = (ids: string[]) => {
    const n = ids.filter((id) => adrift.has(id)).length;
    return n ? n === ids.length ? '，都在换过号的步骤里，两版对不上' : `，其中 ${n} 条在换过号的步骤里，两版对不上` : '';
  };
  const stop = why.filter(([on]) => on).map(([, text, ids = [], list]): Reason => ({ text: text + aside(ids), ids, ...(list && { changes: list }) }));
  // 和引擎的结论核对，只算引擎自己给的：漏查那一句里有页面按名字补的，引擎不知道
  const known = why.filter(([on, , , , engine = on]) => engine).length;
  if (c.stop === false && known) return null;
  if ((c.stop !== false && !(known && stop.length)) || (c.stop_reasons?.length ?? 0) > known) stop.push({ text: '引擎还写了别的要停的原因，这个页面不认识，用 pac compare 看原文', ids: [] });

  const plan = (m: Model) => m.bundle.report.plan?.steps.map((s) => s.id);
  return {
    pairs, stop,
    notes: [
      ...(same(plan(left), plan(right)) ? [] : ['两版的步骤分法不一样，下面按新版的步骤排。']),
      ...(c.engine_differs ? ['两份不是同一版引擎查的，规则版本一样，可以比。'] : []),
      ...(c.say_again ? ['新版的件换过，有没有没画进来的东西要重新说一遍。'] : []),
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
    has('worse') && `比原来更严重：原来${failText(l) || '有问题'}，现在${failText(r) || '有问题'}。`,
    has('moved') && '牵涉到的零件或孔比原来多了。',
    has('regressed') && `原来没问题，${now}，不能当它还没问题。`,
    has('lost') && `原来有问题，${now}，不算解决。`,
    has('no_baseline') && `原来${l ? '没查' : '没有这一项'}，这次没问题，没法比。`,
    has('dropped') && !has('regressed') && !has('lost') && `${now}。`,
    has('requirements_changed') && (asked.length ? `这一处的要求也改了：${brief(asked)}。` : '这一处的要求也改了。'),
  ].filter(Boolean).join('');
}

const nameAt = (m: Model, n: number) => m.steps.find((s) => s.n === n)?.name ?? '';
/** 换过号的一步。from：旧版里占着这个号的那一步；at：旧版里同名的是第几步；several：旧版里同名的不止一步，说不准是哪个；to：现在是第几步（只剩旧版的那几步才有） */
export interface Moved {
  from?: { n: number; name: string };
  at?: number;
  several?: boolean;
  to?: number;
}
const NO_NAME = '没写名称';
/** from 里叫这个名字、又换了号的步骤。没写名称的认不出；号和名字都没变的没换，不算 */
const loose = (from: Model, to: Model, name: string) =>
  name && name !== NO_NAME ? from.steps.filter((s) => { const k = sameStep(from, to, s.n); return s.name === name && (k === undefined || nameAt(to, k) !== name); }) : [];
/**
 * 步骤的先后改过以后，同一个号在两版里可能是两件事。引擎按编号对，这种步骤的「新冒出来」「还在」说的不是同一处，不能照着念。
 * n 是负数的，说的是新版没有这个号的旧步骤
 */
export function otherStep(left: Model, right: Model, n: number): Moved | null {
  if (n < 0) {
    const to = movedTo(left, right, -n);
    return to === undefined ? null : { to };
  }
  const k = sameStep(right, left, n);
  const now = nameAt(right, n);
  const twins = loose(left, right, now);
  const at = { ...(twins.length === 1 && { at: twins[0].n }), ...(twins.length > 1 && { several: true }) };
  // 中间插过一步：最后几步的号旧版里没有，名字却有
  if (k === undefined) return twins.length ? at : null;
  const was = nameAt(left, k);
  if (!was || !now || was === now) return null;
  // 光改了叫法的还是同一步：两个名字里有一个跑到别的号上去了，才是换过号
  if (!twins.length && !loose(right, left, was).length) return null;
  return { from: { n: k, name: was }, ...at };
}
/** 旧版的第 n 步换了号，现在是第几步。没换、找不到、同名的不止一步，都是 undefined */
function movedTo(left: Model, right: Model, n: number): number | undefined {
  const name = nameAt(left, n);
  const k = sameStep(left, right, n);
  if (!name || (k !== undefined && nameAt(right, k) === name)) return undefined;
  // 只在确认过的要求里留着的步骤另有叫法，不会对上
  const twins = loose(right, left, name);
  return twins.length === 1 ? twins[0].n : undefined;
}
/** 旧版里有、新版没有同名的步骤，只算号被别的步骤占了的那几个 */
export const goneSteps = (left: Model, right: Model): number[] =>
  left.steps.filter((s) => { const n = sameStep(left, right, s.n); return n !== undefined && otherStep(left, right, n) && !right.steps.some((x) => x.name === s.name); }).map((s) => s.n);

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
      !i ? `${name}没有这一项` : i.status === 'unchecked' ? `${name}没查：${i.reason}` : `${name}${i.status === 'pass' ? '没问题' : '有问题'}`;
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

/** 顶上放得下的一句：有几步没查，或者有动作没查。换过号的只算一次。哪几步在 compareCoverage 里 */
export function coverageShort(left: Model, right: Model): string {
  if (!compareCoverage(left, right)) return '';
  if (!left.planKnown || !right.planKnown) return '有步骤没查';
  const gaps = (m: Model, none: boolean) => m.steps.filter((s) => (none ? !s.checked : s.checked && untouched(m, s.n).length)).map((s) => s.n);
  const here = (n: number) => movedTo(left, right, n) ?? (goneSteps(left, right).includes(n) ? -n : (sameStep(left, right, n) ?? -n));
  const [none, part] = [true, false].map((k) => [...gaps(right, k), ...gaps(left, k).map(here)]);
  return `${new Set([...none, ...part]).size} 步没查${part.length ? '，或有动作没查' : ''}`;
}

/** 哪些步骤两版都查了、有没有只查了一边的 */
export function compareCoverage(left: Model, right: Model): string {
  const of = (m: Model) => m.steps.filter((s) => s.checked).map((s) => s.n);
  const [a, b] = [of(left), of(right)];
  const steps = [...new Set([...a, ...b])].sort((x, y) => x - y);
  // 查过的一多，说没查的是哪几步才看得过来
  const most = [left, right].every((m) => m.planKnown && m.steps.filter((s) => s.checked).length > 8);
  const did = (x: number[], m: Model) => {
    if (!most) return x.length ? `查了第 ${x.join('、')} 步` : '一步都没查';
    const not = m.steps.filter((s) => !s.checked).map((s) => s.n);
    return not.length ? `第 ${not.join('、')} 步没查` : '每一步都查了';
  };
  // 步骤分法不一样时，同一个号可能不是同一步，各说各的
  const plan = (m: Model) => m.bundle.report.plan?.steps.map((s) => s.id);
  const aligned = same(plan(left), plan(right));
  const seen = aligned && same(a, b) ? `两版${a.length && !most ? '都只' : ''}${did(a, left)}` : `${spaced(versionName(left, 'left'))}${did(a, left)}，${spaced(versionName(right, 'right'))}${did(b, right)}`;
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
  return rest && steps.length && !most ? `${who}，其余 ${rest} 步没查` : who;
}

