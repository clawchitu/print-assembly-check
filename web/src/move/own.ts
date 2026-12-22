// 自己的零件动起来：哪里会转、记了哪些姿势和动作，和拼装页同一张台面。交给引擎的台面也在这里写（docs/serve-check.md「查一段动作」）。
import type { Known } from '../assemble/ask';
import { type Round, isRound } from '../assemble/features';
import { find } from '../assemble/mate';
import { bookFor, strainFor } from '../assemble/package';
import { HERE, placed, sub, turned, unit } from '../assemble/pose';
import { type Table, groupOf } from '../assemble/table';
import type { Servo } from '../assemble/library';
import { type Axis, type Layout, guessMoves, sameLine } from './guess';
import type { Angles, Joint, Motion, Row } from './motion';

/** 人设的一个关节。轴记的是件上的哪个孔、哪根轴：件挪了，轴跟着走 */
export interface OwnJoint {
  id: string;
  label: string;
  on: { instance: string; feature?: string; /** 装配包里直接写的轴线，按件画的位置 */ axis?: Axis };
  base: string;
  moves: string[];
  limits: [number | null, number | null];
  /** 画的样子算几度，不写是 0 */
  drawn?: number;
  /** 自己不带动力，跟着别的关节转 */
  follows?: { joint: string; ratio: number };
  /** 标准件库里的编号 */
  servo?: string;
  from: { axis: 'person' | 'guess'; moves: 'person' | 'guess'; limits?: 'person' | 'guess' };
  /** 猜多了、只留了点的那个：连着它一起动的还不会设，页面要说 */
  only?: true;
}
export interface Own {
  joints: OwnJoint[];
  /** 人说了不动的 */
  fixed: string[];
  /** 猜不出跟谁走、人还没说的 */
  lost: string[];
  /** 人说过跟谁走的，不再问第二遍 */
  told: string[];
  /** 猜的时候在台上的。后来才放上来的，没人猜过也没人说过 */
  seen: string[];
  poses: Record<string, Angles>;
  motion: Motion;
}
export const EMPTY: Own = { joints: [], fixed: [], lost: [], told: [], seen: [], poses: {}, motion: { schema: 'pac.motion/1', name: '动作 1', rows: [] } };

/** 会一起看的件：拼过的只算拼上的，一步都没记就是台上的全部 */
export function standing(t: Table): string[] {
  if (!t.steps.length) return t.pieces.map((p) => p.id);
  const on = new Set(t.steps.flatMap((s) => groupOf(t, s.id)));
  return t.pieces.filter((p) => on.has(p.id)).map((p) => p.id);
}

/** 这个孔、这根轴在台上的轴线。朝哪头照件上画的 */
export function axisOf(t: Table, on: OwnJoint['on']): Axis | null {
  const p = t.pieces.find((x) => x.id === on.instance);
  if (p && on.axis) return { point: placed(p.pose, on.axis.point), dir: unit(turned(p.pose, on.axis.dir)) };
  const f = p && on.feature ? find(t.pieces, { instance: p.id, feature: on.feature }) : null;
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

const ownerOf = <J extends { moves: string[] }>(js: J[], part: string) => js.find((j) => j.moves.includes(part));

/** 台上还在、转得起来的关节，写成引擎认的样子。跟着转的，领头的转不了它也转不了 */
export function jointsOf(t: Table, own: Own): Joint[] {
  const on = standing(t);
  const all = own.joints.flatMap((j) => {
    const axis = axisOf(t, j.on);
    const moves = j.moves.filter((id) => on.includes(id));
    // 装在上面的那个件拿走了，换成同一节里还在的
    const home = ownerOf(own.joints, j.base);
    const base = on.includes(j.base) ? j.base : on.find((id) => ownerOf(own.joints, id) === home && !own.lost.includes(id));
    if (!axis || !base || !moves.includes(j.on.instance)) return [];
    const [lo, hi] = j.limits;
    return [{ id: j.id, label: j.label, axis, base, moves, ...(lo !== null && hi !== null && lo < hi && { limits: [lo, hi] as [number, number] }), ...(j.servo && { servo: j.servo }), ...(j.drawn && { drawn: j.drawn }), ...(j.follows && { follows: j.follows }), from: j.from }];
  });
  return all.filter((j) => !j.follows || all.some((x) => x.id === j.follows!.joint));
}
/** 台上说不准跟谁走的：猜不出的、设完关节才放上来的、它那个关节现在转不起来的。有一个就不交给引擎：当它不动去查，会报出假的「通过」 */
export function unsure(t: Table, own: Own): string[] {
  if (!own.joints.length) return [];
  const works = new Set(jointsOf(t, own).map((j) => j.id));
  return standing(t).filter((id) => {
    const j = ownerOf(own.joints, id);
    return own.lost.includes(id) || !(own.seen.includes(id) || own.told.includes(id)) || (j && !works.has(j.id));
  });
}

/** 从 base 一路往里走，会不会走回 id 自己 */
function loops(js: OwnJoint[], id: string): boolean {
  let at = js.find((j) => j.id === id);
  for (let n = 0; at && n <= js.length; n++) {
    at = ownerOf(js, at.base);
    if (at?.id === id) return true;
  }
  return false;
}
/** 每个关节：点的那个件在自己这一节里，不绕成圈 */
const sound = (js: OwnJoint[]) => js.every((j) => j.moves.includes(j.on.instance) && !loops(js, j.id));

/**
 * 点了件上的一个孔或一根轴：这里是关节，点的那个件会转。这根轴线上没有别的件、分不清是哪个转，就是 null。
 * 点的那个件自己就是外面那个关节的转轴件（在肘那里点了大臂上的孔）：它得留在肩上，换成轴线另一边的转
 */
export function addJoint(t: Table, own: Own, layout: Layout, on: OwnJoint['on'], other = false): { own: Own; id: string } | null {
  const axis = axisOf(t, on);
  if (!axis) return null;
  const was = ownerOf(own.joints, on.instance);
  const pool = standing(t).filter((id) => ownerOf(own.joints, id) === was);
  const guess = guessMoves(layout, pool, on.instance, axis, own.joints.flatMap((j) => axisOf(t, j.on) ?? []));
  const hub = was?.on.instance;
  let { base, moves, lost } = guess;
  let only = false;
  if (guess.ring && !other && on.instance !== hub) {
    [base, moves, lost, only] = [guess.ring, [on.instance], [], true];
  } else if (!base || (hub && moves.includes(hub))) {
    if (on.instance === hub) {
      // 轴线另一边不止一摊（中间另穿一根销），分不清是哪边转，要人直接点
      const far = !base || other || guess.sides > 1 ? undefined : pivotsOf(t, [base]).find((p) => sameLine(axis, p.feature.axis));
      return far ? addJoint(t, own, layout, { instance: base!, feature: far.feature.id }, true) : null;
    }
    if (other || !guess.beside.length) return null;
    // 连成一圈的（四连杆），两边都连着它，分不开：只算点的这一个，页面要说
    base = hub && guess.beside.includes(hub) ? hub : guess.beside[0];
    [moves, lost, only] = [[on.instance], [], true];
  }
  // 后来才放上来的、连着别的关节带走的件：这里只看得见它挨着的一边，说不准
  const known = (id: string) => own.seen.includes(id) || own.told.includes(id) || id === on.instance;
  const late: string[] = [];
  for (let n = -1; n < late.length; n++) {
    const reach = layout.ties.flatMap(({ a, b }) => [[a, b], [b, a]]).filter(([id, to]) => pool.includes(id) && !known(id) && !late.includes(id) && (n < 0 ? !pool.includes(to) : to === late[n]));
    late.push(...new Set(reach.map(([id]) => id)));
  }
  moves = moves.filter((id) => !late.includes(id));
  if (base && late.includes(base)) base = guess.beside.find((id) => !late.includes(id) && !moves.includes(id)) ?? base;
  // 人说过不动的，猜的不能盖过去
  moves = moves.filter((id) => id === on.instance || !own.fixed.includes(id));
  // 说过的不再问；又挨着新转的这一摊的，还是要问。转轴件本来就跟着它的关节，不用问
  const asks = lost.filter((id) => id !== was?.on.instance && !own.fixed.includes(id) && (!own.told.includes(id) || layout.ties.some((x) => (x.a === id && moves.includes(x.b)) || (x.b === id && moves.includes(x.a)))));
  let n = 1;
  while (own.joints.some((j) => j.id === `j${n}`)) n++;
  const joint: OwnJoint = { id: `j${n}`, label: `关节 ${n}`, on, base, moves, limits: [null, null], from: { axis: 'person', moves: 'guess' }, ...(only && { only }) };
  const joints = [...own.joints.map((j) => (j === was ? { ...j, moves: j.moves.filter((id) => !moves.includes(id)) } : j)), joint];
  return {
    id: joint.id,
    own: {
      ...own, joints, seen: [...new Set([...own.seen, ...pool])], fixed: own.fixed.filter((id) => id !== on.instance),
      // 别的关节那里说不准的，这里猜到了也还是说不准
      lost: [...new Set([...own.lost.filter((id) => id !== on.instance), ...asks, ...late])],
    },
  };
}

const setJoint = (own: Own, id: string, by: Partial<OwnJoint>): Own => ({ ...own, joints: own.joints.map((j) => (j.id === id ? { ...j, ...by } : j)) });
/** 改名字、限位、舵机 */
export const editJoint = (own: Own, id: string, by: Partial<Pick<OwnJoint, 'label' | 'limits' | 'servo' | 'from'>>) => setJoint(own, id, by);

/** 人说这个件跟不跟着 id 转。改不成的（是哪个关节的转轴件、它装在上面的那个件）原样回来 */
export function follow(own: Own, id: string, part: string, on: boolean): Own {
  const j = own.joints.find((x) => x.id === id)!;
  if (part === j.base) return own;
  const home = ownerOf(own.joints, j.base);
  const to = on ? j : home;
  const joints = own.joints.map((x) => {
    const moves = x.moves.filter((p) => p !== part);
    const now = x === to ? [...moves, part] : moves;
    return { ...x, moves: now };
  });
  if (!sound(joints)) return own;
  return { ...own, joints, lost: own.lost.filter((p) => p !== part), told: [...new Set([...own.told, part])], fixed: to ? own.fixed.filter((p) => p !== part) : [...new Set([...own.fixed, part])] };
}
/** 猜的跟着转的件，人看过说对。只改了一两个的不算，别的还没人看过 */
export const agree = (own: Own, id: string): Own => ({ ...own, joints: own.joints.map((j) => (j.id === id ? { ...j, from: { ...j.from, moves: 'person' as const } } : j)) });
/** 说不准的那个件，人说了跟谁走。null：哪个关节都不带它，不动。它是哪个关节的转轴件，就只能跟着那个关节 */
export function assign(own: Own, part: string, to: string | null): Own {
  const joints = own.joints.map((x) => ({ ...x, moves: x.id === to ? [...x.moves.filter((p) => p !== part), part] : x.moves.filter((p) => p !== part) }));
  if (!sound(joints)) return own;
  return { ...own, joints, lost: own.lost.filter((p) => p !== part), told: [...new Set([...own.told, part])], fixed: to ? own.fixed.filter((p) => p !== part) : [...new Set([...own.fixed, part])] };
}
/** 只有点的那个件转，别的都回原来那一节：连成一圈的猜多了，从头点比一个个去掉快。别的件人没说过不动，不替人说 */
export function alone(own: Own, id: string): Own {
  const j = own.joints.find((x) => x.id === id)!;
  const home = ownerOf(own.joints, j.base);
  const back = j.moves.filter((p) => p !== j.on.instance);
  return { ...own, joints: own.joints.map((x) => (x.id === id ? { ...x, moves: [j.on.instance], only: true, from: { ...x.from, moves: 'person' as const } } : x === home ? { ...x, moves: [...x.moves, ...back] } : x)) };
}

const without = (a: Angles, id: string): Angles => Object.fromEntries(Object.entries(a).filter(([k]) => k !== id));
/** 不要这个关节：跟着它的回到原来那一节，姿势和动作里也没有它了 */
export function dropJoint(own: Own, id: string): Own {
  const j = own.joints.find((x) => x.id === id)!;
  const home = ownerOf(own.joints, j.base);
  const trim = (to: Row['to']) => (typeof to === 'string' ? to : without(to, id));
  const { start } = own.motion;
  const rows = own.motion.rows.map((r) => ({ ...r, to: trim(r.to) })).filter((r) => typeof r.to === 'string' || Object.keys(r.to).length);
  const joints = own.joints.flatMap((x) => {
    if (x.id === id) return [];
    // 跟着它转的，没有领头的了，自己能转
    const { follows, ...rest } = x;
    const y: OwnJoint = follows?.joint === id ? rest : x;
    return [y.id === home?.id ? { ...y, moves: [...y.moves, ...j.moves] } : y];
  });
  // 原来那一节里再没有别的关节了，在这一节里说不准的就有着落了；一个关节都没有，也没什么可问的
  const now = joints.find((x) => x.id === home?.id)?.moves ?? [];
  const settled = joints.some((x) => now.includes(x.base)) ? [] : now;
  return {
    ...own, joints,
    lost: joints.length ? own.lost.filter((p) => !settled.includes(p)) : [],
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
  return setJoint(own, id, { servo, limits: half ? [(j.drawn ?? 0) - half, (j.drawn ?? 0) + half] : [null, null], from: half ? { ...from, limits: 'guess' } : from });
}

export interface AskedMove { table: { schema: 'pac.table/1'; name: string; [k: string]: unknown }; motion: Motion }
/** 交给引擎的：台上的件现在都在哪、哪里会转、这一段动作。怎么装上去的它不看，所以只写「都装好了」 */
export function askMove(t: Table, own: Own, parts: Known[], servos: Record<string, Servo>): AskedMove | null {
  const joints = jointsOf(t, own);
  const ids = standing(t);
  if (!joints.length || !own.motion.rows.length || unsure(t, own).length) return null;
  const mine = new Set(joints.map((j) => j.id));
  const clean = (a: Angles) => Object.fromEntries(Object.entries(a).filter(([k]) => mine.has(k)));
  // 库里的件自己带着数，不用再写
  const here = parts.filter((p) => p.library && ids.includes(p.id)).map((p) => p.library);
  const { standard_parts: said, ...rest } = bookFor(t, ids, here as string[], true);
  const used = [...new Set(joints.flatMap((j) => (j.servo && servos[j.servo] && !here.includes(j.servo) && !said?.[j.servo] ? [j.servo] : [])))];
  const to = (r: Row['to']) => (typeof r === 'string' ? r : clean(r));
  // 拿在哪按画的样子写：那个件拿走了、挪开了就不算数，引擎会说没写拿多重
  const { load, ...motion } = own.motion;
  const held = load && (!load.on || (ids.includes(load.on) && t.pieces.find((p) => p.id === load.on)!.pose.every((v, i) => v === HERE[i])));
  // 线绕着一根转轴走：轴还是那根，两头还一头跟着转、一头不跟
  const link = (part: string) => ownerOf(joints, part)?.id;
  const around = (id: string, a: string, b: string, axis?: Axis) => {
    const j = joints.find((x) => x.id === id);
    if (!j || !axis || Math.hypot(...sub(j.axis.point, axis.point), ...sub(unit(j.axis.dir), unit(axis.dir))) > 1e-6) return false;
    const [mine, home] = [j.id, link(j.base)];
    return (link(a) === mine && link(b) === home) || (link(b) === mine && link(a) === home);
  };
  return {
    table: {
      schema: 'pac.table/1', name: '动起来',
      instances: ids.map((id) => {
        const p = t.pieces.find((x) => x.id === id)!;
        const { name, kind, library, extra } = parts.find((x) => x.id === id)!;
        return { id, file: p.features.sha256, pose: p.pose, label: name, ...(library ? { library } : { kind, ...extra }) };
      }),
      steps: [{ id: '1', action: 'state', installed: ids }],
      joints, poses: Object.fromEntries(Object.entries(own.poses).map(([k, a]) => [k, clean(a)])),
      fixed: own.fixed.filter((id) => ids.includes(id) && !joints.some((j) => j.moves.includes(id))),
      ...rest, ...strainFor(t, ids, around), ...((used.length || said) && { standard_parts: { ...said, ...Object.fromEntries(used.map((s) => [s, servos[s]])) } }),
    },
    motion: { ...motion, ...(held && { load }), rows: own.motion.rows.map((r) => ({ ...r, to: to(r.to) })), ...(own.motion.start !== undefined && { start: to(own.motion.start) }) },
  };
}

/** 一步都没拼、又不在文件里画的位置：照文件摆回去，多半就是拼好的样子 */
export const scattered = (t: Table) => !t.steps.length && !t.held && t.pieces.some((p) => p.pose.some((v, i) => v !== HERE[i]));
