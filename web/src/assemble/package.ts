// 打开一个装配包（docs/assembly-format.md）：件的名字、准不准，哪里会转、限位、姿势都照它写的来。
// 怎么装的步骤不带进来：这里的步骤要知道孔对孔，包里没有写。
import { type Own, EMPTY, type OwnJoint, waysOf } from '../move/own';
import type { Angles, Joint, Motion } from '../move/motion';
import { ScriptError, fromFile } from '../move/script';
import type { Vec3 } from '../model/types';
import type { Kept } from '../ui/useKept';
import type { Features } from './features';
import { HERE, sub } from './pose';
import { start, type Table } from './table';
import { folderOf } from './unzip';
import type { BenchPart } from './useParts';

/** 一对齿轮的一个：绕哪根轴。写 axis 是说轴不晃；写 axis_hole 是套在销上转，会晃，旁边的 axis 是打开时照那个孔补的，只给「动起来」用 */
interface Wheel { part: string; axis?: { point: Vec3; dir: Vec3 }; axis_hole?: string; teeth?: number; [k: string]: unknown }
export interface Gear { id?: string; a: Wheel; b: Wheel; [k: string]: unknown }
/** 包里关于整套的：照抄着交给引擎 */
export interface Book {
  name: string;
  standard_parts?: Record<string, unknown>;
  fit_rules?: unknown;
  rules?: unknown;
  gears?: Gear[];
  /** 靠没量准的尺寸定位的件 */
  stackups?: Stackup[];
  /** 哪边朝上、舵机用几伏、线怎么走：查动作才用 */
  up?: Vec3;
  volts?: number;
  wires?: Wire[];
  /** 包里写的各根转轴：线绕着哪根走，要和写的时候是同一根 */
  axes?: Record<string, Joint['axis']>;
}
interface Stackup { id: string; label?: string; moves: string | string[]; relative_to: string; [k: string]: unknown }
export interface Wire { id: string; points?: { on: string; at: Vec3; round?: { joint: string; wrap: number } }[]; [k: string]: unknown }
interface Pack {
  schema: string;
  name?: string;
  parts: Record<string, { file: string; sha256: string; kind?: string; label?: string; model?: string; spec?: string; mass_g?: unknown; density_gcm3?: unknown; soft?: boolean }>;
  holes?: { id: string; from: Vec3; to: Vec3 }[];
  steps?: { installed?: string[]; part?: string; with?: string[] }[];
  joints?: Joint[];
  poses?: Record<string, Angles>;
  fixed?: string[];
}

export interface Found { pack: Pack; /** 原文：整套查的时候原样交 */ text: { assembly: string; agreed?: string }; motion: Motion | null; /** 一起选的里面读不懂的、多出来没用上的：各说一句 */ odd: { name: string; why: string; /** 好好的，只是没用上 */ left?: true }[] }
export class PackError extends Error {}
const isObject = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x);

const parse = (text: string): unknown => {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
};
/** 拖进来的里面有没有装配包。没有是 null */
export async function findPackage(files: File[]): Promise<Found | null> {
  const said = files.filter((f) => /\.json$/i.test(f.name));
  const texts = await Promise.all(said.map((f) => f.text()));
  const read = texts.map(parse);
  const packs = read.filter((x): x is Pack & Record<string, unknown> => isObject(x) && /^pac\.assembly\/[12]$/.test(String(x.schema)));
  if (!packs.length) {
    if (said.some((f) => f.name === 'assembly.json')) throw new PackError('assembly.json 读不懂');
    return null;
  }
  if (packs.length > 1) throw new PackError(`里面有 ${packs.length} 个装配包，一次放一个`);
  if (!isObject(packs[0].parts) || !Object.keys(packs[0].parts).length) throw new PackError('assembly.json 里没有写零件');
  // 写错了当成硬的，会误报「掉不出来」：不收
  const vague = Object.entries(packs[0].parts).find(([, p]) => isObject(p) && !['undefined', 'boolean'].includes(typeof p.soft));
  if (vague) throw new PackError(`assembly.json 里 ${vague[0]} 的 soft 要写 true 或 false`);
  // 动作也先看过再上台：名字没写的补上，写错的说是哪一行
  let motion: Motion | null = null;
  const odd: Found['odd'] = [];
  for (const [i, { name }] of said.entries()) {
    const x = read[i];
    if (x === null) odd.push({ name, why: '读不懂，没用上' });
    if (!isObject(x) || !/^pac\.motion\//.test(String(x.schema))) continue;
    if (motion) {
      odd.push({ name, why: '一次只开一段动作，这一段没用上' });
      continue;
    }
    try {
      motion = fromFile(JSON.stringify(x), { joints: packs[0].joints ?? [], poses: packs[0].poses ?? {} });
    } catch (e) {
      odd.push({ name, why: `动作读不懂，没用上${e instanceof ScriptError ? `：${e.line ? `第 ${e.line} 行，` : ''}${e.message}` : ''}` });
    }
  }
  // 要求的确认记录：和 assembly.json 放在一起的那份，pac check 也是这么找的。看不出在哪、又不止一份，就不带：报告里会写没有确认过
  const main = said[read.indexOf(packs[0])];
  const records = said.filter((f) => f.name === 'baseline.json');
  const beside = records.filter((f) => folderOf(f) === folderOf(main));
  const agreed = beside.length === 1 ? [texts[said.indexOf(beside[0])]] : [];
  if (records.length > agreed.length) odd.push({ name: 'baseline.json', why: agreed.length ? '别的文件夹里也有，只用了和 assembly.json 放在一起的那份' : beside.length ? `有 ${beside.length} 份，不知道是哪一份，都没用上` : '没和 assembly.json 放在一起，没用上' });
  return { pack: packs[0], text: { assembly: texts[read.indexOf(packs[0])], ...(agreed.length === 1 && { agreed: agreed[0] }) }, motion, odd };
}

export const shaOf = async (f: File) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', await f.arrayBuffer()))].map((b) => b.toString(16).padStart(2, '0')).join('');

/** 装完以后在上面的件。成组的螺丝写的是组名。步骤里没写，关节、齿轮、线用到的也算：漏了它就是另一台机器 */
function installed({ parts, steps = [], joints = [], fixed = [], gears = [], wires = [] }: Pack & Partial<Book>): string[] {
  const all = Object.keys(parts);
  const turns = [...joints.flatMap((j) => [j.base, ...j.moves]), ...fixed, ...gears.flatMap(bothOf), ...wires.flatMap((w) => (w.points ?? []).map((q) => q.on))];
  const none = turns.filter((id) => !Object.hasOwn(parts, id));
  if (none.length) throw new PackError(`关节、齿轮或线用到的件，零件表里没有：${[...new Set(none)].slice(0, 3).join('、')}`);
  const on = new Set(steps.flatMap((s) => [...(s.installed ?? []), ...(s.with ?? []), ...(s.part ? [s.part] : [])]));
  const some = all.filter((id) => on.has(id) || on.has(id.split('#')[0]));
  return some.length ? all.filter((id) => some.includes(id) || turns.includes(id)) : all;
}
/** 每个件是哪个文件：照指纹认，改过名也认得；缺一个都不开 */
export async function filesFor(pack: Pack, files: File[]): Promise<{ id: string; file: File }[]> {
  const bySha = new Map(await Promise.all(files.filter((f) => /\.(step|stp)$/i.test(f.name)).map(async (f) => [await shaOf(f), f] as const)));
  let ids: string[];
  try {
    ids = installed(pack);
  } catch (e) {
    throw e instanceof PackError ? e : new PackError('assembly.json 里的步骤、关节、齿轮或线写得不对');
  }
  const lack = ids.filter((id) => !bySha.has(pack.parts[id].sha256));
  if (lack.length) {
    const names = lack.map((id) => String(pack.parts[id].file ?? id));
    throw new PackError(`有 ${lack.length} 个零件文件没找到，或者和 assembly.json 写的不是同一版：${names.slice(0, 3).join('、')}${lack.length > 3 ? ' 等' : ''}`);
  }
  return ids.map((id) => ({ id, file: bySha.get(pack.parts[id].sha256)! }));
}

const list3 = (names: string[]) => names.slice(0, 3).join('、') + (names.length > 3 ? ` 等 ${names.length} 个文件` : '');
/** 一起放进来、可是没读的零件文件：不说出来，人会以为都查了。内容一样的读过一份就行。used：读了的；said：写着要的 */
export async function leftOut(files: File[], used: File[], said: { file: string; sha256: string }[], book = '装配包'): Promise<Found['odd']> {
  const read = new Set(await Promise.all(used.map(shaOf)));
  const rest = await Promise.all(files.filter((f) => /\.(step|stp)$/i.test(f.name) && !used.includes(f)).map(async (f) => ({ name: f.name, sha: await shaOf(f) })));
  const lacks = rest.filter((r) => !read.has(r.sha));
  const known = lacks.filter((r) => said.some((p) => p.sha256 === r.sha));
  // 名字对、内容不对：多半是改过的新版，查的可是旧的那份
  const stale = lacks.filter((r) => !known.includes(r) && said.some((p) => String(p.file).split('/').pop() === r.name));
  const other = lacks.filter((r) => !known.includes(r) && !stale.includes(r));
  const names = (rows: typeof rest) => list3(rows.map((r) => r.name));
  return [
    ...(known.length ? [{ name: names(known), why: '装配包的步骤里没用到，没放上台，没查', left: true as const }] : []),
    ...(stale.length ? [{ name: names(stale), why: '和装配包里写的不是同一版，没放上台，没查', left: true as const }] : []),
    ...(other.length ? [{ name: names(other), why: `${book}里没写到它，没放上台，没查`, left: true as const }] : []),
  ];
}

/** 零件都读好了，换成这一页要记的那几样 */
export function benchOf(pack: Pack, motion: Motion | null, read: { id: string; features: Features; mesh: string }[], count: number): Kept {
  const parts = read.map(({ id, features, mesh }): BenchPart => {
    const { label, kind, model, spec, mass_g, density_gcm3, soft } = pack.parts[id];
    const extra = Object.fromEntries(Object.entries({ model, spec, mass_g, density_gcm3, soft: soft ?? false }).filter(([, v]) => v !== undefined));
    return { id, name: label || id, kind: kind ?? 'printed', features, mesh, extra };
  });
  const on = (id: string) => read.some((r) => r.id === id);
  const joints = (pack.joints ?? []).flatMap((j): OwnJoint[] => {
    const moves = j.moves.filter(on);
    if (!on(j.base) || !moves.length) return [];
    const { axis, moves: said, limits } = j.from ?? {};
    const lead = pack.joints!.find((x) => x.id === j.follows?.joint);
    return [{
      id: j.id, label: j.label || j.id, on: { instance: moves[0], axis: j.axis }, base: j.base, moves, limits: j.limits ?? [null, null], ...(j.servo && { servo: j.servo }), ...(j.drawn && { drawn: j.drawn }), ...(j.follows && { follows: { ...j.follows, ...(lead && { ways: waysOf(j.axis, lead.axis) }) } }),
      from: { axis: axis ?? 'person', moves: said ?? 'person', ...(limits && { limits }), ...(j.follows && { follows: 'person' }) },
    }];
  });
  const own: Own = { ...EMPTY, joints, fixed: (pack.fixed ?? []).filter(on), seen: read.map((r) => r.id), poses: pack.poses ?? {}, motion: motion ?? EMPTY.motion };
  const hole = (w: Wheel): Wheel | null => {
    if (w.axis || !w.axis_hole) return w;
    const h = pack.holes?.find((x) => x.id === w.axis_hole);
    return h ? { ...w, axis: { point: h.from, dir: sub(h.to, h.from) } } : null;
  };
  const { standard_parts, fit_rules, rules, stackups, up, volts, wires } = pack as Pack & Partial<Book>;
  const gears = (pack as Partial<Book>).gears?.flatMap((g) => { const [a, b] = [hole(g.a), hole(g.b)]; return a && b ? [{ ...g, a, b }] : []; });
  const book: Book = { name: pack.name || '装配包', ...(standard_parts && { standard_parts }), ...(fit_rules !== undefined && { fit_rules }), ...(rules !== undefined && { rules }), ...(gears?.length && { gears }), ...(stackups?.length && { stackups }), ...(up && { up }), ...(volts !== undefined && { volts }), ...(wires?.length && { wires, axes: Object.fromEntries((pack.joints ?? []).map((j) => [j.id, j.axis])) }) };
  return { parts, table: start({ pieces: read.map(({ id, features }) => ({ id, features, pose: HERE })), held: null, steps: [], book }), own: start(own), count: { current: count } };
}

const bothOf = (g: Gear) => [g.a.part, g.b.part];
const movesOf = (s: Stackup) => (Array.isArray(s.moves) ? s.moves : [s.moves]);
/** 画的时候在哪，现在还在哪 */
const stillIn = (t: Table, ids: string[]) => (id: string) => ids.includes(id) && t.pieces.find((p) => p.id === id)!.pose.every((v, i) => v === HERE[i]);
/** 交给引擎的那几样，只带台上有的件用得着的。ids 头一个是底座；位置按画的样子写，挪开了就不算数。turning：查动作，齿轮只看轴在哪 */
export function bookFor(t: Table, ids: string[], library: string[] = [], turning = false): Omit<Book, 'name'> {
  const { book } = t;
  if (!book) return {};
  const still = stillIn(t, ids);
  const gears = book.gears?.filter((g) => [ids[0], ...bothOf(g)].every(still) && (turning || !(g.a.axis_hole || g.b.axis_hole)))
    .map((g) => { const plain = ({ axis_hole: _, ...w }: Wheel): Wheel => w; return { ...g, a: plain(g.a), b: plain(g.b) }; });
  const stackups = book.stackups?.flatMap((s) => { const moves = movesOf(s).filter((id) => ids.includes(id)); return moves.length && [ids[0], s.relative_to, ...moves].every(still) ? [{ ...s, moves }] : []; });
  const standard_parts = book.standard_parts && Object.fromEntries(Object.entries(book.standard_parts).filter(([k]) => !library.includes(k)));
  return {
    ...(standard_parts && { standard_parts }), ...(book.fit_rules !== undefined && { fit_rules: book.fit_rules }), ...(book.rules !== undefined && { rules: book.rules }),
    ...(gears?.length && { gears }), ...(!turning && stackups?.length && { stackups }),
  };
}
/**
 * 包里写了、件也都在，可是这一步的结果里不会有的：没法交，或者引擎记在别的步上。要说出来，不能当它没有。
 * said：这几个件凑齐的那一步，结果里有没有这一条。here：就是这一步；ever：那一步也问过
 */
export function notAsked(t: Table, ids: string[], nameOf: (id: string) => string, said: (parts: string[]) => { here: boolean; ever: boolean }): string[] {
  const { gears = [], stackups = [] } = t.book ?? {};
  const asked = bookFor(t, ids);
  const has = (all: unknown[] | undefined, x: { id?: unknown }) => !!all?.some((y) => (y as { id?: unknown }).id === x.id);
  return [
    ...gears.filter((g) => bothOf(g).every((id) => ids.includes(id)) && !has(asked.gears, g))
      .map((g) => `${bothOf(g).map(nameOf).join(' 和 ')} 的齿没查：${g.a.axis_hole || g.b.axis_hole ? '套在销上转的齿轮，这一页还不会查' : '件不在画的位置了'}`),
    // 引擎只在两个件头一回凑齐的那一步看齿。那时它们还各在一摊，那一步就没看着
    ...gears.filter((g) => bothOf(g).every((id) => ids.includes(id)) && has(asked.gears, g) && !said(bothOf(g)).ever).map((g) => `${bothOf(g).map(nameOf).join(' 和 ')} 的齿没查：是后来才并到一起的`),
    ...stackups.filter((s) => ids.includes(s.relative_to) && movesOf(s).some((id) => ids.includes(id)) && !has(asked.stackups, s))
      .map((s) => `「${s.label || movesOf(s).filter((id) => ids.includes(id)).map(nameOf).join('、')}」的位置靠没量准的尺寸，差一点会不会撞没查：件不在画的位置了`),
    // 引擎只在头一个件放上去的那一步比，以后放的件没和它比过
    ...stackups.filter((s) => { const now = movesOf(s).filter((id) => ids.includes(id)); return has(asked.stackups, s) && !said(now.slice(0, 1)).here; })
      .map((s) => `「${s.label || movesOf(s).filter((id) => ids.includes(id)).map(nameOf).join('、')}」的位置靠没量准的尺寸，后来放的件会不会碰着它，没查`),
  ];
}

/**
 * 只有查动作才用的。线的走法按画的位置写：它经过的件拿走了、挪开了，绕着的那根转轴不在了、换了（around 说了算），走法就不算数，
 * 只留线长，引擎报「没写走线点」。底座转了个方向，朝上就不是写的那一边了，也不交。
 */
export function strainFor(t: Table, ids: string[], around: (joint: string, a: string, b: string, axis?: Joint['axis']) => boolean): Pick<Book, 'up' | 'volts' | 'wires'> {
  const { up, volts, wires, axes } = t.book ?? {};
  const still = stillIn(t, ids);
  const upright = t.pieces.find((p) => p.id === ids[0])?.pose.every((v, i) => i % 4 === 3 || v === HERE[i]);
  const good = (points: NonNullable<Wire['points']>) => points.every((p, i) => still(p.on) && (!p.round || (i > 0 && around(p.round.joint, points[i - 1].on, p.on, axes?.[p.round.joint]))));
  return {
    ...(up && upright && { up }), ...(volts !== undefined && { volts }),
    ...(wires?.length && { wires: wires.map((w) => { const { points, ...rest } = w; return points && good(points) ? w : rest; }) }),
  };
}
