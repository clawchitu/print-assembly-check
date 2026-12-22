// 舵机托不托得住、线够不够长：引擎一个关节一条、一根线一条，这里挑最该说的一句。数和判断都是引擎的。
import type { Mark } from '../model/model';
import { type Joint, type Motion, nameOf } from './motion';
import type { CheckedItem } from './result';
import { MINE } from './wires';

interface Num { value: number; source: string; range?: [number, number] | null }
interface Torque { joint: string; volts?: string | null; load_g?: number | null; stall_kgcm?: Num | null; missing?: { what: string; wire?: string }[]; why?: string[]; needs_kgcm?: number; part_of_allowed?: number; estimated?: string[]; as_solid?: string[]; row?: number; seconds?: number }
interface Reach { wire?: string; blocked?: { part: string } | null; length?: Num | null; needs?: number; row?: number; seconds?: number; why?: string[] }
export interface Line { mark: Mark; text: string }
export interface Strain {
  /** 不行的，先说第一条 */
  fails: (Line & { head: string; why: string; how: string; row: number; seconds: number })[];
  /** 没有不行的时候，最吃力的那一句 */
  most: Line | null;
  /** 不算进「还有几项没查」的：引擎永远不会查的、已经说过的 */
  quiet: Set<CheckedItem>;
  /** 引擎永远不会查的那几样，绿的时候也得看得见 */
  never: string;
  /** 只剩这几条没查，别的都过，还能算过 */
  spare: Set<CheckedItem>;
  /** 缺什么 */
  lacks: string[];
  /** 有线够不够长说不准 */
  provable: boolean;
  /** 单说一行的没查：舵机没有数，够不够长说不准的线一根一句 */
  reach: Line[];
  /** 线没查的原因，单说一行 */
  noWire: string;
  /** 都过了怎么说 */
  good: string[];
  /** 手上拿着东西 */
  holding: boolean;
  /** 按什么算的 */
  by: string;
}
const at = (row: number, s: number) => `第 ${row} 行 ${s.toFixed(2)} 秒`;
/** 自己填的线，交上去缺东西的：没别的说法就是这个 */
export const GONE = '经过的件拿走了';
const GRIP = /夹东西的力/;
const rank = (i: CheckedItem) => (i.status === 'fail' ? (i.category_zh === '余量小' ? 1 : 0) : i.status === 'unchecked' ? 2 : 3);

/** 手上真拿着东西。写了 0 克的是空手；写得看不懂的当拿着 */
export function holds(load: Motion['load']): boolean {
  if (!load) return false;
  const g = load.grams as { value?: unknown; range?: unknown } | number | null | undefined;
  return !(g === 0 || (typeof g === 'object' && g?.value === 0 && !g.range));
}
/** 引擎永远不会查的那两条：编号要一模一样、没查、没带明细。人起的编号可能也叫 dynamic、pinch 开头 */
const NEVER = ['motion.torque.dynamic', 'motion.wire.pinch'];

/** fill：缺的重量、电压、线在这一页上能填；线怎么走写不细，证明不了够长，单说一行。holding：手上拿着东西，看动作里写的，不看结果 */
export function strainOf(items: CheckedItem[], joints: Joint[], fill = false, holding = false, label = (part: string) => part, noStall = false): Strain {
  const of = (kind: string) => items.filter((i) => i.id.startsWith(`motion.${kind}`));
  const spare = new Set(items.filter((i) => NEVER.includes(i.id) && i.status === 'unchecked' && !Object.keys(i.details ?? {}).length));
  const torques = of('torque.').filter((i) => !spare.has(i)).map((i) => ({ i, d: i.details as unknown as Torque }));
  const wires = of('wire').filter((i) => !spare.has(i) && i.id !== 'motion.wire').map((i) => ({ i, d: i.details as unknown as Reach }));
  const none = items.find((i) => i.id === 'motion.wire');
  const quiet = new Set([...spare, ...(none ? [none] : [])]);
  const never = spare.size ? `起步急停的冲力、摩擦、夹东西的力${wires.length ? '、线会不会被夹、磨到' : ''}` : '';
  const empty: Strain = { fails: [], most: null, reach: [], provable: false, noWire: '', quiet, never, spare, lacks: [], good: [], holding, by: '' };
  if (!torques.length && !wires.length) return { ...empty, most: { mark: 'unchecked', text: '舵机托不托得住、线够不够长没查' } };
  const name = (id: string) => { const j = joints.find((x) => x.id === id); return j ? nameOf(j) : id; };
  torques.sort((x, y) => rank(x.i) - rank(y.i) || (y.d.part_of_allowed ?? -1) - (x.d.part_of_allowed ?? -1));
  const fails = [
    ...torques.filter(({ i }) => i.status === 'fail').map(({ i, d }) => {
      const [low, who, when] = [i.category_zh === '余量小', name(d.joint), at(d.row ?? 0, d.seconds ?? 0)];
      const guess = d.stall_kgcm?.source === 'estimated' ? '（估）' : '';
      const head = `${low ? '吃力' : '带不动'}：${who}`;
      return {
        mark: (low ? 'low_margin' : 'fail') as Mark, head, text: head, row: d.row ?? 0, seconds: d.seconds ?? 0,
        why: low ? `${when}：超过了${who}能长时间撑的（估）` : `${when}：${who}要 ${(d.needs_kgcm ?? 0).toFixed(1)} kg·cm${d.estimated?.some((x) => x.endsWith('的重量')) || d.as_solid?.length ? '（估）' : ''}，堵转才 ${(d.stall_kgcm?.value ?? 0).toFixed(1)}${guess}`,
        how: low ? '别在这个姿势久停，或者少拿一点' : '少拿一点，或者换劲大的舵机',
      };
    }),
    ...wires.filter(({ i }) => i.status === 'fail').map(({ i, d }) => {
      const who = i.title.split('：')[0];
      const short = (d.needs ?? 0) - Math.max(d.length?.value ?? 0, d.length?.range?.[1] ?? 0);
      const text = `${who}${d.length?.source === 'estimated' || d.wire?.startsWith(MINE) ? '至少' : ''}短 ${short < 1 ? short.toFixed(1) : Math.ceil(short)} mm${d.length?.source === 'estimated' ? '（线长是估的）' : ''}（第 ${d.row} 行，第 ${(d.seconds ?? 0).toFixed(2)} 秒）`;
      return { mark: 'fail' as Mark, head: `线不够长：${who}`, text, why: text, how: '换长一点的线，或者改走法', row: d.row ?? 0, seconds: d.seconds ?? 0 };
    }),
  ].sort((x, y) => Number(x.mark !== 'fail') - Number(y.mark !== 'fail'));

  // 夹爪引擎一律说不准，数又小：除非只有它，不拿它当那一句
  const said = torques.filter(({ i, d }) => i.status !== 'fail' && d.part_of_allowed !== undefined);
  const lead = said.find(({ d }) => !d.why?.some((w) => GRIP.test(w))) ?? said[0];
  const share = (d: Torque) => `${Math.round(d.part_of_allowed! * 100)}%（估）`;
  const most = !lead || fails.length ? null
    : lead.i.status === 'pass' ? { mark: 'pass' as Mark, text: `${torques.some(({ i }) => i.status !== 'pass') ? '查过的里面，' : ''}${name(lead.d.joint)}最吃力：第 ${lead.d.seconds!.toFixed(2)} 秒用到 ${share(lead.d)}` }
    : { mark: 'unchecked' as Mark, text: `${name(lead.d.joint)}托不托得住说不准：第 ${lead.d.seconds!.toFixed(2)} 秒用到 ${share(lead.d)}` };
  if (most?.mark === 'unchecked') quiet.add(lead!.i);

  if (noStall) for (const { i } of torques) if (i.status === 'unchecked') quiet.add(i);
  const any = (f: (d: Torque) => boolean | undefined) => torques.some(({ i, d }) => i.status === 'unchecked' && f(d));
  const odd = wires.filter(({ d }) => d.why?.some((w) => w.startsWith('没写')));
  const noWire = !!none || odd.length > 0;
  if (fill) for (const { i } of odd) quiet.add(i);
  // 两点之间是直线，真的线还要长：给出来的数是「至少」
  const loose = fill ? wires.filter(({ i, d }) => i.status === 'unchecked' && d.needs !== undefined) : [];
  for (const { i } of loose) quiet.add(i);
  // 没填线长的另有一句（wires.ts 的 gapsOf），不说两遍
  const reach = loose.filter(({ d }) => d.length || !d.wire?.startsWith(MINE)).map(({ i, d }) => ({ mark: 'unchecked' as Mark, text: `${i.title.split('：')[0]}够不够长说不准：最长的一刻至少要 ${Math.ceil(d.needs!)} mm${d.blocked ? `，贴着${label(d.blocked.part)}` : d.wire?.startsWith(MINE) && !d.why?.length ? '，网页上点的走线不够细' : ''}` }));
  const lacks = noStall ? [] : [
    any((d) => d.why?.some((w) => w.includes('（up）'))) && (fill ? '哪面朝下' : '朝上'), any((d) => d.volts === null) && '电压', any((d) => d.missing?.some((m) => m.what.startsWith('重量') && !(fill && m.wire && !m.wire.startsWith(MINE)))) && '重量',
    any((d) => d.load_g === null) && '手上拿多重', any((d) => d.why?.some((w) => w.includes('没写拿在哪'))) && '手上的东西在哪', noWire && !fill && '线',
  ].filter((x) => typeof x === 'string');
  const first = torques[0]?.d;
  const passed = (all: { i: CheckedItem }[]) => all.length > 0 && all.every(({ i }) => i.status === 'pass');
  return {
    fails, most, reach: [...(noStall && torques.some(({ i }) => i.status === 'unchecked') ? [{ mark: 'unchecked' as Mark, text: '装配包里的舵机没写堵转力矩，托不托得住查不了' }] : []), ...reach], provable: reach.length > 0, noWire: !fill || !noWire ? '' : none ? '还没填' : odd.every(({ d }) => d.wire?.startsWith(MINE)) ? GONE : '装配包没写全，或者件不在画的位置了', quiet, never, spare, lacks, good: [...(passed(torques) ? [joints.some((j) => !j.follows && !j.servo) ? '选了舵机的几个托得住（估）' : '舵机托得住（估）'] : []), ...(passed(wires) ? ['线够长'] : [])],
    holding,
    by: first?.volts && typeof first.load_g === 'number' ? `按 ${first.volts} V、${first.load_g ? `手上拿 ${first.load_g} 克` : '空手'}算` : '',
  };
}
