// 台上的样子 → 交给引擎查的台面（pac.table/1，docs/serve-check.md）。引擎还要、台上又没有的，能推的先填好，写明是猜的；推不出的不填。
import { bookFor, notAsked } from './package';
import type { Secured } from '../model/secured';
import type { Vec3 } from '../model/types';
import { type Round, isRound } from './features';
import { find, onTable } from './mate';
import { depthNow } from './near';
import { type Pose, cross, dot, flat, home, len, scale, sub, turned, unit } from './pose';
import type { Missing } from './service';
import { type Step, type Table, groupOf, pieceOf } from './table';

/** 引擎认的几种松紧 */
export type Fit = 'tight' | 'slip' | 'loose' | 'self_tap' | 'heat_set';
/** 人说过的。没说过的不在里面 */
export interface Said {
  action?: 'place' | 'insert';
  /** 往哪边走，底座的坐标：整摊挪了也不变 */
  dir?: Vec3;
  hold?: string[];
  /** 靠哪几个件定位、有意贴着的：和它们之间的空不判 */
  snug?: string[];
  /** 「件/哪个孔」→ 松紧。unknown：问过，人不知道 */
  fits?: Record<string, Fit | 'unknown'>;
  /** 放上去的件靠什么固定。null：说过又收回了 */
  secured?: Secured | null;
  /** 认不准的孔是不是给它穿的。说了是，再答松紧才算点了名 */
  holes?: Record<string, 'yes' | 'no' | 'unknown'>;
}
/** 引擎看过台面以后猜得出的：按间隙猜松紧，没固定住的要扶着 */
export interface Guessed {
  fits: Record<string, Fit>;
  hold: string[];
}

/** 底座那一步的号，页面上不出现 */
export const BASE = '0';

type From = 'person' | 'guess';
export interface OutStep {
  id: string;
  action: 'state' | 'place' | 'insert';
  installed?: string[];
  part?: string;
  shaft?: string;
  way?: { dir: Vec3 };
  hold?: string[];
  located_by?: string[];
  secured_by?: Secured;
  fits?: Record<string, Fit>;
  from: Record<string, From>;
}
export interface Asked {
  table: { schema: 'pac.table/1'; name: string; instances: { id: string; file: string; pose: Pose; label: string; kind?: string; library?: string; model?: string; spec?: string; soft?: boolean; from?: Record<string, From> }[]; steps: OutStep[]; [k: string]: unknown };
  step: string;
  /** 不用问引擎就知道还缺的，这一步和它以前的。不交出去 */
  lacks?: Missing[];
  /** 装配包里写了、这一步交不出去的，各说一句。不交出去 */
  skipped?: string[];
}
export interface Known {
  id: string;
  name: string;
  kind: string;
  library?: string;
  extra?: Extra;
  /** 软的、会弯的。人在页面上点的；没说过是空的 */
  soft?: boolean;
}
/** 装配包里写的：画得准不准、什么规格。照抄着交；重量只有查动作时引擎才看 */
export interface Extra { model?: string; spec?: string; mass_g?: unknown; density_gcm3?: unknown; /** 从装配包来的都有这一项：在包里改，页面上不能点 */ soft?: boolean }
/** 不是库里的件，这几样照抄着交。软不软：包里写了是软的照交；人在页面上点的，标明是人说的 */
export function carry({ kind, extra, soft }: Pick<Known, 'kind' | 'extra' | 'soft'>) {
  const { soft: packed, ...rest } = extra ?? {};
  return { kind, ...rest, ...(packed ? { soft: true } : packed === undefined && soft !== undefined ? { soft, from: { soft: 'person' as const } } : {}) };
}

/** 正在对、还没记的那个件当成下一步 */
export const withHeld = (t: Table): Step[] => (t.held ? [...t.steps, { ...t.held, n: t.steps.length + 1 }] : t.steps);

/** 这一步和它以前的，只算连在一起的那一摊；bases：自己没有步骤、别的件往它上面装的 */
export function lotOf(t: Table, n: number): { bases: string[]; steps: Step[] } {
  const steps = withHeld(t).filter((s) => s.n <= n);
  const ids = groupOf({ ...t, steps }, steps.at(-1)!.id);
  const own = steps.filter((s) => ids.includes(s.id));
  return { bases: ids.filter((id) => !own.some((s) => s.id === id)).sort(), steps: own };
}

/** 孔的半径比轴最粗的地方（算上头）还大出这么多，就不是插在里面（引擎的 WIDER） */
export const WIDER = 0.5;
/** 轴对孔的那一处。先贴的面、再对的孔也算；没有就是第一处 */
function mineOf(t: Table, s: Step) {
  const own = (id: string) => pieceOf(t, s.id).features.features.find((f) => f.id === id)!;
  const bore = s.mates.find((m) => m.kind === 'coaxial' && own(m.mine).kind !== find(t.pieces, m.to)!.kind);
  return own((bore ?? s.mates[0]).mine);
}
/** 轴对孔才说得上是压进去，别的都是放上去 */
export const canInsert = (t: Table, s: Step) => mineOf(t, s).kind === 'shaft';
/** 套在大很多的孔里的不算压：舵机轴从大圆孔里露出来，是放上去。引擎也不把那样的孔算在内 */
const roomy = (t: Table, s: Step) => {
  const mine = mineOf(t, s);
  const holes = s.mates.filter((m) => m.mine === mine.id).flatMap((m) => find(t.pieces, m.to) ?? []);
  if (!isRound(mine) || !holes.length || !holes.every((h) => isRound(h) && h.drawn_diameter / 2 - widest(t, s, mine) > WIDER)) return false;
  // 从大孔里穿过去、又进了底下的小孔，还是压进去
  const under = passing(t, s, [], s.said?.dir ? turned(baseOf(t, s), s.said.dir) : guessWay(t, s));
  // 认不准的也算：猜成放上去，就没人问它了
  return !under.through.length && !under.vague.length;
};
/** 这根轴线上最粗的地方，半径：螺丝算上头 */
const widest = (t: Table, s: Step, mine: Round) => Math.max(...pieceOf(t, s.id).features.features.flatMap((f) => (isRound(f) && f.kind === 'shaft' && f.line === mine.line ? [f.drawn_diameter] : []))) / 2;
export const actionOf = (t: Table, s: Step) => s.said?.action ?? (canInsert(t, s) && !roomy(t, s) ? 'insert' : 'place');

/** 底座的坐标 ↔ 台上的方向 */
const baseOf = (t: Table, s: Step) => pieceOf(t, lotOf(t, s.n).bases[0]).pose;
const inBase = (base: Pose, v: Vec3) => home([...base.slice(0, 3), 0, ...base.slice(4, 7), 0, ...base.slice(8, 11), 0] as unknown as Pose, v);

/** 人说过的方向，台上的。放上去时能斜着来，改成压进去就只能顺着轴：不顺着的不算 */
function saidWay(t: Table, s: Step): Vec3 | null {
  if (!s.said?.dir) return null;
  const said = turned(baseOf(t, s), s.said.dir);
  const mine = mineOf(t, s);
  return actionOf(t, s) === 'place' || !isRound(mine) || len(cross(unit(said), unit(onTable(pieceOf(t, s.id).pose, mine).axis.dir))) < TILT ? said : null;
}
/** 件往哪边走（台上的方向）：人说过的，不然顺着孔往里，或者迎着面 */
export function wayOf(t: Table, s: Step): Vec3 {
  return saidWay(t, s) ?? guessWay(t, s);
}
function guessWay(t: Table, s: Step): Vec3 {
  const deep = depthNow({ ...t, held: { ...s, before: pieceOf(t, s.id).pose } });
  const other = find(t.pieces, s.mates[0].to)!;
  return deep ? scale(deep.inward, deep.sense) : isRound(other) ? unit(other.axis.dir) : scale(unit(other.normal), -1);
}
/** 和现在反着走 */
export const backward = (t: Table, s: Step): Vec3 => inBase(baseOf(t, s), scale(wayOf(t, s), -1));

/** 和引擎用一样的数（src/pac/table.py 的 _through）：它不认的孔，这里算进去了，整张台面它都不收 */
const ENGAGED = 0.1;
const ASIDE = 1.5;
const TILT = 1e-3;
interface At {
  instance: string;
  feature: string;
}
const refOf = (h: At) => `${h.instance}/${h.feature}`;
/** 人答过松紧的孔。答了，认不准的、大很多的引擎也算 */
const named = (s: Step) => Object.entries(s.said?.fits ?? {}).flatMap(([k, v]) => (v === 'unknown' ? [] : [k]));

/** 顺着走的方向，这一步的轴走到底时进过哪些孔，先进的在前。said：这几个孔当成答过松紧 */
export const throughOf = (t: Table, s: Step, said = named(s), way = wayOf(t, s)): At[] => passing(t, s, said, way).through;
/** vague：也穿过，可是认不准、人又没点名的 */
function passing(t: Table, s: Step, said: string[], way: Vec3): { through: At[]; vague: At[] } {
  const mine = mineOf(t, s);
  if (!isRound(mine) || mine.kind !== 'shaft') return { through: [], vague: [] };
  const me = pieceOf(t, s.id);
  const shaft = onTable(me.pose, mine);
  const line = unit(shaft.axis.dir);
  const d = scale(line, dot(line, way) < 0 ? -1 : 1);
  const reach = (to: 'at' | 'mouth') => Math.max(...me.features.features.flatMap((f) => (isRound(f) && f.kind === 'shaft' && f.line === mine.line ? onTable(me.pose, f).ends.map((e) => dot(e[to], d)) : [])));
  // 只有尖头伸进去的不算；人点了名的算
  const [tip, point] = [reach('at'), reach('mouth')];
  const wide = widest(t, s, mine);
  const { bases, steps } = lotOf(t, s.n);
  const all = [...bases, ...steps.filter((q) => q.n < s.n).map((q) => q.id)].flatMap((id) => pieceOf(t, id).features.features.flatMap((raw) => {
      if (raw.kind !== 'hole') return [];
      const h = onTable(pieceOf(t, id).pose, raw);
      const from = h.ends.map((e) => e.at).sort((x, y) => dot(x, d) - dot(y, d))[0];
      const at = { instance: id, feature: h.id };
      const known = said.includes(refOf(at));
      const off = len(flat(sub(from, shaft.ends[0].at), d));
      if (len(cross(unit(h.axis.dir), d)) > TILT || off > ASIDE || dot(from, d) > (known ? point : tip) - ENGAGED) return [];
      if (!known && h.drawn_diameter / 2 - wide > WIDER) return [];
      return [{ ...at, known, sure: known || h.certain, wide: h.drawn_diameter, start: dot(from, d) }];
    }));
  const through = all.filter((h) => h.sure)
    .sort((x, y) => Math.round((x.start - y.start) * 1e4) || Number(y.known) - Number(x.known) || x.wide - y.wide)
    // 从同一处开始的几个孔，销在最前面那个里，别的是套在外面的
    .filter((h, i, all) => !i || h.start > all[i - 1].start + 1e-4)
    .map(({ instance, feature }) => ({ instance, feature }));
  return { through, vague: all.filter((h) => !h.sure).map(({ instance, feature }) => ({ instance, feature })) };
}

/** 人对上的孔引擎却不算数：认不准的、大很多的要人答了松紧才算；还没插进去的，说了也没用 */
export function lacksOf(t: Table, s: Step): Missing[] {
  if (actionOf(t, s) !== 'insert') return [];
  const mine = mineOf(t, s).id;
  const holes = s.mates.filter((m) => m.mine === mine && find(t.pieces, m.to)?.kind === 'hole').map((m) => m.to);
  const passed = (more: string[] = []) => throughOf(t, s, [...named(s), ...more]).map(refOf);
  const through = passed();
  const step = String(s.n);
  const out = holes.filter((h) => !through.includes(refOf(h)) && passed([refOf(h)]).includes(refOf(h))).map((h) => ({ step, need: 'fit', instance: h.instance, feature: h.feature, text: '没说这个孔要多紧' }));
  // 只穿过认不准的：交上去，引擎会说要问哪个
  return out.length || through.length || passing(t, s, named(s), wayOf(t, s)).vague.length ? out : [{ step, need: 'depth', text: '还没插进孔里，往里推一点再查' }];
}

/** 压的时候要扶着谁：前面放上去、还没有销穿过的 */
export function holdOf(t: Table, s: Step, guessed?: Guessed): string[] {
  const can = holdable(t, s);
  if (s.said?.hold) return s.said.hold.filter((id) => can.includes(id));
  if (guessed) return guessed.hold.filter((id) => can.includes(id));
  const pinned = new Set(lotOf(t, s.n).steps.filter((q) => q.n < s.n && actionOf(t, q) === 'insert').flatMap((q) => throughOf(t, q).map((h) => h.instance)));
  return can.filter((id) => !pinned.has(id));
}
/** 能扶的：前面放上去的、这根轴也穿过的那些 */
export function holdable(t: Table, s: Step): string[] {
  const through = throughOf(t, s).map((h) => h.instance);
  return lotOf(t, s.n).steps.filter((q) => q.n < s.n && actionOf(t, q) === 'place' && through.includes(q.id)).map((q) => q.id);
}

/**
 * 坐标都相对底座：整摊一起挪不算改。挪完再减回来，末位会差一点点，引擎就当成换了位置，所以和交过的差不到 1e-9 的照上次的交。
 */
export class Sent {
  #seen = new Map<string, (readonly number[])[]>();
  same<T extends readonly number[]>(what: string, now: T): T {
    const all = this.#seen.get(what) ?? [];
    const old = all.find((o) => o.every((x, i) => Math.abs(x - now[i]) < 1e-9));
    if (old) return old as unknown as T;
    this.#seen.set(what, [...all, now]);
    return now;
  }
}

export function askFor(t: Table, n: number, parts: Known[], sent: Sent, guessed: Record<string, Guessed> = {}): Asked {
  const { bases, steps } = lotOf(t, n);
  const base = pieceOf(t, bases[0]).pose;
  const back = (v: Vec3) => inBase(base, v);
  const poseOf = (id: string): Pose => {
    const p = pieceOf(t, id).pose;
    const [x, y, z] = ([[1, 0, 0], [0, 1, 0], [0, 0, 1]] as Vec3[]).map((e) => back(turned(p, e)));
    const o = home(base, [p[3], p[7], p[11]]);
    return sent.same(`${bases[0]}|${id}`, [x[0], y[0], z[0], o[0], x[1], y[1], z[1], o[1], x[2], y[2], z[2], o[2]] as Pose);
  };
  const lacks = steps.flatMap((s) => lacksOf(t, s));
  const skipped = notAsked(t, [...bases, ...steps.map((s) => s.id)], (id) => parts.find((p) => p.id === id)!.name, (all) => {
    if (all.every((id) => bases.includes(id))) return { here: false, ever: false };
    const met = steps.find((s) => all.every((id) => bases.includes(id) || steps.some((x) => x.n <= s.n && x.id === id)))!;
    const lot = lotOf(t, met.n);
    return { here: met.n === n, ever: all.every((id) => lot.bases.includes(id) || lot.steps.some((s) => s.id === id)) };
  });
  return {
    step: String(n),
    ...(lacks.length && { lacks }), ...(skipped.length && { skipped }),
    table: {
      schema: 'pac.table/1',
      name: '拼装',
      instances: [...bases, ...steps.map((s) => s.id)].map((id) => {
        const part = parts.find((p) => p.id === id)!;
        const { name, library } = part;
        return { id, file: pieceOf(t, id).features.sha256, pose: poseOf(id), label: name, ...(library ? { library } : carry(part)) };
      }),
      ...bookFor(t, [...bases, ...steps.map((s) => s.id)], parts.flatMap((p) => p.library ?? [])),
      steps: [{ id: BASE, action: 'state', installed: bases, from: { installed: 'guess' } }, ...steps.map((s): OutStep => {
        // 还缺一样、引擎认不出这一步的，先当成放在那里：它自己是未查，后面的步照样能查
        const action = lacksOf(t, s).length ? 'place' : actionOf(t, s);
        // 标的是实际交出去的那个值是谁定的
        const from: Record<string, From> = { action: s.said?.action === action ? 'person' : 'guess', way: saidWay(t, s) ? 'person' : 'guess' };
        const out: OutStep = { id: String(s.n), action, part: s.id, way: { dir: sent.same(`${bases[0]}|dir`, back(wayOf(t, s))) }, from };
        if (action === 'place') {
          const { snug } = s.said ?? {};
          const secured = actionOf(t, s) === 'place' && s.said?.secured;
          return {
            ...out, ...(snug?.length && { located_by: snug }), ...(secured && { secured_by: secured }),
            from: { ...from, ...(snug?.length && { located_by: 'person' }), ...(secured && { secured_by: 'person' }) },
          };
        }
        const guess = guessed[fitsKey(t, s)];
        // 换了方向，不再穿过的孔就不交
        const through = throughOf(t, s).map(refOf);
        const fits: Record<string, Fit> = Object.fromEntries(Object.entries(guess?.fits ?? {}).filter(([k]) => through.includes(k)));
        for (const k of Object.keys(fits)) from[`fits.${k}`] = 'guess';
        for (const [k, v] of Object.entries(s.said?.fits ?? {})) {
          delete fits[k];
          delete from[`fits.${k}`];
          if (v === 'unknown' || !through.includes(k)) continue;
          fits[k] = v;
          from[`fits.${k}`] = 'person';
        }
        // 前面没有放上去的件，就没有谁可扶
        const hold: Pick<OutStep, 'hold' | 'from'> = holdable(t, s).length ? { hold: holdOf(t, s, guess), from: { ...from, hold: s.said?.hold ? 'person' : 'guess' } } : { from };
        return { ...out, shaft: mineOf(t, s).id, fits, ...hold };
      })],
    },
  };
}
/** 猜的松紧跟着「哪根轴在哪些孔里」走，换了位置就不算了 */
export const fitsKey = (t: Table, s: Step) => `${s.id}/${mineOf(t, s).id}>${throughOf(t, s).map(refOf).join()}`;
