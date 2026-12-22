// 舵机托不托得住要的几样：哪面朝下、舵机用几伏、件多重、手上拿多重。人说过的才交给引擎，没说的它报未查。
import type { Known } from '../assemble/ask';
import type { Item, Servo } from '../assemble/library';
import { turned } from '../assemble/pose';
import type { Table } from '../assemble/table';
import type { Pose, Vec3 } from '../model/types';
import { type Joint, nameOf } from './motion';

export type Stuff = 'pla' | 'petg' | 'abs' | 'tpu' | 'steel' | 'brass';
interface Dim { value: number; source: string; range?: [number, number]; note?: string }
/** g/cm³。同一种料各家不一样，上下限是查到的最小和最大；引擎按「0 到实心」算，看的是上限 */
const POLYMAKER = 'wiki.polymaker.com 的 Technical Data at a Glance，各款里最小和最大的';
export const STUFF: Record<Stuff, { name: string; note?: string; density: Dim }> = {
  pla: { name: 'PLA', note: '掺金属粉的要称', density: { value: 1.24, source: 'estimated', range: [1.17, 1.37], note: POLYMAKER } },
  petg: { name: 'PETG', density: { value: 1.25, source: 'estimated', range: [1.24, 1.3], note: POLYMAKER } },
  abs: { name: 'ABS、ASA', density: { value: 1.04, source: 'estimated', range: [1.04, 1.13], note: POLYMAKER } },
  tpu: { name: 'TPU', density: { value: 1.21, source: 'estimated', range: [1.16, 1.22], note: POLYMAKER } },
  brass: { name: '黄铜', density: { value: 8.5, source: 'estimated', range: [8.4, 8.73], note: '英文维基百科 Brass 条目写 8.4～8.73' } },
  steel: { name: '钢', density: { value: 7.81, source: 'estimated', range: [7.67, 8], note: '轴承钢 100Cr6：Lucefin 的材料卡写 7.81，totalmateria.com 写 7.67～8' } },
};
export type Made = { grams: number } | { of: Stuff };
/** 人说过的。没说过的不在里面 */
export interface Burden {
  /** 哪边朝上，台面坐标；stood：说的时候各个件怎么摆的 */
  up?: { dir: Vec3; stood: Record<string, Pose> };
  /** 舵机接几伏 */
  volts?: number;
  /** 零件文件的指纹 → 多重，或者什么料：同一个文件的一样重；who：说的时候台上有哪几个这样的件、各是什么 */
  made?: Record<string, { said: Made; who: Record<string, string> }>;
}

/** 六个面，朝外：点哪个，哪个朝下 */
export const SIDES: Vec3[] = [[0, 0, -1], [0, 0, 1], [0, -1, 0], [0, 1, 0], [-1, 0, 0], [1, 0, 0]];
const AXES: Vec3[] = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
/** 说的时候在台上的件都还在，一个都没转过方向，才还算数。少了一个也重新问：换下来的可能就是底座 */
export function upNow(t: Table, b: Burden | undefined): Vec3 | null {
  if (!b?.up) return null;
  const { dir, stood } = b.up;
  const all = Object.entries(stood);
  const asWas = ([id, pose]: [string, Pose]) => {
    const now = t.pieces.find((p) => p.id === id)?.pose;
    return !!now && AXES.every((v) => { const [x, y] = [turned(now, v), turned(pose, v)]; return x.every((n, i) => Math.abs(n - y[i]) < 1e-6); });
  };
  return all.length && all.every(asWas) ? dir : null;
}
export const standOn = (t: Table, ids: string[], side: Vec3): NonNullable<Burden['up']> => ({ dir: side.map((v) => -v || 0) as Vec3, stood: Object.fromEntries(t.pieces.filter((p) => ids.includes(p.id)).map((p) => [p.id, p.pose])) });

/** 哪些件的重量用得着：有舵机的关节带着转的，一路带到头 */
export function carried(joints: Joint[], ids: string[]): string[] {
  const holder = (part: string) => joints.find((j) => j.moves.includes(part));
  const driven = (j: Joint) => j.servo ?? joints.find((x) => x.id === j.follows?.joint)?.servo;
  return ids.filter((id) => {
    for (let j = holder(id), n = 0; j && n <= joints.length; j = holder(j.base), n++) if (driven(j)) return true;
    return false;
  });
}
/** 引擎已经有它的重量：装配包写在件上、写在规格里的，库里的 */
function weighed({ library, extra }: Known, item: Item | undefined, t: Table): boolean {
  if (library) return !!item?.sizes.some((s) => s.name === '重');
  const spec = extra?.spec === undefined ? undefined : (t.book?.standard_parts?.[extra.spec] as { mass_g?: unknown } | undefined);
  // 示意模型的体积不准，写了密度也不算
  return extra?.mass_g !== undefined || spec?.mass_g !== undefined || (extra?.density_gcm3 !== undefined && extra.model !== 'schematic');
}
/** 说得出是什么料就够：体积准，又是一种料的。买来的舵机、电路板只能称 */
const plainOf = ({ kind, extra }: Known, item: Item | undefined) => (item?.model ?? extra?.model ?? 'exact') === 'exact' && kind !== 'bought';
/** 台上哪几个件是这个文件的、各是什么：说多重的时候记下来，变了一样就当没说。拿走又放进来的是另一个件，没人说过它 */
export const whoNow = (t: Table, parts: Known[], sha: string): Record<string, string> => Object.fromEntries(t.pieces.filter((p) => p.features.sha256 === sha).map(({ id }) => {
  const p = parts.find((x) => x.id === id);
  return [id, [p?.kind, p?.library, p?.extra?.model].join('|')];
}));
/** 这一件交不交人说的重量。清单上写的和交给引擎的都从这里出 */
export function saidOf(p: Known, sha: string, t: Table, parts: Known[], items: Item[], b: Burden | undefined): Made | null {
  const item = p.library ? items.find((i) => i.id === p.library) : undefined;
  const { said, who } = b?.made?.[sha] ?? {};
  if (!said || !who || (p.library && !item) || weighed(p, item, t)) return null;
  const now = whoNow(t, parts, sha);
  if (Object.keys({ ...who, ...now }).some((id) => who[id] !== now[id])) return null;
  return 'of' in said && !plainOf(p, item) ? null : said;
}
export interface Row {
  /** 哪几个文件：同一种螺丝常常一颗一个文件 */
  shas: string[];
  name: string;
  /** 台上有几个 */
  count: number;
  said: Made | null;
  /** 说得出是什么料就够。体积不准的、舵机这种一个件好几样料的，只能称 */
  plain: boolean;
  /** 螺丝、销、轴承这类。别的多半是打印的，可是要人说 */
  standard: boolean;
}
const sameSaid = (x: Made | null, y: Made | null) => JSON.stringify(x) === JSON.stringify(y);
/** 还要人说多重的，一个文件一行；螺丝这类写了规格又同规格、名字只差尾巴上编号的也并成一行：没写规格的不并，「M3」「M8」也像编号。装配包里写了的、库里有的不列 */
export function rowsOf(t: Table, joints: Joint[], ids: string[], parts: Known[], items: Item[], b: Burden | undefined): Row[] {
  const out = new Map<string, Row>();
  for (const id of carried(joints, ids)) {
    const p = parts.find((x) => x.id === id)!;
    const { name, kind, library, extra } = p;
    const item = library ? items.find((i) => i.id === library) : undefined;
    // 库还没取到，不知道它有没有重量、准不准：先不问
    if (library && !item) continue;
    if (weighed(p, item, t)) continue;
    const { sha256: sha } = t.pieces.find((p) => p.id === id)!.features;
    const [said, plain] = [saidOf(p, sha, t, parts, items, b), plainOf(p, item)];
    const kin = name.replace(/ [a-z]?\d*$/i, '');
    const key = kind === 'standard' && extra?.spec !== undefined ? `${kin}|${extra.spec}` : sha;
    const was = out.get(key);
    if (was) {
      was.count++;
      was.plain &&= plain;
      // 说得不一样的，这一行当没说
      if (!sameSaid(was.said, said)) was.said = null;
      if (!was.shas.includes(sha)) [was.shas, was.name] = [[...was.shas, sha], kin];
    } else out.set(key, { shas: [sha], name, count: 1, said, plain, standard: kind === 'standard' });
  }
  return [...out.values()].sort((x, y) => Number(x.standard) - Number(y.standard));
}
/** 写进台面的那一件 */
export function massOf(m: Made | null): { mass_g?: Dim; density_gcm3?: Dim } {
  if (!m) return {};
  return 'of' in m ? { density_gcm3: STUFF[m.of].density } : { mass_g: { value: m.grams, source: 'measured', note: '在网页上填的' } };
}

/** 用到的舵机各有几伏的堵转力矩；给不出的写是谁没有 */
export function voltsOf(joints: Joint[], servos: Record<string, Servo>, names: Record<string, string>): { volts: number; lacks: { name: string; joints: string[] }[] }[] {
  const used = [...new Set(joints.flatMap((j) => j.servo ?? []))];
  const has = (id: string) => Object.keys(servos[id]?.stall_kgcm ?? {});
  return [...new Set(used.flatMap(has))].sort((x, y) => Number(x) - Number(y)).map((v) => ({ volts: Number(v), lacks: used.filter((id) => !has(id).includes(v)).map((id) => ({ name: (names[id] ?? id).split(' ')[0], joints: joints.filter((j) => j.servo === id).map(nameOf) })) }));
}
