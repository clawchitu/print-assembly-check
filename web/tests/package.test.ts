// 打开装配包：名字、准不准、关节、齿轮都照包里写的交给引擎；缺文件、写坏了的不开。
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { Sent, askFor } from '../src/assemble/ask';
import { snapTo } from '../src/assemble/near';
import { filesFor, findPackage, benchOf, leftOut, notAsked } from '../src/assemble/package';
import { moved } from '../src/assemble/pose';
import { type History, record } from '../src/assemble/table';
import { placed } from '../src/assemble/unzip';
import type { BenchPart } from '../src/assemble/useParts';
import { type Own, askMove, dropJoint, jointsOf } from '../src/move/own';
import { arm } from './arm-parts';

const real = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, '../../fixtures/walle_arm_v11/assembly.json'), 'utf8'));
const { features } = arm()[0];
const json = (x: unknown, name = 'assembly.json') => new File([typeof x === 'string' ? x : JSON.stringify(x)], name);
const motion = { schema: 'pac.motion/1', name: '往后收', rows: [{ to: { elbow: -90 }, seconds: 2 }] };
const open = async (pack = real) => {
  const found = (await findPackage([json(pack), json(motion, 'back.json'), json({ x: 1 }, 'other.json')]))!;
  const kept = benchOf(found.pack, found.motion, Object.keys(pack.parts).map((id) => ({ id, features: { ...features, sha256: pack.parts[id].sha256 }, mesh: id })), 3);
  return { parts: kept.parts as BenchPart[], t: (kept.table as History).now, own: (kept.own as History<Own>).now };
};

describe('照包里写的来', () => {
  it('右臂：件、关节、姿势、齿轮原样交出去', async () => {
    const { parts, t, own } = await open();
    const { table, motion: asked } = askMove(t, own, parts, {})!;
    expect(asked).toEqual(motion);
    const row = (x: any) => ({ id: x.id, file: x.file, label: x.label, kind: x.kind, ...(x.model && { model: x.model }) });
    expect((table.instances as any[]).map(row)).toEqual(Object.entries<any>(real.parts).map(([id, p]) => row({ ...p, id, file: p.sha256 })));
    expect((table.instances as any[]).every((x) => x.pose.join() === '1,0,0,0,0,1,0,0,0,0,1,0')).toBe(true);
    // 画的样子是 0 度的不写，意思一样；轴的方向写成一个长
    const plain = ({ drawn, ...j }: any) => ({ ...j, ...(drawn && { drawn }) });
    expect(table.joints).toEqual(real.joints.map(plain));
    expect([table.poses, table.gears, table.standard_parts]).toEqual([real.poses, real.gears, real.standard_parts]);
  });
  it('重量、朝上、电压、线：包里写了的照样交；线经过的件挪开了，走法不算数', async () => {
    const wires = [{ id: 'w', label: '线', length: { value: 300, source: 'measured' }, points: [{ on: 'link_a_l', at: [0, 0, 0] }] }];
    const mass_g = { value: 31.2, source: 'measured' };
    const pack = { ...real, up: [0, 0, 1], volts: 6, wires, parts: { ...real.parts, link_a_l: { ...real.parts.link_a_l, mass_g }, link_a_r: { ...real.parts.link_a_r, density_gcm3: mass_g } } };
    const { parts, t, own } = await open(pack);
    const { table } = askMove(t, own, parts, {})!;
    expect(table).toMatchObject({ up: [0, 0, 1], volts: 6, wires });
    const row = (id: string) => (table.instances as any[]).find((x) => x.id === id);
    expect([row('link_a_l').mass_g, row('link_a_r').density_gcm3]).toEqual([mass_g, mass_g]);
    const at = { ...t, pieces: t.pieces.map((p) => ({ ...p, pose: moved(p.pose, [5, 0, 0]) })) };
    const other = { ...t, pieces: t.pieces.map((p) => (p.id === 'link_a_r' ? { ...p, pose: moved(p.pose, [5, 0, 0]) } : p)) };
    expect(askMove(other, own, parts, {})!.table.wires).toEqual(wires);
    expect((askMove(at, own, parts, {})!.table.wires as any[])[0]).toEqual({ id: 'w', label: '线', length: wires[0].length });
  });
  it('手上拿的东西、绕着转轴走的线：件挪开、拿走，关节去掉、换了走法，都不照老样子交', async () => {
    const wrist = real.joints.find((j: any) => j.id === 'wrist');
    const load = { grams: { value: 500, source: 'measured' }, on: wrist.moves.at(-1), at: [10, 0, 0] };
    const wires = [{ id: 'w', points: [{ on: wrist.base, at: [0, 0, 0] }, { on: wrist.moves[0], at: [0, 0, 0], round: { joint: 'wrist', wrap: 90 } }] }];
    const { parts, t, own } = await open({ ...real, up: [0, 0, 1], wires });
    const holds = { ...own, motion: { ...own.motion, load } } as Own;
    const ask = (x: typeof t, o = holds) => { const { table, motion: m } = askMove(x, o, parts, {})!; return { load: m.load, wires: table.wires, up: table.up }; };
    expect(ask(t)).toEqual({ load, wires, up: [0, 0, 1] });
    const shift = (f: (p: (typeof t.pieces)[number]) => (typeof t.pieces)[number]) => ({ ...t, pieces: t.pieces.map(f) });
    expect(ask(shift((p) => ({ ...p, pose: moved(p.pose, [100, 0, 0]) })))).toEqual({ load: { ...load, at: [110, 0, 0] }, wires: [{ id: 'w' }], up: [0, 0, 1] });
    expect(ask({ ...t, pieces: t.pieces.filter((p) => p.id !== load.on) }).load).toBeUndefined();
    // 底座转了 90 度，朝上就不是写的那一边了
    expect(ask(shift((p) => ({ ...p, pose: [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0] as any })))).toEqual({ load, wires: [{ id: 'w' }], up: undefined });
    expect(ask(t, dropJoint(holds, 'wrist')).wires).toEqual([{ id: 'w' }]);
    const other = { ...holds, joints: holds.joints.map((j) => (j.id === 'wrist' ? { ...j, moves: j.moves.slice(1), on: { ...j.on, instance: j.moves[1] } } : j)) };
    expect(ask(t, other).wires).toEqual([{ id: 'w' }]);
  });
  it('件挪开了，轴跟着件走，齿轮那几条不带', async () => {
    const { parts, t, own } = await open();
    const at = { ...t, pieces: t.pieces.map((p) => ({ ...p, pose: moved(p.pose, [5, 0, 0]) })) };
    const { table } = askMove(at, own, parts, {})!;
    expect((table.joints as any[])[1].axis.point).toEqual([5, 0, -78]);
    expect(table).not.toHaveProperty('gears');
  });
  it('去掉领头的关节，跟着它的自己能转；领头的转不了，跟着的也不算', async () => {
    const { t, own } = await open();
    expect(dropJoint(own, 'grip').joints.filter((j) => j.follows)).toEqual([]);
    const less = { ...t, pieces: t.pieces.filter((p) => !real.joints[3].moves.includes(p.id)) };
    expect(jointsOf(less, own).map((j) => j.id)).toEqual(['shoulder', 'elbow', 'wrist']);
  });
  it('套在销上转的齿轮：查动作换成那个孔的轴线', async () => {
    const pack = { ...real, holes: [{ id: 'l.a', part: 'link_a_l', from: [1, 2, 3], to: [1, 2, 8] }], gears: [{ ...real.gears[0], b: { part: 'link_a_l', teeth: 12, axis_hole: 'l.a' } }] };
    const { parts, t, own } = await open(pack);
    expect((askMove(t, own, parts, {})!.table.gears as any[])[0].b).toEqual({ part: 'link_a_l', teeth: 12, axis: { point: [1, 2, 3], dir: [0, 0, 5] } });
  });
  it('一起选的动作文件读不懂、多出来的，说是哪个', async () => {
    const odd = async (...files: File[]) => (await findPackage([json(real), ...files]))!.odd;
    expect(await odd(json('{', 'a.json'), json({ x: 1 }, 'b.json'))).toEqual([{ name: 'a.json', why: '读不懂，没用上' }]);
    expect(await odd(json({ schema: 'pac.motion/9' }, 'a.json'))).toEqual([{ name: 'a.json', why: '动作读不懂，没用上：这不是动作文件（pac.motion/1）' }]);
    expect(await odd(json(motion, 'a.json'), json(motion, 'b.json'))).toEqual([{ name: 'b.json', why: '一次只开一段动作，这一段没用上' }]);
  });
});

describe('拼装页一步一步查', () => {
  const plane = (id: string, point: number[], normal: number[]) => ({ id, kind: 'plane', point, normal, area: 100, certain: true });
  const f = (sha256: string, ...all: any[]): any => ({ schema: 'pac.features/1', sha256, box: { min: [0, 0, 0], max: [9, 9, 9] }, lines: [], features: all });
  const put = (pack: any, all: Record<string, any>) => benchOf({ schema: 'pac.assembly/2', name: 'x', parts: Object.fromEntries(Object.keys(all).map((k) => [k, { label: `${k} 件` }])), ...pack }, null, Object.entries(all).map(([id, features]) => ({ id, mesh: '', features })), 1) as any;
  const snap = (t: any, id: string, to: string, i = 0) => {
    const at = (x: string) => t.pieces.find((p: any) => p.id === x).features.features;
    return record(snapTo(t, id, at(id)[0], { instance: to, feature: at(to)[i], side: 0 }, true));
  };
  it('估的位置：引擎记在前一步上的，要说没查', () => {
    const stackups = [{ id: 'lid_at', label: '盖子的位置', dim: { value: 10, source: 'estimated', range: [9.5, 19] }, dir: [0, 1, 0], moves: 'lid', relative_to: 'wall' }];
    const k = put({ stackups }, { base: f('a', plane('p1', [0, 0, 6], [0, 0, 1]), plane('p2', [0, 14, 6], [0, 0, 1])), lid: f('b', plane('p1', [0, 0, 6], [0, 0, -1])), wall: f('c', plane('p1', [0, 14, 6], [0, 0, -1])) });
    const one = snap(k.table.now, 'lid', 'base');
    const two = snap(one, 'wall', 'base', 1);
    const said = [askFor(one, 1, k.parts, new Sent()), askFor(two, 2, k.parts, new Sent())].flatMap((a) => a.skipped ?? []);
    expect(said.join()).toContain('盖子的位置');
  });
  it('两个齿轮先各在一摊、后来才并到一起：引擎没看过齿，要说；先后放在同一摊的照旧', () => {
    const gears = [{ id: 'g', a: { part: 'a', teeth: 12, axis: { point: [0, 0, 4], dir: [0, 0, 1] } }, b: { part: 'b', teeth: 12, axis: { point: [12, 0, 4], dir: [0, 0, 1] } } }];
    const up = (x: number) => plane('p2', [x, 0, 4], [0, 0, 1]);
    const k = put({ gears }, { base: f('p', plane('p1', [0, 0, 4], [0, 0, 1]), up(12)), a: f('a', plane('p1', [0, 0, 4], [0, 0, -1])), b: f('b', plane('p1', [12, 0, 4], [0, 0, -1]), plane('p2', [12, 0, 0], [0, 0, -1])) });
    const one = snap(k.table.now, 'a', 'base');
    const two = snap(one, 'b', 'base', 1);
    expect(askFor(two, 2, k.parts, new Sent()).skipped).toBeUndefined();
    const ids = ['base', 'a', 'b'];
    expect(notAsked(two, ids, (x) => x, () => ({ here: false, ever: false }))).toEqual(['a 和 b 的齿没查：是后来才并到一起的']);
    expect(notAsked(two, ids, (x) => x, () => ({ here: false, ever: true }))).toEqual([]);
  });
  it('套在销上转的齿轮会晃，不能当成不晃的交出去：不交，说没查', () => {
    const k = put({ holes: [{ id: 'b.A', part: 'b', from: [12, 0, 8], to: [12, 0, 4] }],
      gears: [{ id: 'g', a: { part: 'a', teeth: 12, axis: { point: [0, 0, 4], dir: [0, 0, 1] } }, b: { part: 'b', teeth: 12, axis_hole: 'b.A' } }] },
    { palm: f('p', plane('p1', [0, 0, 4], [0, 0, 1]), plane('p2', [12, 0, 4], [0, 0, 1])), a: f('a', plane('p1', [0, 0, 4], [0, 0, -1])), b: f('b', plane('p1', [12, 0, 4], [0, 0, -1])) });
    const one = snap(k.table.now, 'a', 'palm');
    expect(askFor(one, 1, k.parts, new Sent()).skipped).toBeUndefined();
    const asked = askFor(snap(one, 'b', 'palm', 1), 2, k.parts, new Sent());
    expect(asked.table).not.toHaveProperty('gears');
    expect(asked.skipped).toEqual(['a 件 和 b 件 的齿没查：套在销上转的齿轮，这一页还不会查']);
  });
  it('没量准的尺寸交给引擎；件挪开了就不算数，说没查', () => {
    const stackups = [{ id: 'lid_at', label: '盖子离墙', dim: { value: 12, source: 'estimated', range: [9, 12.5] }, dir: [0, 1, 0], moves: ['lid', 'knob'], relative_to: 'base' }];
    const all = { base: f('a', plane('p1', [0, 12, 5], [0, 0, 1])), lid: f('b', plane('p1', [0, 12, 5], [0, 0, -1])), knob: f('c', plane('p1', [0, 12, 5], [0, 0, -1])) };
    const k = put({ stackups }, all);
    // 还没装上的件先不写进去，引擎不认得
    expect(askFor(snap(k.table.now, 'lid', 'base'), 1, k.parts, new Sent()).table).toHaveProperty('stackups', [{ ...stackups[0], moves: ['lid'] }]);
    const t = { ...k.table.now, pieces: k.table.now.pieces.map((p: any) => (p.id === 'lid' ? { ...p, pose: moved(p.pose, [0, 0, 30]), features: { ...p.features, features: [plane('p1', [3, 12, 5], [0, 0, -1])] } } : p)) };
    const asked = askFor(snap(t, 'lid', 'base'), 1, k.parts, new Sent());
    expect([asked.table.stackups, asked.skipped]).toEqual([undefined, ['「盖子离墙」的位置靠没量准的尺寸，差一点会不会撞没查：件不在画的位置了']]);
  });
});

describe('对文件', () => {
  const sha = (s: string) => createHash('sha256').update(s).digest('hex');
  const pack = { schema: 'pac.assembly/2', parts: { a: { file: 'a.step', sha256: sha('A') }, 'b#1': { file: 'b1.step', sha256: sha('B') }, 'b#2': { file: 'b2.step', sha256: sha('B') }, spare: { file: 's.step', sha256: sha('S') } }, steps: [{ installed: ['a'] }, { part: 'b' }] };
  const step = (name: string, s: string) => new File([s], name);
  it('照指纹认，改过名也认得；没装上的件不要；成组的都算', async () => {
    const got = await filesFor(pack as any, [step('改过名.step', 'A'), step('b1.step', 'B')]);
    expect(got.map((x) => [x.id, x.file.name])).toEqual([['a', '改过名.step'], ['b#1', 'b1.step'], ['b#2', 'b1.step']]);
  });
  it('步骤里没写、关节会动的件也要：缺文件不开，给了就和关节一起打开', async () => {
    const turn = { ...pack, steps: [{ id: '1', action: 'state', installed: ['a'] }], joints: [{ id: 'j', axis: { point: [0, 0, 0], dir: [0, 0, 1] }, base: 'a', moves: ['spare'] }] };
    await expect(filesFor(turn as any, [step('a.step', 'A')])).rejects.toThrow('有 1 个零件文件没找到，或者和 assembly.json 写的不是同一版：s.step');
    const got = await filesFor(turn as any, [step('a.step', 'A'), step('s.step', 'S')]);
    expect(got.map((x) => x.id)).toEqual(['a', 'spare']);
    const own = (benchOf(turn as any, null, got.map(({ id }) => ({ id, features, mesh: id })), 1).own as History<Own>).now;
    expect(own.joints.map((j) => [j.base, j.moves])).toEqual([['a', ['spare']]]);
    await expect(filesFor({ ...turn, joints: null } as any, [])).rejects.toThrow('assembly.json 里的步骤、关节、齿轮或线写得不对');
    await expect(filesFor({ ...turn, fixed: ['没有'] } as any, [step('a.step', 'A')])).rejects.toThrow('零件表里没有：没有');
  });
  it('没读的零件文件说出来：步骤里没用到的、包里没写的；内容一样的读过一份就行', async () => {
    const files = [step('a.step', 'A'), step('b1.step', 'B'), step('b2.step', 'B'), step('s.step', 'S'), ...['x', 'y', 'z', 'w'].map((n) => step(`${n}.step`, n)), json({}, 'geometry.json')];
    const used = [...new Set((await filesFor(pack as any, files)).map((x) => x.file))];
    const shas = Object.values(pack.parts);
    expect(await leftOut([step('a.step', '新改的')], used, shas)).toEqual([{ name: 'a.step', why: '和装配包里写的不是同一版，没放上台，没查', left: true }]);
    expect(await leftOut(files, used, shas)).toEqual([
      { name: 's.step', why: '装配包的步骤里没用到，没放上台，没查', left: true },
      { name: 'x.step、y.step、z.step 等 4 个文件', why: '装配包里没写到它，没放上台，没查', left: true },
    ]);
    expect(await leftOut(files.slice(0, 3), used, shas)).toEqual([]);
  });
  it('确认记录：用和 assembly.json 放在一起的那份；看不出来就不带，说一声', async () => {
    const at = (path: string, x: unknown) => placed(json(x, path.split('/').pop()), path);
    const odd = async (files: File[]) => { const f = (await findPackage(files))!; return [f.text.agreed, f.odd.map((o) => o.why)]; };
    expect(await odd([at('/包/assembly.json', pack), at('/包/baseline.json', { n: 1 }), at('/包/backup/baseline.json', { n: 2 })])).toEqual(['{"n":1}', ['别的文件夹里也有，只用了和 assembly.json 放在一起的那份']]);
    expect(await odd([at('assembly.json', pack), at('old/baseline.json', { n: 2 })])).toEqual([undefined, ['没和 assembly.json 放在一起，没用上']]);
    expect(await odd([json(pack), json({ n: 1 }, 'baseline.json')])).toEqual(['{"n":1}', []]);
    // 两个 zip，最外面的不算在一起
    expect(await odd([at('甲.zip/assembly.json', pack), at('乙.zip/baseline.json', { n: 2 })])).toEqual([undefined, ['没和 assembly.json 放在一起，没用上']]);
    expect(await odd([json(pack), json({ n: 1 }, 'baseline.json'), json({ n: 2 }, 'baseline.json')])).toEqual([undefined, ['有 2 份，不知道是哪一份，都没用上']]);
  });
  it('缺文件、换了版本：说是哪几个', async () => {
    await expect(filesFor(pack as any, [step('a.step', '改过'), step('b1.step', 'B')])).rejects.toThrow('有 1 个零件文件没找到，或者和 assembly.json 写的不是同一版：a.step');
  });
  it('写坏了的、两个包的、没有包的', async () => {
    await expect(findPackage([json('{')])).rejects.toThrow('assembly.json 读不懂');
    await expect(findPackage([json({ schema: 'pac.assembly/2' })])).rejects.toThrow('assembly.json 里没有写零件');
    await expect(findPackage([json(pack), json(pack, 'b.json')])).rejects.toThrow('里面有 2 个装配包，一次放一个');
    expect(await findPackage([step('a.step', 'A'), json({}, 'x.json')])).toBeNull();
  });
});
