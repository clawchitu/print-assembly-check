// 吸上以后摆在哪：和手算的差不超过 1e-6 毫米。零件和特征都是样例第 14 步的真件（pac features 量的）。
import { describe, expect, it } from 'vitest';
import parts from '../public/parts/walle_step14.json';
import { type Features, type Plane, type Round, featureOf } from '../src/assemble/features';
import { type Piece, align, alignMore, depthOf, fits, onTable, openOf, sameLine, stopsOf, thicker, throughOf } from '../src/assemble/mate';
import { HERE, type Pose, add, dot, facing, moved, placed, spun, turned, unit } from '../src/assemble/pose';
import type { Vec3 } from '../src/model/types';

const features = (name: string) => parts.parts.find((p) => p.name.includes(name))!.features as unknown as Features;
const [PALM, PIN, LINK, SCREW] = ['手掌', '左 A 销', '左内连杆', '舵盘中心'].map(features);
const round = (f: Features, id: string) => featureOf(f, id) as Round;
// 护板上的孔、销的那根轴
const [HOLE, SHAFT] = [round(PALM, 'h2'), round(PIN, 's1')];
const ON = new Map<unknown, Features>([PALM, PIN, LINK, SCREW].flatMap((f) => f.features.map((x) => [x, f] as const)));
/** 样例件上的两处 */
const stops = (mine: Round, other: Round, flip = false, far = false) => stopsOf(mine, other, flip, far, { mine: ON.get(mine)!, other: ON.get(other)! });
/** 每次都一样的「随便摆」 */
let seed = 7;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
const anywhere = (): Pose => {
  let p = moved(HERE, [rand() * 80, rand() * 80, rand() * 80]);
  for (let i = 0; i < 3; i++) p = spun(p, [rand() * 9, rand() * 9, 0], unit([rand(), rand(), rand()] as Vec3), rand() * 3);
  return p;
};
const worst = (a: Pose, b: Pose, f: Features) => Math.max(...[f.box.min, f.box.max].flatMap((v) => placed(a, v).map((x, i) => Math.abs(x - placed(b, v)[i]))));

it('转来转去还是刚体', () => {
  let p: Pose = HERE;
  for (let i = 0; i < 2000; i++) p = spun(p, [1, 2, 3], unit([rand(), rand(), rand()] as Vec3), rand() * 3);
  const [x, y, z] = ([[1, 0, 0], [0, 1, 0], [0, 0, 1]] as Vec3[]).map((v) => turned(p, v));
  for (const [a, b, want] of [[x, x, 1], [y, y, 1], [z, z, 1], [x, y, 0], [y, z, 0], [x, z, 0]] as [Vec3, Vec3, number][]) expect(Math.abs(dot(a, b) - want)).toBeLessThan(1e-12);
});

it('差一点点就反着的，也转得准', () => {
  for (const e of [0, 1e-14, 1e-12, 1e-9, 1e-6, 1e-4, 1e-2]) {
    for (let i = 0; i < 40; i++) {
      const a = unit([rand(), rand(), rand()] as Vec3);
      const b = unit(add(a, unit([rand(), rand(), rand()] as Vec3), e).map((x) => -x) as Vec3);
      const got = turned(facing(HERE, a, b, [1, 2, 3]), a);
      expect(Math.hypot(...got.map((x, k) => x - b[k]))).toBeLessThan(1e-12);
    }
  }
});

describe('销对护板孔', () => {
  it('从随便哪里开始，吸上再压到顶面平齐，就是说明书里装好的位置，差不超过 1e-6 mm', () => {
    const flush = stops(SHAFT, HOLE).find((s) => s.kind === 'top_flush')!;
    for (let i = 0; i < 50; i++) {
      const p = align(anywhere(), SHAFT, HOLE, false, flush.depth);
      // 绕自己的轴转多少都一样，只比轴线上的点
      for (const e of SHAFT.ends) placed(p, e.mouth).forEach((x, k) => expect(Math.abs(x - e.mouth[k])).toBeLessThan(1e-6));
      expect(depthOf(p, SHAFT, HOLE, false)).toBeCloseTo(flush.depth, 9);
    }
  });
  it('手掌也动过时，跟着手掌走', () => {
    const palm = anywhere();
    const p = align(anywhere(), SHAFT, onTable(palm, HOLE), false, 12);
    for (const e of SHAFT.ends) placed(p, e.mouth).forEach((x, k) => expect(Math.abs(x - placed(palm, e.mouth)[k])).toBeLessThan(1e-6));
  });
  it('反过来拖手掌去套销，相对位置一样', () => {
    const palm = align(anywhere(), HOLE, SHAFT, false, 12);
    const h = onTable(palm, HOLE);
    expect(dot(h.axis.dir, SHAFT.axis.dir)).toBeCloseTo(1, 12);
    h.ends[0].mouth.forEach((x, k) => expect(Math.abs(x - SHAFT.ends[0].mouth[k])).toBeLessThan(1e-6));
  });
  it('翻个头：另一头先进，停的深度一样；从下面进：尖朝上', () => {
    const up = align(HERE, SHAFT, HOLE, true, 3);
    expect(turned(up, SHAFT.axis.dir)[2]).toBeCloseTo(1);
    expect(placed(up, SHAFT.ends[0].mouth)[2]).toBeCloseTo(25.2 - 3, 9);
    const below = align(HERE, SHAFT, HOLE, true, 1, true);
    expect(placed(below, SHAFT.ends[1].mouth)[2]).toBeCloseTo(22.2 + 1, 9);
    for (const [p, flip, far, d] of [[up, true, false, 3], [below, true, true, 1]] as const) expect(depthOf(p, SHAFT, HOLE, flip, far)).toBeCloseTo(d, 9);
  });
  it('自己不翻、从孔的另一头进：尾端先进，朝向不变', () => {
    const h = round(LINK, 'h1');
    const p = align(anywhere(), SHAFT, h, false, 1, true);
    expect(dot(turned(p, SHAFT.axis.dir), h.axis.dir)).toBeCloseTo(1, 9);
    const want = add(h.ends[1].mouth, unit(add(h.ends[0].mouth, h.ends[1].mouth, -1)), 1);
    placed(p, SHAFT.ends[0].mouth).forEach((x, k) => expect(Math.abs(x - want[k])).toBeLessThan(1e-6));
    expect(depthOf(p, SHAFT, h, false, true)).toBeCloseTo(1, 9);
  });
  it('刻度：通孔没有「到底」，盲孔才有；带头的抵住台肩', () => {
    expect(stops(SHAFT, HOLE)).toEqual([{ depth: 0, kind: 'tip_at_mouth' }, { depth: expect.closeTo(12, 9), kind: 'top_flush' }]);
    expect(stops(SHAFT, round(PALM, 'h9')).map((s) => s.kind)).toEqual(['tip_at_mouth', 'tip_at_bottom', 'top_flush']);
    expect(stops(round(SCREW, 's2'), HOLE)).toEqual([{ depth: 0, kind: 'tip_at_mouth' }, { depth: expect.closeTo(4, 9), kind: 'shoulder' }]);
    // 反过来拿孔套，停的地方一样
    expect(stops(round(PALM, 'h9'), SHAFT)).toEqual(stops(SHAFT, round(PALM, 'h9')));
  });
  it('同一根轴线上隔着空的第二个孔也看：从护板孔下去，碰到顶板盲孔的底', () => {
    // 护板口 25.2，盲孔底 13.0
    expect(stops(SHAFT, round(PALM, 'h3')).find((s) => s.kind === 'tip_at_bottom')!.depth).toBeCloseTo(12.2, 9);
  });
  it('螺丝头比孔细就抵不住：头 Φ3.3 从 Φ5 的孔里穿过去，装好时也确实穿过去了', () => {
    const link = features('右内连杆 v2');
    const h5 = round(link, 'h5');
    expect(depthOf(HERE, round(SCREW, 's2'), h5, false)).toBeCloseTo(8.4, 6);
    expect(stopsOf(round(SCREW, 's2'), h5, false, false, { mine: SCREW, other: link }).map((s) => s.kind)).toEqual(['tip_at_mouth']);
    // 最深：头也从最里面那段孔（到 16.55）穿出去
    expect(throughOf(round(SCREW, 's2'), h5, false, false, { mine: SCREW, other: link })).toBeCloseTo(20.95 - 16.55 + (17.11 - 12.55), 2);
  });
  it('头已经在护板和顶板中间：抵住的是顶板口，不是外面的护板', () => {
    const [s2, h5] = [round(SCREW, 's2'), round(PALM, 'h5')];
    expect(stops(s2, h5).find((s) => s.kind === 'shoulder')!.depth).toBeCloseTo(4, 6);
    expect(stops(s2, round(PALM, 'h9')).slice(1).map((s) => s.depth)).toEqual([expect.closeTo(3.35, 6)]);
    // 头比两层中间的空还长：真的放不进去
    const long = { ...SCREW, features: SCREW.features.map((f) => (f.id === 's1' ? { ...f, ends: (f as Round).ends.map((e, i) => (i === 0 ? { ...e, at: add(e.at, [0, 0, 9]), mouth: add(e.mouth, [0, 0, 9]) } : e)) } : f)) } as Features;
    expect(stopsOf(s2, h5, false, false, { mine: long, other: PALM }).find((s) => s.kind === 'shoulder')!.depth).toBe(0);
  });
  it('头不是圆的、量不出多粗：不管选的是哪一段，都当它进不去孔', () => {
    const at = (z: number, kind: string) => ({ kind, at: [0, 0, z], mouth: [0, 0, z], chamfer: null });
    const seg = (id: string, d: number, a: object, b: object) => ({ ...SHAFT, id, drawn_diameter: d, ends: [b, a], either_way: false }) as unknown as Round;
    const bolt = { features: [seg('s1', 2, at(0, 'open'), at(5, 'shoulder')), seg('s2', 3, at(5, 'open'), at(9, 'shoulder'))], lines: [] } as unknown as Features;
    const wide = { features: [{ ...HOLE, id: 'h1', drawn_diameter: 4, ends: [at(0, 'open'), at(-20, 'open')] }], lines: [] } as unknown as Features;
    const depth = (id: string) => stopsOf(round(bolt, id), round(wide, 'h1'), false, false, { mine: bolt, other: wide }).find((s) => s.kind === 'shoulder')?.depth;
    expect([depth('s1'), depth('s2')]).toEqual([9, 4]);
  });
  it('台阶根部有圆角，两段轴中间空一截：肩膀就是后面那段粗的，不当成量不出', () => {
    // Φ2 长 5 接 Φ3 长 5，根部 R0.3；数字是 pac features 量真 STEP 得到的
    const at = (kind: string, z: number) => ({ kind, at: [0, 0, z], mouth: [0, 0, z], chamfer: null });
    const seg = (id: string, d: number, a: object, b: object) => ({ ...SHAFT, id, drawn_diameter: d, ends: [a, b], either_way: false }) as unknown as Round;
    const pin = (near: string) => ({ features: [seg('s1', 3, at('open', 10), at(near, 5)), seg('s2', 2, at('shoulder', 4.7), at('open', 0))], lines: [] }) as unknown as Features;
    const wide = (d: number) => ({ features: [{ ...HOLE, id: 'h1', drawn_diameter: d, ends: [at('open', 0), at('open', -20)] }], lines: [] }) as unknown as Features;
    const hard = (id: string, d: number, near = 'open') =>
      stopsOf(round(pin(near), id), round(wide(d), 'h1'), false, false, { mine: pin(near), other: wide(d) }).filter((s) => s.kind === 'shoulder' || s.kind === 'tip_at_bottom').map((s) => s.depth);
    expect([hard('s1', 3.2), hard('s2', 3.2)]).toEqual([[], []]);
    expect(hard('s2', 2.5)).toEqual([5]);
    // 粗的那段这一头也抵着东西：中间还有量不出的，照样当进不去
    expect(hard('s2', 3.2, 'shoulder')).toEqual([4.7]);
  });
  it('头底下有垫圈的，先抵住的是垫圈', () => {
    const [screw, link] = [features('右内连杆舵盘螺丝'), features('右内连杆 v2')];
    const at = stopsOf(round(screw, 's3'), round(link, 'h2'), false, false, { mine: screw, other: link });
    expect(at.at(-1)).toEqual({ depth: expect.closeTo(depthOf(HERE, round(screw, 's3'), round(link, 'h2'), false), 6), kind: 'shoulder' });
  });
  describe('台阶孔', () => {
    const end = (kind: string, z: number) => ({ kind, at: [0, 0, -z], mouth: [0, 0, -z], chamfer: null });
    const seg = (id: string, d: number, a: [string, number], b: [string, number]) => ({ id, kind: 'hole', certain: true, doubts: [], line: 'a1', either_way: false, drawn_diameter: d, length: b[1] - a[1], axis: { point: [0, 0, -a[1]], dir: [0, 0, -1] }, ends: [end(...a), end(...b)] }) as unknown as Round;
    const body = (...fs: Round[]) => ({ features: fs, lines: [] }) as unknown as Features;
    const of = (f: Features, id = 'h1') => stopsOf(SHAFT, round(f, id), false, false, { mine: PIN, other: f }).filter((s) => s.kind === 'tip_at_bottom').map((s) => s.depth);
    it('一段一段往里看，停在第一处进不去的地方', () => {
      expect(of(body(seg('h1', 4, ['open', 0], ['narrows', 4]), seg('h2', 2.2, ['open', 4], ['bottom', 7])))).toEqual([7]);
      expect(of(body(seg('h1', 4, ['open', 0], ['narrows', 4]), seg('h2', 2.2, ['open', 4], ['narrows', 6]), seg('h3', 1.5, ['open', 6], ['open', 9])))).toEqual([6]);
      expect(of(body(seg('h1', 4, ['open', 0], ['narrows', 4]), seg('h2', 2.2, ['open', 4], ['open', 7])))).toEqual([]);
      // 变小了，但接着多粗没量出来：当它进不去
      expect(of(body(seg('h1', 4, ['open', 0], ['narrows', 4])))).toEqual([4]);
    });
    it('紧配合：一样紧的第二个孔也进得去，更紧的不行', () => {
      const two = (d: number) => body(seg('h1', 1.95, ['open', 0], ['open', 3]), seg('h2', d, ['open', 5], ['open', 8]));
      expect(of(two(1.95))).toEqual([]);
      expect(of(two(1.8))).toEqual([5]);
    });
    it('带头的进沉孔：头抵在沉孔的底上；头比沉孔粗，抵在外面', () => {
      const head = (d: number) => {
        const f = body(seg('h2', d, ['open', -3], ['narrows', 0]), seg('h1', 2.2, ['open', 0], ['open', 9]));
        return stopsOf(round(SCREW, 's2'), round(f, 'h1'), false, false, { mine: SCREW, other: f }).find((s) => s.kind === 'shoulder')!.depth;
      };
      expect(head(4)).toBeCloseTo(4, 9);
      expect(head(3)).toBeCloseTo(1, 9);
    });
  });
  it('还没定的：插多深；销怎么转、哪头朝前都一样，不用定', () => {
    expect(openOf(PIN, SHAFT)).toEqual([{ kind: 'slide', settled_by: null }, { kind: 'turn', settled_by: 'same_shape' }, { kind: 'flip', settled_by: 'same_shape' }]);
    expect(openOf(SCREW, round(SCREW, 's2')).map((o) => o.kind)).toEqual(['slide', 'turn']);
    expect(openOf(LINK, round(LINK, 'h1'))).toEqual(['slide', 'turn', 'flip'].map((kind) => ({ kind, settled_by: null })));
  });
  it('这根轴线上还穿过连杆孔和顶板孔，由近到远', () => {
    const pieces: Piece[] = [{ id: 'palm', features: PALM, pose: HERE }, { id: 'link', features: LINK, pose: HERE }];
    expect(sameLine(pieces, HOLE, [{ instance: 'palm', feature: 'h2' }]).map((x) => [x.instance, x.feature.id])).toEqual([['link', 'h1'], ['palm', 'h5']]);
    expect(sameLine([pieces[0], { ...pieces[1], pose: moved(HERE, [0.1, 0, 0]) }], HOLE, [{ instance: 'palm', feature: 'h2' }]).map((x) => x.instance)).toEqual(['palm']);
  });
});

it('配不配得上：轴对孔、面对面；粗得离谱的不算，粗一点的算、说粗多少', () => {
  const wide = (d: number) => ({ ...SHAFT, drawn_diameter: d });
  expect([fits(SHAFT, HOLE), fits(SHAFT, SHAFT), fits(HOLE, HOLE), fits(SHAFT, PALM.features.at(-1)!), fits(wide(2.3), HOLE), fits(wide(2.5), HOLE)]).toEqual([true, false, false, false, true, false]);
  expect(thicker(wide(2.3), HOLE)).toBeCloseTo(0.3);
  expect(thicker(HOLE, SHAFT)).toBe(0);
});

describe('面贴面，再对一处', () => {
  const planes = (f: Features) => f.features.filter((x): x is Plane => x.kind === 'plane');
  const bottom = planes(LINK).find((p) => p.normal[2] < -0.999 && Math.abs(p.point[2] - 16.55) < 1e-6)!;
  const deck = planes(PALM).find((p) => p.normal[2] > 0.999 && Math.abs(p.point[2] - 16.35) < 1e-6)!;
  it('贴平：高度和朝向定了，在面上的位置照原来的', () => {
    const start = moved(spun(HERE, [0, 0, 0], unit([1, 1, 0]), 0.4), [5, 6, 40]);
    const p = align(start, bottom, deck);
    const now = onTable(p, bottom);
    expect(dot(now.normal, deck.normal)).toBeCloseTo(-1, 12);
    expect(Math.abs(now.point[2] - 16.35)).toBeLessThan(1e-9);
    const was = onTable(start, bottom).point;
    expect([now.point[0], now.point[1]]).toEqual([expect.closeTo(was[0], 9), expect.closeTo(was[1], 9)]);
  });
  it('再对一个孔定住位置，再对一处定住转角；每一样只能定一次', () => {
    const piece = (pose: Pose): Piece => ({ id: 'link', features: LINK, pose });
    let open = openOf(LINK, bottom);
    const first = { mine: bottom as Plane, other: deck as Plane };
    const start = align(moved(spun(HERE, [0, 0, 0], [0, 0, 1], 0.7), [9, -4, 3]), bottom, deck);
    const one = alignMore(piece(start), first, open, round(LINK, 'h1'), HOLE)!;
    open = one.open;
    expect(open).toEqual([{ kind: 'slide_on', settled_by: 'mate' }, { kind: 'turn', settled_by: null }]);
    const at = onTable(one.pose, round(LINK, 'h1')).axis.point;
    expect([at[0], at[1]]).toEqual([expect.closeTo(-6, 9), expect.closeTo(22.2, 9)]);
    // 绕这个孔转：连杆另一头的孔对到它装好时的地方
    const goal = { mine: round(LINK, 'h1'), other: HOLE };
    const two = alignMore(piece(one.pose), goal, open, round(LINK, 'h2'), round(LINK, 'h2'))!;
    expect(two.off).toBeLessThan(1e-9);
    expect(two.open.every((o) => o.settled_by === 'mate')).toBe(true);
    expect(worst(two.pose, moved(HERE, [0, 0, -0.2]), LINK)).toBeLessThan(1e-6);
    expect(alignMore(piece(two.pose), goal, two.open, round(LINK, 'h2'), round(LINK, 'h2'))).toBeNull();
  });
  it('第二处的孔距差一点：转过去，说差多少；差得多就是对不上', () => {
    const at = (dy: number) => {
      const far = { ...round(LINK, 'h2'), axis: { ...round(LINK, 'h2').axis, point: add(round(LINK, 'h2').axis.point, [0, dy, 0]) } };
      return alignMore({ id: 'l', features: LINK, pose: HERE }, { mine: round(LINK, 'h1'), other: HOLE }, openOf(LINK, round(LINK, 'h1')), round(LINK, 'h2'), far);
    };
    expect(at(0.3)!.off).toBeGreaterThan(0.25);
    expect(at(1)).toBeNull();
  });
  it('第二处：轴对轴、粗得离谱的不行，孔对孔可以', () => {
    const open = openOf(LINK, bottom);
    const more = (mine: Round, other: Round) => alignMore({ id: 'l', features: LINK, pose: align(HERE, bottom, deck) }, { mine: bottom, other: deck }, open, mine, other);
    expect(more(SHAFT, onTable(moved(HERE, [1, 0, 0]), SHAFT))).toBeNull();
    expect(more({ ...SHAFT, drawn_diameter: 3 }, HOLE)).toBeNull();
    expect(more(round(LINK, 'h1'), HOLE)).not.toBeNull();
  });
  it('侧面也贴上以后（rail）：只顺着那条线动，对不上就不动', () => {
    const rail: Vec3 = [0, 1, 0];
    const open = [{ kind: 'slide_on', settled_by: null }, { kind: 'turn', settled_by: 'mate' }] as const;
    const pose = align(HERE, bottom, deck);
    const to = (by: Vec3) => alignMore({ id: 'l', features: LINK, pose }, { mine: bottom, other: deck }, [...open], round(LINK, 'h1'), onTable(moved(pose, by), round(LINK, 'h1')), rail);
    expect(to([0, 5, 0])!.pose[7] - pose[7]).toBeCloseTo(5, 9);
    // 横着差 0.2：不挪过去，说差 0.2
    const near = to([0.2, 5, 0])!;
    expect([near.pose[3] - pose[3], near.off]).toEqual([expect.closeTo(0, 9), expect.closeTo(0.2, 9)]);
    expect(to([3, 5, 0])).toBeNull();
    // 再贴一个侧面：顺着线推过去
    const end = planes(LINK).find((p) => Math.abs(p.normal[2]) < 1e-9 && Math.abs(p.normal[1]) > 0.3)!;
    const m = onTable(pose, end);
    const wall = { ...m, point: add(m.point, [0, 7, 0]), normal: m.normal.map((x) => -x) as Vec3 };
    const got = alignMore({ id: 'l', features: LINK, pose }, { mine: bottom, other: deck }, [...open], end, wall, rail)!;
    expect([got.pose[3] - pose[3], got.pose[7] - pose[7]]).toEqual([expect.closeTo(0, 9), expect.closeTo(7, 9)]);
    expect(got.open[0].settled_by).toBe('mate');
  });
  it('台肩的面抵住孔口的面，插多深就定了', () => {
    const s2 = round(SCREW, 's2');
    const under = planes(SCREW).find((p) => dot(p.normal, s2.axis.dir) > 0.999 && Math.abs(dot(add(p.point, s2.ends[0].at, -1), s2.axis.dir)) < 1e-6)!;
    const top = planes(PALM).find((p) => p.normal[2] > 0.999 && Math.abs(p.point[2] - 25.2) < 1e-6)!;
    const pose = align(anywhere(), s2, HOLE);
    const r = alignMore({ id: 's', features: SCREW, pose }, { mine: s2, other: HOLE }, openOf(SCREW, s2), under, top)!;
    expect(r.open[0]).toEqual({ kind: 'slide', settled_by: 'mate' });
    expect(Math.abs(onTable(r.pose, s2).ends[0].at[2] - 25.2)).toBeLessThan(1e-6);
    // 两个面朝一边的抵不住
    const low = planes(PALM).find((p) => p.normal[2] < -0.999)!;
    expect(alignMore({ id: 's', features: SCREW, pose }, { mine: s2, other: HOLE }, openOf(SCREW, s2), under, low)).toBeNull();
    // 抵住的深度和刻度「台肩」说的是同一处
    expect(depthOf(r.pose, s2, HOLE, false)).toBeCloseTo(stops(s2, HOLE).find((x) => x.kind === 'shoulder')!.depth, 6);
  });
});
