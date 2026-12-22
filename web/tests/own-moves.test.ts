// 设关节：猜哪些件跟着转、人改、交给引擎的台面写成什么样。
import { describe, expect, it } from 'vitest';
import type { Feature, Features, Round } from '../src/assemble/features';
import type { Piece } from '../src/assemble/mate';
import { HERE, moved } from '../src/assemble/pose';
import { tableOf } from '../src/assemble/table';
import { layoutOf } from '../src/move/guess';
import { EMPTY, type Own, addJoint, alone, askMove, axisOf, dropJoint, editJoint, follow, jointsOf, pivotsOf, scattered, standing, withServo } from '../src/move/own';
import type { Vec3 } from '../src/model/types';

const base = { certain: true, doubts: [] };
const round = (id: string, kind: 'hole' | 'shaft', d: number, from: Vec3, to: Vec3): Round => {
  const v = to.map((x, i) => x - from[i]) as Vec3;
  const l = Math.hypot(...v);
  return { ...base, id, kind, line: `a-${id}`, axis: { point: from, dir: v.map((x) => x / l) as Vec3 }, either_way: true, drawn_diameter: d, length: l, ends: [from, to].map((at) => ({ kind: 'open' as const, at, mouth: at, chamfer: null })) as Round['ends'] };
};
const face = (id: string, point: Vec3, normal: Vec3, area: number): Feature => ({ ...base, id, kind: 'plane', point, normal, area });
const part = (id: string, min: Vec3, max: Vec3, features: Feature[]): Piece => ({ id, pose: HERE, features: { schema: 'pac.features/1', sha256: `sha-${id}`, box: { min, max }, features, lines: [] } as Features });

// 座上一根竖轴，臂套在上面转；臂上一颗螺丝压着盖，盖上贴一块垫；小臂用销挂在臂的另一头；一颗珠子谁也不挨着
const arm = () => [
  part('foot', [-20, -20, -10], [20, 20, 5], [round('s1', 'shaft', 6, [0, 0, 0], [0, 0, 5]), round('h1', 'hole', 3, [15, 15, 0], [15, 15, -10]), face('p1', [0, 0, 0], [0, 0, 1], 900)]),
  part('nail', [13, 13, -8], [17, 17, 2], [round('s1', 'shaft', 3, [15, 15, 0], [15, 15, -8])]),
  part('arm', [-5, -5, 0], [60, 5, 5], [round('h1', 'hole', 6.2, [0, 0, 0], [0, 0, 5]), round('h2', 'hole', 2.1, [20, 0, 5], [20, 0, 0]), round('h3', 'hole', 4, [50, 0, 0], [50, 0, 5]), face('p1', [30, 0, 5], [0, 0, 1], 400), face('p2', [0, 0, 0], [0, 0, -1], 300)]),
  part('cover', [10, -5, 5], [30, 5, 7], [round('h1', 'hole', 2.4, [20, 0, 7], [20, 0, 5]), face('p1', [20, 0, 5], [0, 0, -1], 200), face('p2', [20, 0, 7], [0, 0, 1], 200)]),
  part('screw', [18, -2, 0], [22, 2, 9], [round('s1', 'shaft', 2, [20, 0, 7], [20, 0, 0])]),
  part('pad', [12, -4, 7], [28, 4, 8], [face('p1', [20, 0, 7], [0, 0, -1], 100)]),
  part('fore', [45, -5, 5], [90, 5, 10], [round('s1', 'shaft', 3.9, [50, 0, 0], [50, 0, 5]), face('p1', [55, 0, 5], [0, 0, -1], 100)]),
  part('bead', [200, 0, 0], [205, 5, 5], []),
];
const t = () => tableOf(arm());
const add = (own: Own, instance: string, feature: string) => addJoint(t(), own, layoutOf(arm()), { instance, feature })!;
const of = (own: Own, id: string) => own.joints.find((j) => j.id === id)!;
const parts = arm().map((p) => ({ id: p.id, name: `${p.id} 的名字`, kind: 'printed' }));

describe('猜哪些件跟着转', () => {
  it('点臂上的孔：螺丝连着的、贴着的、销挂着的都跟着，座不动，谁也不挨着的说不知道', () => {
    const { own, id } = add(EMPTY, 'arm', 'h1');
    expect(of(own, id).moves).toEqual(['arm', 'cover', 'screw', 'pad', 'fore']);
    expect(of(own, id)).toMatchObject({ base: 'foot', limits: [null, null], from: { axis: 'person', moves: 'guess' } });
    expect(own.lost).toEqual(['bead']);
  });
  it('先设里面还是先设外面，最后一样', () => {
    const one = add(add(EMPTY, 'arm', 'h1').own, 'fore', 's1').own;
    const two = add(add(EMPTY, 'fore', 's1').own, 'arm', 'h1').own;
    const sum = (o: Own) => o.joints.map((j) => `${j.on.instance}:${j.base}:${j.moves.join()}`).sort();
    expect(sum(one)).toEqual(['arm:foot:arm,cover,screw,pad', 'fore:arm:fore']);
    expect(sum(two)).toEqual(sum(one));
  });
  it('点座上的轴，座那一边转', () => {
    const { own, id } = add(EMPTY, 'foot', 's1');
    expect(of(own, id)).toMatchObject({ base: 'arm', moves: ['foot', 'nail'] });
  });
  it('平面不是轴；台上只有一个件，设不了', () => {
    expect(addJoint(t(), EMPTY, layoutOf(arm()), { instance: 'arm', feature: 'p1' })).toBeNull();
    const only = [arm()[2]];
    expect(addJoint(tableOf(only), EMPTY, layoutOf(only), { instance: 'arm', feature: 'h1' })).toBeNull();
  });
});

describe('人来改', () => {
  it('点一下加进来、拿出去，「猜」没了；说不动的记下来', () => {
    const { own, id } = add(EMPTY, 'arm', 'h1');
    const more = follow(own, id, 'bead', true);
    expect(of(more, id).moves).toContain('bead');
    expect(of(more, id).from.moves).toBe('person');
    expect(more.lost).toEqual([]);
    const less = follow(more, id, 'bead', false);
    expect(of(less, id).moves).not.toContain('bead');
    expect(less.fixed).toEqual(['bead']);
  });
  it('转轴那个件和它装在上面的件，改不了', () => {
    const { own, id } = add(EMPTY, 'arm', 'h1');
    expect(follow(own, id, 'arm', false)).toBe(own);
    expect(follow(own, id, 'foot', true)).toBe(own);
  });
  it('从里面一节拿到外面一节：一个件只在一个关节里', () => {
    const own = add(add(EMPTY, 'arm', 'h1').own, 'fore', 's1').own;
    const out = follow(own, 'j2', 'pad', true);
    expect([of(out, 'j1').moves, of(out, 'j2').moves]).toEqual([['arm', 'cover', 'screw'], ['fore', 'pad']]);
    expect(of(follow(out, 'j2', 'pad', false), 'j1').moves).toContain('pad');
  });
  it('不会绕成一圈', () => {
    const own = add(add(EMPTY, 'arm', 'h1').own, 'fore', 's1').own;
    // 小臂装在臂上：把小臂自己那一节再装回去就成圈了
    const looped = { ...own, joints: own.joints.map((j) => (j.id === 'j1' ? { ...j, base: 'pad' } : j)) };
    expect(follow(looped, 'j2', 'pad', true)).toBe(looped);
  });
  it('猜多了：只留点的那一个', () => {
    const own = add(EMPTY, 'arm', 'h1').own;
    expect(of(alone(own, 'j1'), 'j1').moves).toEqual(['arm']);
  });
  it('不要这个关节：件回到原来那一节，姿势和动作里也没有它', () => {
    const own: Own = { ...add(add(EMPTY, 'arm', 'h1').own, 'fore', 's1').own, poses: { 举: { j1: 10, j2: 20 } }, motion: { ...EMPTY.motion, start: { j2: 5 }, rows: [{ to: { j2: 30 } }, { to: { j1: 1, j2: 2 } }, { to: '举' }] } };
    const out = dropJoint(own, 'j2');
    expect(of(out, 'j1').moves).toContain('fore');
    expect(out.poses).toEqual({ 举: { j1: 10 } });
    expect(out.motion).toMatchObject({ start: {}, rows: [{ to: { j1: 1 } }, { to: '举' }] });
  });
  it('选舵机：行程先填上，算猜的；人定过的不动', () => {
    const servos = { sts3215: { travel_deg: { value: 360, source: 'estimated' } }, none: {} };
    const own = add(EMPTY, 'arm', 'h1').own;
    const got = withServo(own, 'j1', 'sts3215', servos);
    expect(of(got, 'j1')).toMatchObject({ limits: [-180, 180], servo: 'sts3215', from: { limits: 'guess' } });
    expect(of(withServo(got, 'j1', undefined, servos), 'j1')).toMatchObject({ limits: [null, null], servo: undefined });
    const set = editJoint(own, 'j1', { limits: [-10, 20], from: { ...of(own, 'j1').from, limits: 'person' } });
    expect(of(withServo(set, 'j1', 'sts3215', servos), 'j1').limits).toEqual([-10, 20]);
  });
});

describe('交给引擎的', () => {
  const ready = () => {
    const own = editJoint(add(EMPTY, 'arm', 'h1').own, 'j1', { label: '肩', limits: [-90, 45] });
    return { ...own, fixed: ['bead'], motion: { ...EMPTY.motion, rows: [{ to: { j1: 30, 没有的: 3 }, seconds: 2 }] } };
  };
  it('件照台上的位置，轴在台面坐标里，限位没设全就不写', () => {
    const a = askMove(t(), ready(), parts, {})!;
    expect(a.table).toMatchObject({ schema: 'pac.table/1', steps: [{ id: '1', action: 'state', installed: parts.map((p) => p.id) }], fixed: ['bead'], joints: [{ id: 'j1', label: '肩', axis: { point: [0, 0, 0], dir: [0, 0, 1] }, base: 'foot', limits: [-90, 45] }] });
    expect(a.motion.rows).toEqual([{ to: { j1: 30 }, seconds: 2 }]);
    const half = editJoint(ready(), 'j1', { limits: [null, 45] });
    expect(jointsOf(t(), half)[0].limits).toBeUndefined();
  });
  it('整摊挪开，轴跟着走', () => {
    const at = tableOf(arm().map((p) => ({ ...p, pose: moved(p.pose, [7, 0, 0]) })));
    expect(axisOf(at, { instance: 'arm', feature: 'h1' })!.point).toEqual([7, 0, 0]);
  });
  it('没有关节、没有动作，就没有可查的', () => {
    expect(askMove(t(), EMPTY, parts, {})).toBeNull();
    expect(askMove(t(), { ...ready(), motion: EMPTY.motion }, parts, {})).toBeNull();
  });
  it('舵机的数照库里的写；库里的件已经在台上就不写第二遍', () => {
    const servos = { sc09: { travel_deg: { value: 300, source: 'estimated' } } };
    const own = withServo(ready(), 'j1', 'sc09', servos);
    expect(askMove(t(), own, parts, servos)!.table.standard_parts).toEqual({ sc09: servos.sc09 });
    const lib = parts.map((p) => (p.id === 'nail' ? { ...p, library: 'sc09' } : p));
    expect(askMove(t(), own, lib, servos)!.table).not.toHaveProperty('standard_parts');
  });
  it('拼过的只查拼上的', () => {
    const step = { id: 'arm', n: 1, mates: [{ kind: 'coaxial' as const, mine: 'h1', to: { instance: 'foot', feature: 's1' }, flip: false }], open: [], far: false, picked: false, off: 0 };
    expect(standing({ ...t(), steps: [step] })).toEqual(['foot', 'arm']);
  });
  it('件拿走了，靠它的关节就不算', () => {
    const own = ready();
    expect(jointsOf(tableOf(arm().filter((p) => p.id !== 'arm')), own)).toEqual([]);
    expect(jointsOf(tableOf(arm().filter((p) => p.id !== 'pad')), own)[0].moves).not.toContain('pad');
  });
});

it('一步都没拼、不在画的位置，才说摆散了', () => {
  expect(scattered(t())).toBe(false);
  expect(scattered(tableOf(arm().map((p, i) => (i ? p : { ...p, pose: moved(p.pose, [1, 0, 0]) }))))).toBe(true);
});
it('一根轴线上只给一处可点', () => {
  const p = part('x', [0, 0, 0], [1, 1, 1], [round('h1', 'hole', 3, [0, 0, 0], [0, 0, 1]), { ...round('h2', 'hole', 6, [0, 0, 1], [0, 0, 2]), line: 'a-h1' }]);
  expect(pivotsOf(tableOf([p]), ['x']).map((x) => x.feature.id)).toEqual(['h2']);
});
