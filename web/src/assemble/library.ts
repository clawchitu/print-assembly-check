// 标准件库：买来的件，每个数写着从哪来的。tools/export_library.py 从 src/pac/library 写出来，两边的指纹有测试对着。
import type { Features } from './features';

/** 一个尺寸，写法和引擎的一样 */
export interface Size {
  name: string;
  unit: string;
  value: number;
  range?: [number, number];
  source: 'drawing' | 'measured' | 'estimated';
  /** 备注和出处 */
  note: string;
}
/** 舵机的数，写法和装配包里的一样，照抄着交给引擎 */
interface Figure { value: number; source: string; range?: [number, number]; note?: string }
export interface Servo { travel_deg?: Figure; stall_kgcm?: Record<string, Figure>; speed_dps?: Record<string, Figure> }
export interface Item {
  id: string;
  label: string;
  /** 同一组里按长短挑的，头下面的长 */
  length?: string;
  kind: string;
  /** exact：照标准画的；schematic：示意 */
  model: string;
  sha256: string;
  sizes: Size[];
  servo?: Servo;
  features: Features;
  mesh: string;
}
export type Family = 'screw' | 'tapping' | 'pin' | 'insert' | 'nut' | 'bearing' | 'servo' | 'horn';
export interface Group {
  id: string;
  family: Family;
  name: string;
  note: string;
  items: Item[];
}
interface Library {
  schema: 'pac.web-library/1';
  groups: Group[];
}

/** 网页上的模型放在这个文件夹里，和样例的分开 */
export const LIBRARY = 'library/';
let file: Promise<Group[]> | null = null;
export function loadLibrary(): Promise<Group[]> {
  file ??= fetch(`${import.meta.env.BASE_URL}${LIBRARY}library.json`)
    .then((r): Promise<Library> => (r.ok ? r.json() : Promise.reject(new Error())))
    .then((l) => l.groups)
    .catch((e) => {
      file = null;
      throw e;
    });
  return file;
}

/** 有数的舵机：编号 → 名字和数 */
export const servosOf = (groups: Group[]) => groups.flatMap((g) => g.items.flatMap((i) => (i.servo ? [{ id: i.id, name: i.label, servo: i.servo }] : [])));

export const FAMILY: Record<Family, string> = { screw: '螺丝', tapping: '自攻螺丝', pin: '销', insert: '热熔铜螺母', nut: '螺母', bearing: '轴承', servo: '舵机', horn: '舵盘' };
/** 人会怎么叫它 */
const ALSO: Record<Family, string> = { screw: '螺丝 螺钉 机丝 内六角 杯头 screw din912', tapping: '螺丝 螺钉 自攻 screw', pin: '销 定位销 销钉 pin', insert: '螺母 铜螺母 热熔 嵌件 insert', nut: '螺母 螺帽 nut din934', bearing: '轴承 bearing', servo: '舵机 servo', horn: '舵盘 舵臂 摆臂 horn' };

/** 没量过的数：引擎用到它就报未查 */
export const unsure = (s: Size) => s.source === 'estimated' && !s.range;
/** 放上去以后结果会怎样，要先说的。照标准画的没有要说的 */
export function caution(g: Group, i: Item): { tag: string; text: string } | null {
  if (i.model === 'exact') return null;
  if (g.family === 'tapping' || g.family === 'insert') return { tag: '没量过', text: '没有统一的标准，也没量过。装它的那一步会写没查。' };
  return { tag: '示意', text: `外形是示意的。离它不到 1 mm 的、靠它定位的，会写没查。${g.family === 'servo' ? '线和插头没画，要自己留位置，检查程序不会替你查。' : ''}` };
}
const tidy = (n: number) => String(Number(n.toFixed(3)));
export const sizeText = (s: Size) => `${tidy(s.value)}${s.unit === '°' ? '' : ' '}${s.unit}`;
export const rangeText = (s: Size) => (s.range ? `${tidy(s.range[0])} 到 ${tidy(s.range[1])}` : '');
const TABLE: Partial<Record<Family, string>> = { screw: '标准表', pin: '标准表', nut: '标准表', bearing: '目录' };
export const sourceText = (s: Size, f: Family) => (unsure(s) ? (f === 'tapping' || f === 'insert' ? '标称，没量过' : '没写误差') : { drawing: TABLE[f] ?? '规格书', measured: '量过', estimated: '估的' }[s.source]);

const flat = (s: string) => s.toLowerCase().replace(/[×*]/g, 'x').replace(/[φø⌀]/g, 'f');
/** 「m3 8」「3×8」「轴承」「sc09」都找得到。先写粗细再写长 */
export function search(groups: Group[], words: string): Group[] {
  const all = flat(words).replace(/(\d)\s*(mm|毫米)/g, '$1').replace(/(\d)x(?=\d)/g, '$1 ').split(/[\s，,]+/).filter(Boolean);
  const sizes = all.filter((w) => /^(m|pa|f)?\d{1,2}(\.\d+)?$/.test(w));
  const text = all.filter((w) => !sizes.includes(w));
  return groups.flatMap((g) => {
    const name = flat(`${g.id} ${g.name} ${ALSO[g.family]}`);
    if (!text.every((w) => name.includes(w))) return [];
    const inName: string[] = flat(g.name).match(/(m|pa|f)?\d+(\.\d+)?/g) ?? [];
    const own = (w: string) => inName.some((n) => n === w || (/^\d/.test(w) && n.replace(/^\D+/, '') === w));
    const items = g.items.filter(({ length }) => {
      if (length === undefined) return sizes.every(own);
      const [first, ...rest] = sizes;
      if (first === undefined) return true;
      return rest.length ? own(first) && rest.every((w) => w === length) : own(first) || first === length;
    });
    return items.length ? [{ ...g, items }] : [];
  });
}
