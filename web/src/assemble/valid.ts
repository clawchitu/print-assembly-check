// 存下来的台面收不收。文件可能是别人改过的、旧版的、写了一半的：摆不出来的不收，免得打开就坏、刷新还坏，还盖掉原来的。
import { HELD, NOTE_MOST, type Secured } from '../model/secured';
import { STUFF } from '../move/load';
import type { Own } from '../move/own';
import type { Book } from './package';
import type { Saved } from './saved';
import type { Step } from './table';

type Test = (x: unknown) => boolean;
const isObject = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x);
const text: Test = (x) => typeof x === 'string';
const num: Test = (x) => typeof x === 'number' && Number.isFinite(x);
const flag: Test = (x) => typeof x === 'boolean';
const one = (...all: unknown[]): Test => (x) => all.includes(x);
const maybe = (t: Test): Test => (x) => x === undefined || t(x);
const list = (t: Test, least = 0, most = Infinity): Test => (x) => Array.isArray(x) && x.length >= least && x.length <= most && x.every(t);
const map = (t: Test): Test => (x) => isObject(x) && Object.values(x).every(t);
/** 这几样都对。没提到的字段不管 */
const has = (tests: Record<string, Test>): Test => (x) => isObject(x) && Object.entries(tests).every(([k, t]) => t(x[k]));
const vec = list(num, 3, 3);
const axis = has({ point: vec, dir: vec });
const place = has({ instance: text, feature: text });
const who = one('person', 'guess');

/** 引擎不认的种类、没写明的「别的」，交上去整张台面都不收 */
const held: Test = (x) => x === null || (has({ kind: (k) => typeof k === 'string' && Object.hasOwn(HELD, k), note: maybe((n) => typeof n === 'string' && n.length <= NOTE_MOST) })(x) && Object.keys(x as object).every((k) => k === 'kind' || k === 'note') && ((x as Secured).kind !== 'other' || !!(x as Secured).note?.trim()));

const step = (known: Test) => has({
  id: known, n: num, far: flag, picked: flag, off: num,
  mates: list(has({ kind: one('coaxial', 'flush'), mine: text, to: (x) => place(x) && known((x as { instance: string }).instance), flip: flag }), 1),
  open: list(has({ kind: one('slide', 'turn', 'flip', 'slide_on'), settled_by: one(null, 'mate', 'person', 'same_shape') })),
  said: maybe(has({ action: maybe(text), dir: maybe(vec), hold: maybe(list(text)), snug: maybe(list(text)), fits: maybe(map(text)), holes: maybe(map(text)), secured: maybe(held) })),
  air: maybe(has({ mm: num, by: who, at: place, for: maybe(num) })),
});
/** 哪面朝下、几伏、件多重，人在页面上说过的 */
const above = (x: unknown) => num(x) && (x as number) > 0;
const burden = has({
  up: maybe(has({ dir: (x) => vec(x) && (x as number[]).some(Boolean), stood: map(list(num, 12, 12)) })), volts: maybe((x) => num(x) && (x as number) >= 1 && (x as number) < 100),
  made: maybe(map(has({ said: (x) => (isObject(x) && 'of' in x ? Object.hasOwn(STUFF, String(x.of)) : has({ grams: above })(x)), who: map(text) }))),
});
const names = maybe(map(isObject));
const wheel = has({ part: text, axis: maybe(axis), axis_hole: maybe(text) });
const book = has({
  name: text, standard_parts: names, up: maybe(vec), volts: maybe(num), axes: maybe(map(axis)),
  gears: maybe(list(has({ a: wheel, b: wheel }))),
  stackups: maybe(list(has({ id: text, relative_to: text, moves: (x) => text(x) || list(text)(x) }))),
  wires: maybe(list(has({ id: text, points: maybe(list(has({ on: text, at: vec, round: maybe(has({ joint: text, wrap: num })) }))) }))),
});
const angles = map(num);
/** 谁定的一定要写：没写的不能当成人看过 */
const joint = has({
  id: text, label: text, base: text, moves: list(text, 1), limits: list((x) => x === null || num(x), 2, 2), drawn: maybe(num), servo: maybe(text), only: maybe(flag),
  on: (x) => has({ instance: text, feature: maybe(text), axis: maybe(axis) })(x) && ((x as { feature?: unknown }).feature !== undefined || (x as { axis?: unknown }).axis !== undefined),
  follows: maybe(has({ joint: text, ratio: (x) => x === null || num(x), ways: maybe(list(vec, 2, 2)) })),
  from: (x) => has({ axis: who, moves: who })(x) && map(who)(x),
});
const own: Test = (x) => {
  if (!has({ joints: list(joint), fixed: list(text), lost: list(text), told: list(text), seen: list(text), poses: map(angles), burden: maybe(burden), wires: maybe(list(has({ id: text, points: list(has({ on: text, at: vec })), length: (v) => v === null || above(v), grams: (v) => v === null || above(v) }))) })(x)) return false;
  const { poses, joints, motion } = x as Own;
  const to: Test = (p) => (typeof p === 'string' ? Object.hasOwn(poses, p) : angles(p));
  const time = (least: number): Test => maybe((v) => num(v) && (v as number) >= least);
  const row: Test = (r) => has({ to, seconds: time(0.001), speed: time(1e-9), hold: time(0) })(r) && ((r as { seconds?: unknown }).seconds === undefined) !== ((r as { speed?: unknown }).speed === undefined);
  return new Set(joints.map((j) => j.id)).size === joints.length
    && has({ schema: one('pac.motion/1'), name: text, start: maybe(to), rows: list(row), load: maybe(has({ on: maybe(text), at: maybe(vec) })) })(motion);
};

export function usable(x: unknown): x is Saved {
  if (!has({ schema: one('pac.bench/1'), count: (n) => Number.isSafeInteger(n), parts: list(has({ id: text, name: text, kind: text, sha256: text, library: maybe(text), extra: maybe(has({ soft: maybe(flag) })), soft: maybe(flag) }), 1), pieces: list(isObject), steps: list(isObject) })(x)) return false;
  const s = x as unknown as Saved;
  const [ids, on] = [new Set(s.parts.map((p) => p.id)), new Set(s.pieces.map((p) => p.id))];
  // 软不软只能有一处说（库里的由库说）：两处都写，不知道听谁的，听错了会误报「掉不出来」
  if (s.parts.some((p) => [p.library, p.extra?.soft, p.soft].filter((x) => x !== undefined).length > 1)) return false;
  return ids.size === s.parts.length && on.size === s.pieces.length
    && list(has({ id: (id) => ids.has(id as string), pose: list(num, 12, 12) }))(s.pieces)
    && list(step((id) => on.has(id as string)))(s.steps)
    && maybe(book)(s.book as Book | undefined) && (s.own === null || own(s.own)) && maybe(has({ key: text, name: text, why: maybe(text) }))(s.whole);
}
/** 零件读好以后再看一眼：每一步对着的那两处，件上真的有 */
export const matesThere = (steps: Step[], features: (id: string) => { features: { id: string }[] }): boolean => {
  const there = (id: string, feature: string) => features(id).features.some((f) => f.id === feature);
  return steps.every((s) => s.mates.every((m) => there(s.id, m.mine) && there(m.to.instance, m.to.feature)) && (!s.air || there(s.air.at.instance, s.air.at.feature)));
};
