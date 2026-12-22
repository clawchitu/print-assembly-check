// 重量和电压：人说过的才交，说过以后变了的不算；哪些件要问。
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import type { Known } from '../src/assemble/ask';
import type { Item } from '../src/assemble/library';
import { HERE, moved } from '../src/assemble/pose';
import { type Table, start } from '../src/assemble/table';
import { usable } from '../src/assemble/valid';
import type { Pose } from '../src/model/types';
import { SIDES, STUFF, carried, rowsOf, standOn, upNow, voltsOf } from '../src/move/load';
import { EMPTY, type Own, askMove, handTo, jointsOf, madeOf, standing, upOf } from '../src/move/own';
import { fromFile } from '../src/move/script';
import { arm } from './arm-parts';

const table = (): Table => start({ pieces: arm(), held: null, steps: [] }).now;
const all = arm().map((p) => p.id);
const parts: Known[] = all.map((id) => ({ id, name: id, kind: id === 'screw' ? 'standard' : 'printed' }));
const joint = (id: string, at: string, feature: string, base: string, moves: string[], servo?: string) => ({ id, label: id, on: { instance: at, feature }, base, moves, limits: [null, null] as [null, null], ...(servo && { servo }), from: { axis: 'person' as const, moves: 'person' as const } });
const own: Own = { ...EMPTY, seen: all, fixed: ['bead'], joints: [joint('j1', 'arm', 'h1', 'foot', ['arm', 'cover', 'screw', 'pad'], 'sc09'), joint('j2', 'fore', 's1', 'arm', ['fore'])], motion: { ...EMPTY.motion, rows: [{ to: { j1: 20 }, seconds: 2 }] } };
const servos = { sc09: { stall_kgcm: { '4.8': { value: 1.9, source: 'estimated' }, '6': { value: 2.3, source: 'estimated' } } }, sts: { stall_kgcm: { '6': { value: 16, source: 'drawing' }, '7.4': { value: 19.5, source: 'estimated' } } } };
const ask = (o: Own, t = table()) => askMove(t, o, parts, servos)!;
/** 躺倒 */
const LAID: Pose = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0];
const turn = (t: Table, id: string, pose: Pose) => ({ ...t, pieces: t.pieces.map((p) => (p.id === id ? { ...p, pose } : p)) });

describe('哪面朝下', () => {
  const up = standOn(table(), all, SIDES[2]);
  const said = { ...own, burden: { up } };
  it('没点过不交，点了交反方向', () => {
    expect(ask(own).table).not.toHaveProperty('up');
    expect(ask(said).table.up).toEqual([0, 1, 0]);
  });
  it('说过以后有一个件转了方向，就不算了；少了一个也不算；只是平着挪、新来一个的还算', () => {
    const t = table();
    for (const id of ['foot', 'fore', 'bead']) expect(upNow(turn(t, id, LAID), { up })).toBeNull();
    expect(ask(said, turn(t, 'bead', LAID)).table).not.toHaveProperty('up');
    expect(upNow(turn(t, 'foot', moved(HERE, [5, 0, 0])), { up })).toEqual([0, 1, 0]);
    for (let n = 1; n <= 8; n++) expect(upNow({ ...t, pieces: t.pieces.slice(n) }, { up })).toBeNull();
    expect(upNow({ ...t, pieces: [...t.pieces, { ...t.pieces[0], id: 'new', pose: LAID }] }, { up })).toEqual([0, 1, 0]);
    expect(upNow({ ...t, pieces: t.pieces.map((p) => ({ ...p, id: `${p.id}2` })) }, { up })).toBeNull();
  });
  it('装配包写了的先用包里的；人说过的盖过它，说过又不算了的不退回包里的', () => {
    const t: Table = { ...table(), book: { name: '包', up: [0, 0, 1], volts: 6 } };
    expect([upOf(t, own), ask(own, t).table.volts]).toEqual([[0, 0, 1], 6]);
    expect([upOf(t, said), ask({ ...said, burden: { up, volts: 7.4 } }, t).table.volts]).toEqual([[0, 1, 0], 7.4]);
    expect(upOf(turn(t, 'pad', LAID), said)).toBeNull();
    expect(ask(said, turn(t, 'pad', LAID)).table).not.toHaveProperty('up');
  });
});

describe('件多重', () => {
  const js = () => jointsOf(table(), own);
  const rows = (o: Own, ps = parts, items: Item[] = []) => rowsOf(table(), js(), standing(table()), ps, items, o.burden);
  it('只问有舵机的关节带着的，外面那节没有舵机也算；没有舵机的不问', () => {
    expect(carried(js(), all)).toEqual(['arm', 'cover', 'screw', 'pad', 'fore']);
    expect(carried(js().map(({ servo: _, ...j }) => j), all)).toEqual([]);
    // 跟着有舵机的转，也是那个舵机带着
    expect(carried([{ ...js()[0], moves: ['arm'] }, { ...js()[1], servo: undefined, base: 'foot', follows: { joint: 'j1', ratio: 1 } }], ['fore', 'foot'])).toEqual(['fore']);
  });
  it('没说的不交，不当成打印的；说了是什么料交密度和范围，称过的交克数', () => {
    const blank = ask(own).table.instances as any[];
    expect(blank.every((i) => !('mass_g' in i) && !('density_gcm3' in i))).toBe(true);
    expect(rows(own).map((r) => [r.name, r.said, r.standard])).toEqual([['arm', null, false], ['cover', null, false], ['pad', null, false], ['fore', null, false], ['screw', null, true]]);
    const o = madeOf(madeOf(own, table(), parts, ['sha-arm', 'sha-pad'], { of: 'pla' }), table(), parts, ['sha-pad'], { grams: 3.5 });
    const got = Object.fromEntries((ask(o).table.instances as any[]).map((i) => [i.id, i]));
    expect(got.arm.density_gcm3).toEqual(STUFF.pla.density);
    expect(got.pad).toMatchObject({ mass_g: { value: 3.5, source: 'measured' } });
    expect(got.pad.density_gcm3).toBeUndefined();
    expect(got.cover.mass_g ?? got.cover.density_gcm3).toBeUndefined();
    expect(rows(madeOf(o, table(), parts, ['sha-pad'], null))[2].said).toBeNull();
  });
  it('装配包写了的不问、不盖；库里有的不问；示意的不能按料算；库没取到先不问', () => {
    const item = (id: string, model: string, sizes: string[]) => ({ id, model, sizes: sizes.map((name) => ({ name })) }) as unknown as Item;
    const mixed = parts.map((p): Known => ({ ...p, ...({ arm: { extra: { mass_g: 9 } }, cover: { library: 'servo' }, screw: { library: 'pa2' }, pad: { library: 'gone' }, fore: { extra: { model: 'schematic' } } } as Record<string, Partial<Known>>)[p.id] }));
    expect(rows(own, mixed, [item('servo', 'schematic', ['重']), item('pa2', 'schematic', ['长'])]).map((r) => [r.name, r.plain])).toEqual([['fore', false], ['screw', false]]);
    const o = madeOf(own, table(), mixed, ['sha-arm'], { grams: 1 });
    expect((askMove(table(), o, mixed, servos)!.table.instances as any[]).find((i) => i.id === 'arm').mass_g).toBe(9);
  });
  it('螺丝只差尾巴上的编号、规格一样的并成一行，一起说；说得不一样的当没说', () => {
    const t = table();
    const named = parts.map((p): Known => ({ ...p, ...(({ cover: { name: '底板 M2×8 0', kind: 'standard', extra: { spec: 'm2' } }, screw: { name: '底板 M2×8 m1', kind: 'standard', extra: { spec: 'm2' } }, pad: { name: '底板 M2×8 2', kind: 'standard', extra: { spec: 'm2x10' } } } as Record<string, Partial<Known>>)[p.id]) }));
    const at = (o: Own) => rowsOf(t, js(), all, named, [], o.burden).filter((r) => r.standard).map((r) => [r.name, r.count, r.shas, r.said]);
    expect(at(own)).toEqual([['底板 M2×8', 2, ['sha-cover', 'sha-screw'], null], ['底板 M2×8 2', 1, ['sha-pad'], null]]);
    expect(at(madeOf(own, t, named, ['sha-cover', 'sha-screw'], { of: 'steel' }))[0][3]).toEqual({ of: 'steel' });
    expect(at(madeOf(own, t, named, ['sha-screw'], { of: 'steel' }))[0][3]).toBeNull();
    // 没写规格：尾巴上的数可能就是大小
    const bare = parts.map((p): Known => ({ ...p, ...(({ cover: { name: '螺丝 M3', kind: 'standard' }, screw: { name: '螺丝 M8', kind: 'standard' } } as Record<string, Partial<Known>>)[p.id]) }));
    expect(rowsOf(t, js(), all, bare, [], undefined).filter((r) => r.standard).map((r) => [r.name, r.count])).toEqual([['螺丝 M3', 1], ['螺丝 M8', 1]]);
  });
  it('说了 PLA 再改成买来的：那句不算了，也不交；同一个文件里有一个是买来的，这一行就只能称', () => {
    const o = madeOf(own, table(), parts, ['sha-arm', 'sha-cover'], { of: 'pla' });
    const bought = parts.map((p) => (p.id === 'arm' ? { ...p, kind: 'bought' } : p));
    const got = (ps: Known[], x = o) => Object.fromEntries((askMove(table(), x, ps, servos)!.table.instances as any[]).map((i) => [i.id, i]));
    expect(got(bought).arm).not.toHaveProperty('density_gcm3');
    expect(got(bought).cover.density_gcm3.value).toBe(1.24);
    expect(rows(o, bought).find((r) => r.name === 'arm')).toMatchObject({ said: null, plain: false });
    expect(got(bought, madeOf(o, table(), bought, ['sha-arm'], { grams: 55 })).arm.mass_g.value).toBe(55);
    const two = { ...table(), pieces: table().pieces.map((p) => (p.id === 'cover' ? { ...p, features: { ...p.features, sha256: 'sha-arm' } } : p)) };
    expect(rowsOf(two, js(), all, bought, [], o.burden)[0]).toMatchObject({ count: 2, plain: false, said: null });
  });
  it('说多重记着当时是哪几个件：拿走又放进来的、多了一个、有一个改了类别，都要重说，清单和交的一样；原样回来的还算', () => {
    const [pla, grams] = [{ of: 'pla' } as const, { grams: 3 }].map((m) => madeOf(own, table(), parts, ['sha-pad'], m));
    const bought = parts.map((p) => (p.id === 'pad' ? { ...p, kind: 'bought' } : p));
    const file = (t: Table, id: string) => ({ ...t, pieces: t.pieces.map((p) => (p.id === id ? { ...p, features: { ...p.features, sha256: 'sha-pad' } } : p)) });
    const seen = (t: Table, o: Own, ps: Known[], id: string) => {
      const i = (askMove(t, o, ps, servos)!.table.instances as any[]).find((x) => x.id === id);
      const list = rowsOf(t, jointsOf(t, o), all.concat('pad-2'), ps.filter((p) => t.pieces.some((x) => x.id === p.id)), [], o.burden).find((r) => r.shas.includes('sha-pad'))!;
      return ['mass_g' in i || 'density_gcm3' in i, !!list.said];
    };
    for (const o of [pla, grams]) {
      expect(seen(table(), o, parts, 'pad')).toEqual([true, true]);
      expect(seen(table(), o, bought, 'pad')).toEqual([false, false]);
      // 拿走，同一个文件再放进来：编号是新的
      const t = { ...table(), pieces: table().pieces.map((p) => (p.id === 'pad' ? { ...p, id: 'pad-2' } : p)) };
      const again = { ...o, told: ['pad-2'], joints: o.joints.map((j) => (j.id === 'j1' ? { ...j, moves: ['arm', 'cover', 'screw', 'pad-2'] } : j)) };
      expect(seen(t, again, parts.map((p) => (p.id === 'pad' ? { ...p, id: 'pad-2' } : p)), 'pad-2')).toEqual([false, false]);
      // 又来一个同样的
      expect(seen(file(table(), 'fore'), o, parts, 'fore')).toEqual([false, false]);
    }
    // 两个一样的，一个改成买来的：另一个也要重说
    const two = file(table(), 'fore');
    const both = madeOf(own, two, parts, ['sha-pad'], { of: 'pla' });
    expect(seen(two, both, parts, 'fore')).toEqual([true, true]);
    expect(seen(two, both, bought, 'fore')).toEqual([false, false]);
  });
  it('示意的写了密度也不算有重量，要问，填的克数照交；规格里写了重量的不问、不盖', () => {
    const t: Table = { ...table(), book: { name: '包', standard_parts: { x: { mass_g: 55 } } } };
    const ps = parts.map((p): Known => ({ ...p, ...(({ arm: { extra: { model: 'schematic', density_gcm3: 2 } }, cover: { extra: { spec: 'x' } } } as Record<string, Partial<Known>>)[p.id]) }));
    const names = rowsOf(t, js(), all, ps, [], undefined).map((r) => [r.name, r.plain]);
    expect(names).toContainEqual(['arm', false]);
    expect(names.map(([n]) => n)).not.toContain('cover');
    const got = askMove(t, madeOf(own, t, ps, ['sha-arm', 'sha-cover'], { grams: 30 }), ps, servos)!.table.instances as any[];
    expect(got.find((i) => i.id === 'arm').mass_g.value).toBe(30);
    expect(got.find((i) => i.id === 'cover')).not.toHaveProperty('mass_g');
  });
  it('一样的件一行，写几个', () => {
    const t = table();
    const two = { ...t, pieces: t.pieces.map((p) => (p.id === 'pad' ? { ...p, features: { ...p.features, sha256: 'sha-cover' } } : p)) };
    expect(rowsOf(two, js(), all, parts, [], undefined).map((r) => [r.name, r.count])).toEqual([['arm', 1], ['cover', 2], ['fore', 1], ['screw', 1]]);
  });
});

it('电压只给用到的舵机都有数的；少谁说谁', () => {
  const js = [{ id: 'a', label: '肩', servo: 'sc09' }, { id: 'b', label: '肘', servo: 'sts' }, { id: 'c' }] as any[];
  const [sc, st] = [{ name: 'SC09', joints: ['肩'] }, { name: 'STS', joints: ['肘'] }];
  expect(voltsOf(js, servos, { sc09: 'SC09 舵机（SCS0009）', sts: 'STS' })).toEqual([{ volts: 4.8, lacks: [st] }, { volts: 6, lacks: [] }, { volts: 7.4, lacks: [sc] }]);
  expect(voltsOf([], servos, {})).toEqual([]);
});

it('手上拿的：空手是 0 克；拿在哪跟着那个件走；件拿走了就不交', () => {
  expect(ask(handTo(own, 0)).motion.load).toEqual({ grams: 0 });
  const held = handTo(own, 100);
  const at: Own = { ...held, motion: { ...held.motion, load: { ...held.motion.load!, on: 'fore', at: [90, 0, 7] } } };
  expect(ask(at).motion.load).toEqual({ grams: { value: 100, source: 'measured' }, on: 'fore', at: [90, 0, 7] });
  expect(ask(at, turn(table(), 'fore', moved(HERE, [0, 0, 4]))).motion.load!.at).toEqual([90, 0, 11]);
  // 换个克数，拿的地方不变
  expect(ask(handTo(at, 50)).motion.load).toMatchObject({ on: 'fore', at: [90, 0, 7], grams: { value: 50 } });
  expect(ask(handTo(at, null)).motion.load).toBeUndefined();
  expect(ask(at, { ...table(), pieces: table().pieces.filter((p) => p.id !== 'fore') }).motion.load).toBeUndefined();
});

it('从文件读动作：自己放的件编号换张台面就不是它了，只留克数；装配包里的件照旧', () => {
  const known = { joints: jointsOf(table(), own), poses: {} };
  const file = (on: string) => JSON.stringify({ schema: 'pac.motion/1', name: 'a', rows: [{ to: { j1: 5 }, seconds: 1 }], load: { grams: 100, on, at: [1, 2, 3] } });
  expect(fromFile(file('own-7'), known).load).toEqual({ grams: 100 });
  expect(fromFile(file('palm'), known).load).toEqual({ grams: 100, on: 'palm', at: [1, 2, 3] });
});

it('存下来的台面：写得不对的不收', () => {
  const bench = (burden: unknown) => ({ schema: 'pac.bench/1', count: 0, parts: [{ id: 'a', name: 'a', kind: 'printed', sha256: 'x' }], pieces: [], steps: [], own: { ...EMPTY, burden } });
  expect(usable(bench({ up: standOn(table(), all, SIDES[0]), volts: 6, made: { x: { said: { of: 'pla' }, who: { arm: 'printed||' } }, y: { said: { grams: 2 }, who: {} } } }))).toBe(true);
  for (const bad of [{ up: { dir: [0, 1] } }, { up: { dir: [0, 0, 1], stood: { a: [1] } } }, { volts: '6' }, { volts: 5000 }, { up: { dir: [0, 0, 0], stood: {} } }, { volts: 0 }, { made: { x: { said: { of: 'toString' }, who: {} } } }, { made: { x: { said: { grams: -1 }, who: {} } } }, { made: { x: { said: { of: 'pla' } } } }, { made: { x: {} } }]) expect(usable(bench(bad))).toBe(false);
});

it('页面上认的「重」就是库里那一栏：有舵机的重量，螺丝没有', () => {
  const { groups } = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, '../public/library/library.json'), 'utf8'));
  const has = (family: string) => groups.filter((g: any) => g.family === family).flatMap((g: any) => g.items).map((i: any) => i.sizes.some((s: any) => s.name === '重'));
  expect([has('servo').every(Boolean), has('screw').some(Boolean)]).toEqual([true, false]);
});
