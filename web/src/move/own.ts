// 自己的零件动起来：哪里会转、记了哪些姿势和动作，和拼装页同一张台面。交给引擎的台面也在这里写（docs/serve-check.md「查一段动作」）。
import type { Known } from '../assemble/ask';
import { type Round, isRound } from '../assemble/features';
import { find } from '../assemble/mate';
import { HERE, unit } from '../assemble/pose';
import { type Table, groupOf } from '../assemble/table';
import type { Servo } from '../assemble/library';
import { type Axis, type Layout, guessMoves } from './guess';
import type { Angles, Joint, Motion, Row } from './motion';

/** 人设的一个关节。轴记的是件上的哪个孔、哪根轴：件挪了，轴跟着走 */
export interface OwnJoint {
  id: string;
  label: string;
  on: { instance: string; feature: string };
  base: string;
  moves: string[];
  limits: [number | null, number | null];
  /** 标准件库里的编号 */
  servo?: string;
  from: { axis: 'person'; moves: 'person' | 'guess'; limits?: 'person' | 'guess' };
}
export interface Own {
  joints: OwnJoint[];
  /** 人说了不动的 */
  fixed: string[];
  /** 猜不出跟谁走、人还没说的 */
  lost: string[];
  poses: Record<string, Angles>;
  motion: Motion;
}
export const EMPTY: Own = { joints: [], fixed: [], lost: [], poses: {}, motion: { schema: 'pac.motion/1', name: '动作 1', rows: [] } };

/** 会一起看的件：拼过的只算拼上的，一步都没记就是台上的全部 */
export function standing(t: Table): string[] {
  if (!t.steps.length) return t.pieces.map((p) => p.id);
  const on = new Set(t.steps.flatMap((s) => groupOf(t, s.id)));
  return t.pieces.filter((p) => on.has(p.id)).map((p) => p.id);
}

/** 这个孔、这根轴在台上的轴线。两头反着看也是同一根，总取同一个朝向 */
export function axisOf(t: Table, on: OwnJoint['on']): Axis | null {
  const f = t.pieces.some((p) => p.id === on.instance) ? find(t.pieces, on) : null;
  return f && isRound(f) ? { point: f.axis.point, dir: unit(f.axis.dir) } : null;
}
/** 点得了的：圆的。同一根轴线上只留最粗的一处，不然叠在一起点不准 */
export function pivotsOf(t: Table, ids: string[]): { instance: string; feature: Round }[] {
  return ids.flatMap((id) => {
    const p = t.pieces.find((x) => x.id === id)!;
    const best = new Map<string, Round>();
    for (const f of p.features.features) if (isRound(f) && f.drawn_diameter > (best.get(f.line)?.drawn_diameter ?? 0)) best.set(f.line, f);
    return [...best.values()].map((f) => ({ instance: id, feature: find(t.pieces, { instance: id, feature: f.id }) as Round }));
  });
}

/** 台上还在、转得起来的关节，写成引擎认的样子。画的样子一律算 0° */
export function jointsOf(t: Table, own: Own): Joint[] {
  const on = standing(t);
  return own.joints.flatMap((j) => {
    const axis = axisOf(t, j.on);
    const moves = j.moves.filter((id) => on.includes(id));
    if (!axis || !on.includes(j.base) || !moves.length) return [];
    const [lo, hi] = j.limits;
    return [{ id: j.id, label: j.label, axis, base: j.base, moves, ...(lo !== null && hi !== null && lo < hi && { limits: [lo, hi] as [number, number] }), ...(j.servo && { servo: j.servo }), from: j.from }];
  });
}

const ownerOf = (js: OwnJoint[], part: string) => js.find((j) => j.moves.includes(part));
/** 从 base 一路往里走，会不会走回 id 自己 */
function loops(js: OwnJoint[], id: string): boolean {
  let at = js.find((j) => j.id === id);
  for (let n = 0; at && n <= js.length; n++) {
    at = ownerOf(js, at.base);
    if (at?.id === id) return true;
  }
  return false;
}

/** 点了件上的一个孔或一根轴：这里是关节，点的那个件会转。base 都找不到（台上只有这一个件）就是 null */
export function addJoint(t: Table, own: Own, layout: Layout, on: OwnJoint['on']): { own: Own; id: string } | null {
  const axis = axisOf(t, on);
  if (!axis) return null;
  const was = ownerOf(own.joints, on.instance);
  const pool = standing(t).filter((id) => ownerOf(own.joints, id) === was);
  const { moves, base, lost } = guessMoves(layout, pool, on.instance, axis, own.joints.flatMap((j) => axisOf(t, j.on) ?? []));
  // 这一节全是它，就装在外面那一节上
  const at = base ?? was?.base;
  if (!at) return null;
  let n = 1;
  while (own.joints.some((j) => j.id === `j${n}`)) n++;
  const joint: OwnJoint = { id: `j${n}`, label: `关节 ${n}`, on, base: at, moves, limits: [null, null], from: { axis: 'person', moves: 'guess' } };
  const joints = [...own.joints.map((j) => (j === was ? { ...j, moves: j.moves.filter((id) => !moves.includes(id)) } : j)), joint];
  if (joints.some((j) => !j.moves.length)) return null;
  return { id: joint.id, own: { ...own, joints, fixed: own.fixed.filter((id) => !moves.includes(id)), lost: [...new Set([...own.lost.filter((id) => !moves.includes(id)), ...lost.filter((id) => !own.fixed.includes(id))])] } };
}

const setJoint = (own: Own, id: string, by: Partial<OwnJoint>): Own => ({ ...own, joints: own.joints.map((j) => (j.id === id ? { ...j, ...by } : j)) });
/** 改名字、限位、舵机 */
export const editJoint = (own: Own, id: string, by: Partial<Pick<OwnJoint, 'label' | 'limits' | 'servo' | 'from'>>) => setJoint(own, id, by);

/** 人说这个件跟不跟着 id 转。改不成的（点的就是转轴那个件、它装在上面的那个件）原样回来 */
export function follow(own: Own, id: string, part: string, on: boolean): Own {
  const j = own.joints.find((x) => x.id === id)!;
  if (part === j.on.instance || part === j.base) return own;
  const home = ownerOf(own.joints, j.base);
  const to = on ? j : home;
  const joints = own.joints.map((x) => {
    const moves = x.moves.filter((p) => p !== part);
    const now = x === to ? [...moves, part] : moves;
    return x.id === id ? { ...x, moves: now, from: { ...x.from, moves: 'person' as const } } : { ...x, moves: now };
  });
  if (joints.some((x) => !x.moves.length || loops(joints, x.id))) return own;
  return { ...own, joints, lost: own.lost.filter((p) => p !== part), fixed: to ? own.fixed.filter((p) => p !== part) : [...new Set([...own.fixed, part])] };
}
/** 只有点的那个件转，别的都留在原来那一节：连成一圈的猜多了，从头点比一个个去掉快 */
export function alone(own: Own, id: string): Own {
  const j = own.joints.find((x) => x.id === id)!;
  return j.moves.reduce((o, p) => (p === j.on.instance ? o : follow(o, id, p, false)), own);
}

const without = (a: Angles, id: string): Angles => Object.fromEntries(Object.entries(a).filter(([k]) => k !== id));
/** 不要这个关节：跟着它的回到原来那一节，姿势和动作里也没有它了 */
export function dropJoint(own: Own, id: string): Own {
  const j = own.joints.find((x) => x.id === id)!;
  const home = ownerOf(own.joints, j.base);
  const trim = (to: Row['to']) => (typeof to === 'string' ? to : without(to, id));
  const { start } = own.motion;
  const rows = own.motion.rows.map((r) => ({ ...r, to: trim(r.to) })).filter((r) => typeof r.to === 'string' || Object.keys(r.to).length);
  return {
    ...own,
    joints: own.joints.flatMap((x) => (x.id === id ? [] : [x.id === home?.id ? { ...x, moves: [...x.moves, ...j.moves] } : x])),
    lost: own.lost.filter((p) => !j.moves.includes(p)),
    poses: Object.fromEntries(Object.entries(own.poses).map(([k, a]) => [k, without(a, id)])),
    motion: { ...own.motion, rows, ...(start !== undefined && { start: trim(start) }) },
  };
}

/** 选了舵机，行程先填成从画的样子两边各一半。人自己定过的不动 */
export function withServo(own: Own, id: string, servo: string | undefined, servos: Record<string, Servo>): Own {
  const j = own.joints.find((x) => x.id === id)!;
  const half = servo && servos[servo]?.travel_deg ? servos[servo].travel_deg.value / 2 : null;
  const { limits: _, ...from } = j.from;
  if (j.from.limits === 'person') return setJoint(own, id, { servo });
  return setJoint(own, id, { servo, limits: half ? [-half, half] : [null, null], from: half ? { ...from, limits: 'guess' } : from });
}

export interface AskedMove { table: { schema: 'pac.table/1'; name: string; [k: string]: unknown }; motion: Motion }
/** 交给引擎的：台上的件现在都在哪、哪里会转、这一段动作。怎么装上去的它不看，所以只写「都装好了」 */
export function askMove(t: Table, own: Own, parts: Known[], servos: Record<string, Servo>): AskedMove | null {
  const joints = jointsOf(t, own);
  if (!joints.length || !own.motion.rows.length) return null;
  const ids = standing(t);
  const mine = new Set(joints.map((j) => j.id));
  const clean = (a: Angles) => Object.fromEntries(Object.entries(a).filter(([k]) => mine.has(k)));
  // 库里的件自己带着数，不用再写
  const here = parts.filter((p) => p.library && ids.includes(p.id)).map((p) => p.library);
  const used = [...new Set(joints.flatMap((j) => (j.servo && !here.includes(j.servo) ? [j.servo] : [])))];
  const to = (r: Row['to']) => (typeof r === 'string' ? r : clean(r));
  return {
    table: {
      schema: 'pac.table/1', name: '动起来',
      instances: ids.map((id) => {
        const p = t.pieces.find((x) => x.id === id)!;
        const { name, kind, library } = parts.find((x) => x.id === id)!;
        return { id, file: p.features.sha256, pose: p.pose, label: name, ...(library ? { library } : { kind }) };
      }),
      steps: [{ id: '1', action: 'state', installed: ids }],
      joints, poses: Object.fromEntries(Object.entries(own.poses).map(([k, a]) => [k, clean(a)])),
      fixed: own.fixed.filter((id) => ids.includes(id) && !joints.some((j) => j.moves.includes(id))),
      ...(used.length && { standard_parts: Object.fromEntries(used.map((s) => [s, servos[s]])) }),
    },
    motion: { ...own.motion, rows: own.motion.rows.map((r) => ({ ...r, to: to(r.to) })), ...(own.motion.start !== undefined && { start: to(own.motion.start) }) },
  };
}

/** 一步都没拼、又不在文件里画的位置：照文件摆回去，多半就是拼好的样子 */
export const scattered = (t: Table) => !t.steps.length && !t.held && t.pieces.some((p) => p.pose.some((v, i) => v !== HERE[i]));
