// 一段动作查出来怎么样，先说哪几句。判的是引擎（docs/motion-format.md），这里只挑和换说法。
// 没对上结果的、有一项没查的，绝不说成没事。
import type { Mark } from '../model/model';
import type { Pose, Vec3 } from '../model/types';
import { type Angles, type Joint, type Leg, type Motion, type Row, driven, legsOf, nameOf } from './motion';
import { GONE, holds, strainOf } from './strain';
import { MINE } from './wires';

export interface CheckedItem {
  id: string;
  title: string;
  status: 'pass' | 'fail' | 'unchecked';
  status_zh: string;
  category_zh: string | null;
  summary: string;
  details: { hits?: RawHit[]; near?: RawNear[]; rough?: { seconds: number }[]; over?: { row: number; joint: string; label: string; asked: number; limits: [number, number] }[]; unknowns?: string[]; open?: unknown[]; /** 不知道跟谁走的件 */ lost?: string[]; /** 转起来对不上的销和孔，各在哪个件上 */ torn?: [string, string][]; /** 时间到了，查完了前几秒 */ until?: number; [k: string]: unknown };
}
interface RawHit {
  row: number;
  seconds: number;
  angles: Angles;
  parts: [string, string];
  point: Vec3;
  matrices?: Record<string, number[][]>;
  clear?: { seconds: number; angles: Angles };
}
interface RawNear { row: number; seconds: number; angles: Angles; parts: [string, string]; apart: number; onward?: Record<string, number | null> }
export interface MotionReport {
  schema: string;
  name: string;
  seconds: number;
  complete: boolean;
  items: CheckedItem[];
}
export interface Bundle {
  name: string;
  parts: Record<string, { label: string; kind: string | null; mesh: string; box?: [Vec3, Vec3]; /** 摆在台上哪里；不写就是文件里画的位置 */ pose?: Pose }>;
  joints: Joint[];
  poses: Record<string, Angles>;
  /** 自己的零件：缺的重量、电压在页面上能填 */
  fill?: boolean;
  /** 舵机资料里没写堵转力矩，页面上补不了 */
  noStall?: boolean;
  /** 自己填的线，没填全、查不了的，一根一句 */
  gaps?: string[];
  motions: { motion: Motion; checked: MotionReport }[];
}

/** 整数不带小数，别的一位；减号用真的减号 */
export const deg = (v: number) => {
  const r = Math.round(v * 10) / 10 || 0;
  return `${r < 0 ? '−' : ''}${Math.abs(r)}°`;
};
export const sec = (t: number, exact = false) => (exact ? t.toFixed(2) : `${Math.round(t * 10) / 10}`);

export interface Hit {
  row: number;
  t: number;
  /** 动的那个在前 */
  parts: [string, string];
  names: [string, string];
  /** 「肘 −118.8°」 */
  at: string;
  /** 这一刻在转的关节 */
  joints: string[];
  point: Vec3;
  /** 引擎说的那一刻各几度 */
  angles: Angles;
  /** 引擎算的位置：那一刻就用它摆 */
  poses: Map<string, Pose>;
}
/** 时间条上的一段：只有证明过不碰的才是 clear */
export interface Seg { from: number; to: number; kind: 'clear' | 'open' }
export interface Told {
  mark: Mark;
  word: string;
  /** 顶上那句：碰了的再说是谁碰谁 */
  head: string;
  why: string;
  how: string;
  /** 只差一个数、查过整段不碰的那一段，点一下就换成它 */
  better: Motion | null;
  /** 人在页面上就能改的：说清哪些件跟谁走，哪个关节转多少填错了，重量、电压、线还没填 */
  fix: { ask: string[] } | { joint: string } | { load: true } | null;
  /** 顶上没说到的别的不行 */
  bad: { mark: Mark; text: string }[];
  open: string;
  /** 引擎永远不会查的，小灰字；按几伏、拿多重算的 */
  never: string;
  by: string;
  segs: Seg[];
  hit: Hit | null;
  /** 时间条上另外要标的一刻 */
  spot: { t: number; mark: Mark } | null;
  /** 每一行碰不碰，和动作表一样长。pass 只说这一行证明过不碰，别的查没查不管 */
  rows: Mark[];
  items: CheckedItem[];
}

const same = (a: Row['to'] | undefined, b: Row['to'] | undefined) => JSON.stringify(a ?? {}) === JSON.stringify(b ?? {});
/** 事先查好的里面，有没有走得一模一样的这一段。比每一刻的角度，不比姿势叫什么：名字现在代表几度可能变了 */
export function checkedFor(m: Motion, poses: Bundle['poses'], b: Bundle): MotionReport | null {
  const mine = legsOf(b.joints, poses, m);
  const alike = (theirs: Leg[]) => mine.length === theirs.length && mine.every((l, i) => {
    const o = theirs[i];
    return [[l.t0, o.t0], [l.t1, o.t1], [l.t2, o.t2], ...Object.keys(o.to).flatMap((k) => [[l.from[k], o.from[k]], [l.to[k], o.to[k]]])].every(([x, y]) => Math.abs(x - y) < 1e-9);
  });
  return b.motions.find((x) => JSON.stringify(x.motion.load) === JSON.stringify(m.load) && alike(legsOf(b.joints, b.poses, x.motion)))?.checked ?? null;
}

/** 这一行动了哪几个关节：「肘 −125°」 */
export const turnsOf = (js: Joint[], leg: Leg) => driven(js).filter((j) => Math.abs(leg.to[j.id] - leg.from[j.id]) > 1e-9);
export const turnsText = (js: Joint[], leg: Leg) => turnsOf(js, leg).map((j) => `${nameOf(j)} ${deg(leg.to[j.id])}`).join('　');

/** 离底座隔几个关节：远的那个是动的 */
function depth(js: Joint[], part: string): number {
  const j = js.find((x) => x.moves.includes(part));
  return j ? 1 + depth(js, j.base) : 0;
}
/** 只差一个数、查过不碰的那一段，拿来当办法。是查过的才说 */
function betterThan(m: Motion, { joints, motions }: Bundle, hit: Hit): { text: string; motion: Motion } | null {
  for (const { motion, checked } of motions) {
    if (JSON.stringify(m.load) !== JSON.stringify(motion.load) || !same(m.start, motion.start) || m.rows.length !== motion.rows.length || checked.items.find((i) => i.id === 'motion.clear')?.status !== 'pass') continue;
    const other = m.rows.flatMap((r, i) => (same(r.to, motion.rows[i].to) ? [] : [i]));
    const [mine, theirs] = [m.rows[hit.row - 1]?.to, motion.rows[hit.row - 1]?.to];
    if (other.join() !== `${hit.row - 1}` || typeof mine !== 'object' || typeof theirs !== 'object') continue;
    const ids = [...new Set([...Object.keys(theirs), ...Object.keys(mine)])].filter((k) => theirs[k] !== mine[k]);
    if (ids.length === 1 && theirs[ids[0]] !== undefined) return { text: `${nameOf(joints.find((j) => j.id === ids[0])!)}只转到 ${deg(theirs[ids[0]])}（查过：整段不碰）`, motion };
  }
  return null;
}

/** 还没有结果的时候说什么 */
export interface Now { word: string; why: string; how: string }

/** 英文的件名和旁边的汉字之间空一格 */
const airy = (s: string) => s.replace(/([\u4e00-\u9fff])([A-Za-z_])/g, '$1 $2').replace(/([A-Za-z_]\w*)([\u4e00-\u9fff])/g, '$1 $2');
/** partial：查的时候少算了什么，一句一行。少算了会动的件，过了也不是真的过，哪里都不给绿的。guess：哪几个关节跟着转的件还是猜的，人没看过也一样 */
export function tell(m: Motion, legs: Leg[], b: Bundle, checked: MotionReport | null, now?: Now | null, partial: string[] = [], guess: string[] = []): Told {
  let t = told(m, legs, b, checked, now);
  if (checked && partial.length) {
    t = {
      ...t, ...(t.mark === 'pass' && { mark: 'unchecked', word: '没查完', head: '没查完', why: '整段不碰' }),
      bad: [...t.bad, ...partial.map((text) => ({ mark: 'unchecked' as const, text }))],
      segs: [{ from: 0, to: legs.at(-1)?.t2 ?? 0, kind: 'open' }], rows: t.rows.map((r) => (r === 'pass' ? 'unchecked' : r)),
    };
    t.why = t.why.replace(/^整段不碰/, '算到的件整段不碰');
  }
  if (checked && guess.length) {
    const clear = t.mark === 'pass';
    const which = `${guess.slice(0, 2).join('、')}${guess.length > 2 ? `等 ${guess.length} 个关节` : ''}`;
    t = {
      ...t, ...(clear && { mark: 'unchecked', word: '没查完', head: '没查完', why: '整段不碰，但跟着转的件是猜的，请看一眼对不对' }),
      bad: clear ? t.bad : [...t.bad, { mark: 'unchecked' as const, text: `跟着${which}转的件是猜的，请看一眼对不对` }],
      segs: t.segs.map((s) => ({ ...s, kind: 'open' as const })), rows: t.rows.map((r) => (r === 'pass' ? 'unchecked' : r)),
    };
  }
  return { ...t, head: airy(t.head), why: airy(t.why), how: airy(t.how), open: airy(t.open), bad: t.bad.map((x) => ({ ...x, text: airy(x.text) })) };
}
function told(m: Motion, legs: Leg[], b: Bundle, checked: MotionReport | null, now?: Now | null): Told {
  const total = legs.at(-1)?.t2 ?? 0;
  const none = { hit: null, spot: null, segs: [{ from: 0, to: total, kind: 'open' as const }], rows: legs.map((): Mark => 'unchecked'), items: [], bad: [], open: '', never: '', by: '', better: null, fix: null };
  if (!checked) {
    const { word, why, how } = now ?? { word: '改过，还没查', why: '动作变了，原来的结果不算数', how: '网站上查不了。在自己电脑上打开，松手就查' };
    return { ...none, mark: 'unchecked', word, head: word, why, how };
  }
  // 页面上填的线，两点之间拉直了算：引擎说够，也只是没发现不够
  const items = checked.items.map((i) => {
    const { wire, needs } = i.details as { wire?: string; needs?: number };
    return i.status === 'pass' && i.id.startsWith('motion.wire') && wire?.startsWith(MINE) ? { ...i, status: 'unchecked' as const, status_zh: '未查', summary: `未查：按点的几处拉直了算，最长的一刻至少要 ${Math.ceil(needs ?? 0)} mm；中间怎么走没写。${PROVE}` } : i;
  });
  const gaps = b.gaps ?? [];
  const get = (id: string) => items.find((i) => i.id === `motion.${id}`);
  const label = (p: string) => b.parts[p]?.label ?? p;
  const jointName = (id: string) => nameOf(b.joints.find((j) => j.id === id)!);
  const s = strainOf(items, b.joints, b.fill, holds(m.load), label, b.noStall);
  if (gaps.length) s.lacks.push('没填全的线');
  /** 库里就没写的，人补不了：单说一行，不算进「还有几项」 */
  const blank = [['travel', '行程'], ['speed', '转速']].filter(([id]) => { const i = get(id); return i?.status === 'unchecked' && i.summary.replace(/^未查：/, '').split('；').every((x) => /没写(行程|.*转速)$/.test(x)); });
  const gears = items.filter((i) => i.id.startsWith('motion.gear.') && i.status === 'unchecked' && /还不会查/.test(i.summary));
  for (const i of [...blank.flatMap(([id]) => get(id) ?? []), ...gears]) s.quiet.add(i);
  const noNumbers = [...s.reach, ...(s.noWire && !(gaps.length && ['还没填', GONE].includes(s.noWire)) ? [{ mark: 'unchecked' as const, text: `线没查：${s.noWire}` }] : []), ...gaps.map((text) => ({ mark: 'unchecked' as const, text })), ...(blank.length ? [{ mark: 'unchecked' as const, text: `舵机资料里没写${blank.map(([, w]) => w).join('和')}，${blank.length > 1 ? '这两项' : '这一项'}查不了` }] : [])];
  const never = [...(s.never ? [s.never] : []), ...(gears.length ? ['齿和齿碰不碰'] : [])].join('、');
  const un = items.filter((i) => i.status === 'unchecked' && !s.quiet.has(i)).length;
  const [clear, over, near] = [get('clear'), get('limits')?.details.over?.[0], get('gap')?.details.near?.[0]];
  const left = un ? `还有 ${un} 项没查` : '';
  /** 顶上没说到的不行，一项一句。同一对件碰上带出来的「空隙小」不另说，说下一对 */
  const others = (but: string, pair?: string[]) => items.filter((i) => i.status === 'fail' && i.id !== `motion.${but}` && !/^motion\.(torque|wire)\b/.test(i.id))
    .flatMap((i) => { const at = i.id === 'motion.gap' && near ? get('gap')!.details.near!.find((x) => !pair || !x.parts.every((p) => pair.includes(p))) ?? null : undefined; return at === null ? [] : [{ i, at }]; })
    .map(({ i, at }) => ({ mark: itemMark(i), text: at ? `空隙小：${label(at.parts[0])}离${label(at.parts[1])}只有 ${at.apart.toFixed(2)} mm` : ({ 'motion.travel': '舵机转不到', 'motion.speed': '舵机跟不上', 'motion.limits': '转过头', 'motion.clear': '会碰' }[i.id] ?? `${i.title}：不行`) }))
    .concat(s.fails.filter((f) => f.head !== but).map(({ mark, text }) => ({ mark, text }))).concat(s.most?.mark === 'unchecked' ? [s.most] : []).concat(noNumbers);
  const also = (...all: string[]) => all.filter(Boolean).join('，');
  const raw = clear?.details.hits?.[0];
  const where = (row: number, angles: Angles) => {
    const leg = legs[row - 1];
    const js = leg ? turnsOf(b.joints, leg) : [];
    return { ids: js.map((j) => j.id), text: js.map((j) => `${nameOf(j)} ${deg(angles[j.id])}`).join('、') };
  };
  /** 不碰的那一行，托不住、线不够的不能还是没事 */
  const rowsTo = (t: number, bad: number | null): Mark[] => legs.map((l, i) => (i + 1 === bad ? 'fail' : s.fails.find((f) => f.row === i + 1)?.mark ?? (t > 0 && l.t2 <= t + 1e-9 ? 'pass' : 'unchecked')));
  const extra = { never: never && `${never}，引擎还不会查`, by: s.by };
  if (raw) {
    const parts = [...raw.parts].sort((x, y) => depth(b.joints, y) - depth(b.joints, x)) as [string, string];
    const { ids, text } = where(raw.row, raw.angles);
    const hit: Hit = {
      row: raw.row, t: raw.seconds, parts, names: [label(parts[0]), label(parts[1])], at: text, joints: ids, point: raw.point, angles: raw.angles,
      poses: new Map(Object.entries(raw.matrices ?? {}).map(([k, x]) => [k, x.flat() as unknown as Pose])),
    };
    // 证明到哪一刻，才画到哪一刻：每一处都有自己证明到的时刻，取最早的；没写的、还有没查清的，一刻都不算
    const sure = !clear!.details.unknowns?.length && !clear!.details.open?.length;
    const proven = sure ? Math.min(...clear!.details.hits!.map((h) => h.clear?.seconds ?? 0)) : 0;
    // 碰的件跟着别的关节转：补上它自己转到几度，不然对不上是谁
    const tail = parts.flatMap((p) => { const j = b.joints.find((x) => x.moves.includes(p)); return j?.follows && raw.angles[j.id] !== undefined && ids.includes(j.follows.joint) ? [j] : []; });
    const led = [...new Set(tail)].map((j) => `${nameOf(j)}跟到 ${deg(raw.angles[j.id])}`).join('、');
    const last = !raw.clear ? '一开始就碰着，先改开始的姿势' : ids.length === 1 && raw.clear.seconds > (legs[raw.row - 1]?.t0 ?? 0) ? `${jointName(ids[0])}到 ${deg(raw.clear.angles[ids[0]])} 之前这两个件不碰，少转一点` : '改这一行转到的角度';
    const better = betterThan(m, b, hit);
    return {
      mark: 'fail', word: '会碰', head: `会碰：${hit.names[0]}碰${hit.names[1]}`,
      why: `${text && `${text.replaceAll(' ', '转到 ')}${led && `（${led}）`}，`}${hit.names[0]}碰到${hit.names[1]}（第 ${raw.row} 行，第 ${sec(raw.seconds, true)} 秒）`,
      how: better?.text ?? last, better: better?.motion ?? null, fix: null,
      bad: others('clear', raw.parts), open: also(left, `${sec(raw.seconds, true)} 秒以后的${un ? '也' : ''}没查`),
      segs: [...(proven > 0 ? [{ from: 0, to: proven, kind: 'clear' as const }] : []), { from: proven, to: total, kind: 'open' }],
      hit, spot: { t: raw.seconds, mark: 'fail' }, rows: rowsTo(proven, raw.row), items, ...extra,
    };
  }
  const allClear: Seg[] = clear?.status === 'pass' && !over ? [{ from: 0, to: total, kind: 'clear' }] : none.segs;
  const passed = rowsTo(allClear[0].kind === 'clear' ? total : 0, null);
  if (over) {
    const max = over.asked > over.limits[1] ? over.limits[1] : over.limits[0];
    const at = over.row ? `第 ${over.row} 行` : '开始的姿势';
    return { ...none, mark: 'fail', word: '转过头', head: `转过头：${jointName(over.joint)}`, why: `${at}${jointName(over.joint)}要到 ${deg(over.asked)}，最多只能到 ${deg(max)}`, how: `把${over.row ? '这一行' : '开始'}的${jointName(over.joint)}改到 ${deg(max)} 以内`, bad: others('limits'), open: also(left, '转过头以后的没查'), rows: rowsTo(0, over.row || null), items, ...extra };
  }
  const no = items.find((i) => i.status === 'fail' && !(i === get('gap') && near) && !/^motion\.(torque|wire)\b/.test(i.id));
  if (no) {
    const [word, how] = { 'motion.travel': ['舵机转不到', '少转一点，或者换行程大的舵机'], 'motion.speed': ['舵机跟不上', '这一行多给几秒，或者换快的舵机'] }[no.id] ?? ['不行', '点开看细节'];
    return { ...none, mark: 'fail', word, head: word, why: no.summary, how, bad: others(no.id.slice(7)), open: left, segs: allClear, rows: passed, items, ...extra };
  }
  const heavy = s.fails[0];
  if (heavy?.mark === 'fail') return { ...none, ...heavy, word: heavy.head, bad: others(heavy.head), open: left, segs: allClear, spot: { t: heavy.seconds, mark: 'fail' }, rows: passed, items, ...extra };
  // 碰不碰都没查清，先说没查清
  const tight = near && get('gap')!.status === 'fail';
  if (tight && clear?.status === 'pass') {
    const { ids, text } = where(near.row, near.angles);
    const more = ids.length === 1 && near.onward?.[ids[0]];
    return { ...none, mark: 'low_margin', word: '空隙小', head: '空隙小', why: `${text ? `${text} 时` : '停着时'}${label(near.parts[0])}离${label(near.parts[1])}只有 ${near.apart.toFixed(2)} mm`, how: more ? `${jointName(ids[0])}再多转 ${deg(Math.abs(more))} 就碰，往回收一点` : '往回收一点', bad: others('gap'), open: left, segs: allClear, spot: { t: near.seconds, mark: 'low_margin' }, rows: passed, items, ...extra };
  }
  if (heavy && clear?.status === 'pass') return { ...none, ...heavy, word: heavy.head, bad: others(heavy.head), open: left, segs: allClear, spot: { t: heavy.seconds, mark: heavy.mark }, rows: passed, items, ...extra };
  if (clear?.status === 'pass') {
    const bad = s.most ? [s.most] : [];
    const held = s.holding ? '；手上拿的东西碰不碰没查' : '';
    if (checked.complete && !held && !gaps.length && items.every((i) => i.status === 'pass' || s.spare.has(i))) return { ...none, mark: 'pass', word: '全程不碰', head: '全程不碰', why: s.good.length ? `整段 ${sec(total)} 秒不碰；${s.good.join('，')}` : `整段 ${sec(total)} 秒不碰`, how: '', bad, open: '', segs: allClear, rows: passed, items, ...extra };
    const how = s.lacks.length ? b.fill ? `补上${s.lacks.join('、')}，再查` : `补上${s.lacks.slice(0, 3).join('、')}${s.lacks.length > 3 ? `等 ${s.lacks.length} 样` : ''}，写进装配包再查` : left && !bad.length && !noNumbers.length ? '点开看是哪几项' : s.provable ? PROVE : '';
    return { ...none, mark: 'unchecked', word: '没查完', head: '没查完', why: ['整段不碰', left].filter(Boolean).join('；') + held, how, fix: b.fill && s.lacks.length ? { load: true } : null, bad: [...bad, ...noNumbers], segs: allClear, rows: passed, items, ...extra };
  }
  const { lost, torn, until } = clear?.details ?? {};
  const few = (all: string[]) => `${all.slice(0, 2).join('、')}${all.length > 2 ? `等 ${all.length} 个件` : ''}`;
  const known: Pick<Told, 'why' | 'how' | 'fix'> | null = lost?.length ? { why: `${few(lost.map(label))}挨着会动的件，没说跟谁走`, how: '说清跟着谁，或者不动', fix: { ask: lost } }
    : torn?.length ? ((j) => ({ why: `${j ? `${nameOf(j)}跟着${jointName(j.follows!.joint)}转，` : ''}转起来${label(torn[0][0])}和${label(torn[0][1])}的销和孔对不上`, how: '多半是「转多少」填错了，换个方向试试', fix: j ? { joint: j.id } : null }))(torn[0].flatMap((p) => b.joints.filter((x) => x.follows && x.moves.includes(p)))[0])
    : until !== undefined && clear!.details.unknowns?.length === 1 ? { why: until ? `只查完前 ${sec(until)} 秒，时间到了` : '第一行还没查完，时间就到了', how: '再查一次，或者把动作分成两段', fix: null } : null;
  if (known) return { ...none, mark: 'unchecked', word: '没查完', head: '没查完', ...known, why: `${known.why}${clear!.details.unknowns!.length > 1 ? `；没查清的还有 ${clear!.details.unknowns!.length - 1} 处` : ''}`, bad: others('clear'), open: left, spot: tight ? { t: near.seconds, mark: 'low_margin' } : null, items, ...extra };
  const [first, ...rest] = clear?.details.unknowns?.length ? clear.details.unknowns : [(clear?.summary ?? '碰不碰没有结果').replace(/^未查：/, '')];
  const rough = clear?.details.rough?.[0];
  return { ...none, mark: 'unchecked', word: '没查完', head: '没查完', why: `${first}${rest.length ? `；没查清的还有 ${rest.length} 处` : ''}`, how: checked.complete ? '点开看是哪几项' : '再查一次，或者把动作分成两段', bad: others('clear'), open: left, spot: rough ? { t: rough.seconds, mark: 'unchecked' } : tight ? { t: near.seconds, mark: 'low_margin' } : null, items, ...extra };
}

/** 引擎叫人多写几个走线点：在页面上再点也还是贴着，要到装配包里写 */
const PROVE = '要证明够长，在装配包里写走线';
export const itemText = (i: CheckedItem, fill = false) => (!fill ? i.summary : i.id === 'motion.wire' ? '还没填' : i.summary.replace('：在那里多写几个走线点', `。${PROVE}`));
/** 细节里的一行用什么记号 */
export const itemMark = (i: CheckedItem): Mark => (i.status === 'fail' ? (i.category_zh === '余量小' ? 'low_margin' : 'fail') : i.status);
