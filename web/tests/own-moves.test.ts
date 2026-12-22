// 设关节：猜哪些件跟着转、人改、交给引擎的台面写成什么样。
import { describe, expect, it } from 'vitest';
import { moved, placed } from '../src/assemble/pose';
import { tableOf } from '../src/assemble/table';
import { layoutOf } from '../src/move/guess';
import { EMPTY, type Own, addJoint, agree, alone, askMove, assign, axisOf, dropJoint, editJoint, follow, followJoint, jointsOf, leadsOf, pivotsOf, ratioTo, scattered, standing, turnGuessed, unset, unsure, withServo } from '../src/move/own';
import { anglesOf, posesOf } from '../src/move/motion';
import { arm, face, part, round } from './arm-parts';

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
  it('连成一圈的（四连杆）分不开：只算点的那个，圈上别的件一个个问；都说了、设成跟着转，才交给引擎', () => {
    // 两根杆的两头各用一根销挂在座和横杆上
    const pin = (id: string, x: number, y: number) => part(id, [x - 2, y - 2, 0], [x + 2, y + 2, 10], [round('s1', 'shaft', 4, [x, y, 0], [x, y, 10])]);
    const bar = (id: string, z: number, ...at: [number, number][]) => part(id, [-5, -5, z], [45, 45, z + 5], at.map(([x, y], i) => round(`h${i + 1}`, 'hole', 4, [x, y, z], [x, y, z + 5])));
    const wall = part('wall', [-20, -20, -10], [-10, 0, 10], [round('s1', 'shaft', 6, [-15, -10, 0], [-15, -10, 5])]);
    const ps = [wall, bar('hand', 0, [0, 0], [40, 0]), bar('left', 5, [0, 0], [0, 40]), bar('right', 5, [40, 0], [40, 40]), bar('jaw', 0, [0, 40], [40, 40]), pin('p1', 0, 0), pin('p2', 40, 0), pin('p3', 0, 40), pin('p4', 40, 40)];
    ps[1].features.features.push(round('h9', 'hole', 6.2, [-15, -10, 0], [-15, -10, 5]));
    ps[1].features.box.min = [-20, -20, 0];
    const wrist = addJoint(tableOf(ps), EMPTY, layoutOf(ps), { instance: 'hand', feature: 'h9' })!.own;
    expect(wrist.joints[0].moves).toHaveLength(8);
    const got = addJoint(tableOf(ps), wrist, layoutOf(ps), { instance: 'left', feature: 'h1' })!.own;
    expect(got.joints[1]).toMatchObject({ base: 'hand', moves: ['left'] });
    expect(got.joints[0].moves).not.toContain('left');
    expect([...got.lost].sort()).toEqual(['jaw', 'p2', 'p3', 'p4', 'right']);
    const said = [['p2', 'j1'], ['p3', 'j2']].reduce((o, [p, j]) => assign(o, p, j), got);
    const motion = { ...EMPTY.motion, rows: [{ to: { j2: 20 } }] };
    const names = ps.map((p) => ({ id: p.id, name: p.id, kind: 'printed' }));
    expect(askMove(tableOf(ps), { ...said, motion }, names, {})).toBeNull();
    // 右边那根和横杆自己有转轴：各设一个，跟着左边那根
    const right = addJoint(tableOf(ps), said, layoutOf(ps), { instance: 'right', feature: 'h1' })!.own;
    const jaw = addJoint(tableOf(ps), assign(right, 'p4', 'j3'), layoutOf(ps), { instance: 'jaw', feature: 'h2' })!.own;
    expect(jaw.joints.map((j) => [j.on.instance, j.base])).toEqual([['hand', 'wall'], ['left', 'hand'], ['right', 'hand'], ['jaw', expect.stringMatching(/right|p4/)]]);
    const linked = followJoint(tableOf(ps), followJoint(tableOf(ps), jaw, 'j3', 'j2'), 'j4', 'j2');
    // 销还没说完，不交
    expect(askMove(tableOf(ps), { ...linked, motion }, names, {})).toBeNull();
    const all = [['p1', 'j1'], ['p2', 'j1'], ['p4', 'j3']].reduce((o, [p, j]) => assign(o, p, j), linked);
    expect(unsure(tableOf(ps), all)).toEqual([]);
    expect(askMove(tableOf(ps), { ...all, motion }, names, {})!.table.joints).toMatchObject([{ id: 'j1' }, { id: 'j2' }, { follows: { joint: 'j2', ratio: 1 } }, { follows: { joint: 'j2', ratio: -1 } }]);
    // 横杆一直不歪
    const at = anglesOf(jointsOf(tableOf(ps), all), { j2: 20 });
    expect([at.j3, at.j4]).toEqual([20, -20]);
  });
  it('四连杆直接装在座上，转轴是单独的销：圈上别的件一个个问，装在座上', () => {
    const pin = (id: string, x: number, y: number) => part(id, [x - 2, y - 2, 0], [x + 2, y + 2, 10], [round('s1', 'shaft', 4, [x, y, 0], [x, y, 10])]);
    const bar = (id: string, z: number, ...at: [number, number][]) => part(id, [-5, -5, z], [45, 45, z + 5], at.map(([x, y], i) => round(`h${i + 1}`, 'hole', 4, [x, y, z], [x, y, z + 5])));
    const ps = [bar('hand', 0, [0, 0], [40, 0]), bar('left', 5, [0, 0], [0, 40]), bar('right', 5, [40, 0], [40, 40]), bar('jaw', 0, [0, 40], [40, 40]), pin('p1', 0, 0), pin('p2', 40, 0), pin('p3', 0, 40), pin('p4', 40, 40)];
    for (const list of [ps, [...ps].reverse()]) {
      const own = addJoint(tableOf(list), EMPTY, layoutOf(list), { instance: 'left', feature: 'h1' })!.own;
      expect(own.joints[0]).toMatchObject({ base: 'hand', moves: ['left'] });
      expect(own.lost).toEqual(expect.arrayContaining(['right', 'jaw']));
    }
    // 转轴是六角头螺栓、螺栓加螺母也一样：头和螺母的方框比杆粗，螺母只有孔
    const bolt = part('p1', [-3.5, -3.5, -3], [3.5, 3.5, 12], [round('s1', 'shaft', 4, [0, 0, 0], [0, 0, 12])]);
    const nut = part('nut', [-3.8, -3.8, 10], [3.8, 3.8, 13], [round('h1', 'hole', 3.4, [0, 0, 10], [0, 0, 13])]);
    // 长得不像销的：带一个横孔
    const eye = part('p1', [-8, -8, -8], [8, 8, 12], [round('s1', 'shaft', 4, [0, 0, 0], [0, 0, 12]), round('h1', 'hole', 6, [-8, 0, -5], [8, 0, -5])]);
    for (const list of [[bolt], [bolt, nut], [nut, bolt], [eye]].map((x) => [...x, ...ps.filter((p) => p.id !== 'p1')])) {
      const own = addJoint(tableOf(list), EMPTY, layoutOf(list), { instance: 'left', feature: 'h1' })!.own;
      expect(own.joints[0]).toMatchObject({ base: 'hand', moves: ['left'] });
      expect(own.lost).toEqual(expect.arrayContaining(['right', 'jaw']));
    }
    // 没连成圈的，照样把杆上的都带走，装在座上
    const open = ps.filter((p) => !['right', 'p2', 'p4'].includes(p.id));
    expect(addJoint(tableOf(open), EMPTY, layoutOf(open), { instance: 'left', feature: 'h1' })!.own.joints[0]).toMatchObject({ base: 'hand', moves: ['left', 'jaw', 'p3'] });
  });
  it('四连杆的转轴上卡着小件（开口销、带顶丝的轴挡）：圈上别的件一个个问', () => {
    const pin = (id: string, x: number, y: number, top = 10) => part(id, [x - 2, y - 2, 0], [x + 2, y + 2, top], [round('s1', 'shaft', 4, [x, y, 0], [x, y, top])]);
    const bar = (id: string, z: number, ...at: [number, number][]) => part(id, [-5, -5, z], [45, 45, z + 5], at.map(([x, y], i) => round(`h${i + 1}`, 'hole', 4, [x, y, z], [x, y, z + 5])));
    const rest = [bar('hand', 0, [0, 0], [40, 0]), bar('left', 5, [0, 0], [0, 40]), bar('right', 5, [40, 0], [40, 40]), bar('jaw', 0, [0, 40], [40, 40]), pin('p2', 40, 0), pin('p3', 0, 40), pin('p4', 40, 40)];
    const first = (...axle: ReturnType<typeof arm>) => addJoint(tableOf([...axle, ...rest]), EMPTY, layoutOf([...axle, ...rest]), { instance: 'left', feature: 'h1' })!.own;
    const asks = (own: Own) => {
      expect(own.joints[0].moves).toEqual(['left']);
      expect(own.lost).toEqual(expect.arrayContaining(['right', 'jaw']));
    };
    // 销头上一个横孔，穿着开口销
    const clevis = pin('p1', 0, 0, 16);
    clevis.features.features.push(round('h1', 'hole', 1.2, [-2, 0, 13], [2, 0, 13]));
    const split = part('split', [-5, -0.5, 12.5], [5, 0.5, 13.5], [round('s1', 'shaft', 1, [-5, 0, 13], [5, 0, 13])]);
    asks(first(clevis, split));
    // 光轴上套一个轴挡，侧面一颗顶丝
    const collar = part('collar', [-5, -5, 10], [5, 5, 15], [round('h1', 'hole', 4, [0, 0, 10], [0, 0, 15]), round('h2', 'hole', 2.5, [2, 0, 12.5], [5, 0, 12.5])]);
    const grub = part('grub', [2, -1.5, 11], [5, 1.5, 14], [round('s1', 'shaft', 3, [2, 0, 12.5], [5, 0, 12.5])]);
    asks(first(pin('p1', 0, 0, 16), collar, grub));
    // 光轴伸得比杆还长
    asks(first(pin('p1', 0, 0, 200), collar, grub));
  });
  it('圈上粘着的垫片没有螺丝，也要问跟谁走', () => {
    const pin = (id: string, x: number, y: number) => part(id, [x - 2, y - 2, 0], [x + 2, y + 2, 10], [round('s1', 'shaft', 4, [x, y, 0], [x, y, 10])]);
    const bar = (id: string, z: number, ...at: [number, number][]) => part(id, [-5, -5, z], [45, 45, z + 5], at.map(([x, y], i) => round(`h${i + 1}`, 'hole', 4, [x, y, z], [x, y, z + 5])));
    const right = bar('right', 5, [40, 0], [40, 40]);
    right.features.features.push(face('f1', [45, 20, 7], [1, 0, 0], 40));
    const ps = [bar('hand', 0, [0, 0], [40, 0]), bar('left', 5, [0, 0], [0, 40]), right, bar('jaw', 0, [0, 40], [40, 40]), pin('p1', 0, 0), pin('p2', 40, 0), pin('p3', 0, 40), pin('p4', 40, 40), part('pad', [45, 15, 5], [47, 25, 10], [face('f1', [45, 20, 7], [-1, 0, 0], 40)])];
    expect(addJoint(tableOf(ps), EMPTY, layoutOf(ps), { instance: 'left', feature: 'h1' })!.own.lost).toContain('pad');
  });
  it('转轴那个件自己不会被圈抢走', () => {
    const pin = (id: string, x: number, y: number) => part(id, [x - 2, y - 2, 0], [x + 2, y + 2, 10], [round('s1', 'shaft', 4, [x, y, 0], [x, y, 10])]);
    const bar = (id: string, z: number, ...at: [number, number][]) => part(id, [-5, -5, z], [45, 45, z + 5], at.map(([x, y], i) => round(`h${i + 1}`, 'hole', 4, [x, y, z], [x, y, z + 5])));
    const ps = [part('wall', [-20, -20, -10], [-10, 0, 10], [round('s1', 'shaft', 6, [-15, -10, 0], [-15, -10, 5])]), bar('hand', 0, [0, 0], [40, 0]), bar('left', 5, [0, 0], [0, 40]), bar('right', 5, [40, 0], [40, 40]), bar('jaw', 0, [0, 40], [40, 40]), pin('p1', 0, 0), pin('p2', 40, 0), pin('p3', 0, 40), pin('p4', 40, 40)];
    ps[1].features.features.push(round('h9', 'hole', 6.2, [-15, -10, 0], [-15, -10, 5]));
    ps[1].features.box.min = [-20, -20, 0];
    const wrist = addJoint(tableOf(ps), EMPTY, layoutOf(ps), { instance: 'hand', feature: 'h9' })!.own;
    const got = addJoint(tableOf(ps), wrist, layoutOf(ps), { instance: 'hand', feature: 'h1' });
    expect(got === null || got.own.joints[0].moves.includes('hand')).toBe(true);
  });
  it('后来放上来的件贴着大臂也贴着座，在座上再设一个关节，还是要问；挂在它上面的也要问', () => {
    const ps = arm().filter((p) => p.id !== 'bead');
    const [foot, big] = ['foot', 'arm'].map((id) => ps.find((p) => p.id === id)!);
    big.features.features.push(face('p9', [30, 5, 2], [0, 1, 0], 200));
    foot.features.box.min = [-40, -40, -10]; foot.features.box.max = [45, 20, 5];
    foot.features.features.push(round('h2', 'hole', 3, [-30, -30, 0], [-30, -30, -10]));
    ps.push(part('peg', [-32, -32, -8], [-28, -28, 2], [round('s1', 'shaft', 3, [-30, -30, 0], [-30, -30, -8])]));
    const o1 = addJoint(tableOf(ps), EMPTY, layoutOf(ps), { instance: 'arm', feature: 'h1' })!.own;
    const more = [...ps, part('late', [20, 5, 0], [40, 12, 5], [face('p1', [30, 5, 2], [0, -1, 0], 200), face('p2', [30, 10, 0], [0, 0, -1], 40), face('p3', [30, 12, 2], [0, 1, 0], 50)]),
      part('later', [20, 12, 0], [40, 14, 5], [face('p1', [30, 12, 2], [0, -1, 0], 50)])];
    expect(unsure(tableOf(more), o1)).toEqual(['late', 'later']);
    const o2 = addJoint(tableOf(more), o1, layoutOf(more), { instance: 'peg', feature: 's1' })!.own;
    expect(unsure(tableOf(more), o2)).toEqual(['late', 'later']);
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
    expect(of(more, id).from.moves).toBe('guess');
    expect(of(agree(more, id), id).from.moves).toBe('person');
    expect(of(agree(more, id, 'axis'), id).from).toMatchObject({ axis: 'person', moves: 'guess' });
    expect(more.lost).toEqual([]);
    const less = follow(more, id, 'bead', false);
    expect(of(less, id).moves).not.toContain('bead');
    expect(less.fixed).toEqual(['bead']);
  });
  it('不知道的那个，说了跟谁走就不再问；还没说就不交给引擎', () => {
    const { own, id } = add(EMPTY, 'arm', 'h1');
    const motion = { ...EMPTY.motion, rows: [{ to: { [id]: 30 } }] };
    expect(askMove(t(), { ...own, motion }, parts, {})).toBeNull();
    const said = assign(own, 'bead', id);
    expect(of(said, id).moves).toContain('bead');
    expect(askMove(t(), { ...said, motion }, parts, {})).not.toBeNull();
    // 再设小臂：珠子也不挨着它，不问第二遍
    expect(add(said, 'fore', 's1').own.lost).toEqual([]);
    expect(assign(own, 'bead', null)).toMatchObject({ lost: [], fixed: ['bead'] });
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
    expect(out.motion).toMatchObject({ start: {}, rows: [{ to: {} }, { to: { j1: 1 } }, { to: '举' }] });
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

describe('说不准的，不能悄悄当成不动', () => {
  const motion = { ...EMPTY.motion, rows: [{ to: { j1: 30, j2: 20 }, seconds: 1 }] };
  const both = () => add(add(EMPTY, 'arm', 'h1').own, 'fore', 's1').own;
  // 大臂和小臂中间夹一块，两边贴得一样多
  const between = () => {
    const ps = [...arm(), part('mid', [45, -5, 5], [75, 5, 9], [face('p1', [50, 5, 7], [0, 1, 0], 50), face('p2', [68, 0, 5], [0, 0, -1], 50)])];
    ps.find((p) => p.id === 'fore')!.features.features.push(face('p9', [50, 5, 7], [0, -1, 0], 50));
    ps.find((p) => p.id === 'arm')!.features.box.max[0] = 75;
    return { at: tableOf(ps), layout: layoutOf(ps) };
  };
  it('去掉外面的关节、反过来先设里面，夹在中间那块都还是说不准', () => {
    const { at, layout } = between();
    const [h1, s1] = [{ instance: 'arm', feature: 'h1' }, { instance: 'fore', feature: 's1' }];
    const o1 = addJoint(at, EMPTY, layout, h1)!.own;
    expect(o1.lost).toEqual(['bead']);
    const o2 = addJoint(at, o1, layout, s1)!.own;
    expect(o2.lost).toEqual(['bead', 'mid']);
    expect(dropJoint(o2, 'j1').lost).toEqual(['bead', 'mid']);
    // 去掉里面的，它又只能跟大臂了；两个都去掉，没什么可问的
    expect(dropJoint(o2, 'j2').lost).toEqual(['bead']);
    expect(dropJoint(dropJoint(o2, 'j2'), 'j1').lost).toEqual([]);
    expect(addJoint(at, addJoint(at, EMPTY, layout, s1)!.own, layout, h1)!.own.lost).toContain('mid');
  });
  it('装在上面的那个件拿走了，换成同一节里还在的；转轴件拿走了，跟着它的都说不准', () => {
    const own: Own = { ...both(), lost: [], motion };
    const on = { ...own, joints: own.joints.map((j) => (j.id === 'j2' ? { ...j, base: 'cover' } : j)) };
    const gone = (id: string) => tableOf(arm().filter((p) => p.id !== id));
    const asked = askMove(gone('cover'), on, parts, {})!.table.joints as { id: string; base: string; moves: string[] }[];
    expect(asked.find((j) => j.id === 'j2')).toMatchObject({ base: 'arm', moves: ['fore'] });
    expect(unsure(gone('arm'), on)).toEqual(['cover', 'screw', 'pad']);
    expect(askMove(gone('arm'), on, parts, {})).toBeNull();
  });
  it('设完关节才放上来的也要问', () => {
    const own: Own = { ...both(), lost: [], motion };
    const more = tableOf([...arm(), part('new', [0, 0, 50], [5, 5, 55], [])]);
    expect(unsure(more, own)).toEqual(['new']);
    expect(askMove(more, own, parts, {})).toBeNull();
    expect(unsure(more, assign(own, 'new', 'j2'))).toEqual([]);
    expect(unsure(more, EMPTY)).toEqual([]);
  });
  it('后来放上来的件，再设一个别处的关节，还是要问', () => {
    const more = [...arm(), part('new', [0, 0, 50], [5, 5, 55], [])];
    const o2 = addJoint(tableOf(more), { ...add(EMPTY, 'arm', 'h1').own, lost: [] }, layoutOf(more), { instance: 'fore', feature: 's1' })!.own;
    expect(unsure(tableOf(more), o2)).toEqual(['new']);
  });
  it('去掉中间的关节，夹着的那块对外面那个关节还是说不准', () => {
    // 小臂头上再挂一只手；mid 同时贴着大臂、小臂、手，三处一样大
    const ps = [...arm(),
      part('hand', [80, -5, 10], [120, 5, 15], [round('s1', 'shaft', 3.9, [85, 0, 5], [85, 0, 10]), face('p5', [100, 5, 12], [0, -1, 0], 50)]),
      part('mid', [45, 0, 5], [120, 20, 15], [face('p1', [66, 5, 5], [0, 1, 0], 50), face('p2', [66, 0, 5], [0, 0, -1], 50), face('p3', [100, 5, 12], [0, 1, 0], 50)])];
    ps.find((p) => p.id === 'fore')!.features.features.push(round('h2', 'hole', 4, [85, 0, 5], [85, 0, 10]), face('p9', [66, 5, 7], [0, -1, 0], 50));
    ps.find((p) => p.id === 'arm')!.features.box.max = [125, 20, 5];
    const at = tableOf(ps), layout = layoutOf(ps);
    const set = (...on: [string, string][]) => on.reduce((o, [instance, feature]) => addJoint(at, o, layout, { instance, feature })!.own, EMPTY);
    expect(set(['arm', 'h1'], ['hand', 's1']).lost).toContain('mid');
    const all = set(['arm', 'h1'], ['hand', 's1'], ['fore', 's1']);
    expect(dropJoint(all, all.joints.find((j) => j.on.instance === 'fore')!.id).lost).toContain('mid');
  });
  it('人说过不动的，再设关节也不动；只留一个的时候，不替人说别的不动', () => {
    const own = follow(add(EMPTY, 'arm', 'h1').own, 'j1', 'pad', false);
    const more = add(own, 'fore', 's1').own;
    expect([more.fixed, more.joints.some((j) => j.moves.includes('pad'))]).toEqual([['pad'], false]);
    const again = add(dropJoint(own, 'j1'), 'arm', 'h1').own;
    expect([again.fixed, of(again, 'j1').moves]).toEqual([['pad'], ['arm', 'cover', 'screw', 'fore']]);
    const one = alone(add(EMPTY, 'arm', 'h1').own, 'j1');
    expect([one.fixed, one.lost]).toEqual([[], ['bead', 'cover', 'screw', 'pad', 'fore']]);
  });
  it('这根轴线上没有别的件，不知道装在哪，设不了', () => {
    expect(addJoint(t(), EMPTY, layoutOf(arm()), { instance: 'pad', feature: 'p1' })).toBeNull();
    const lone = arm().map((p) => (p.id === 'pad' ? part('pad', [12, -4, 7], [28, 4, 8], [round('h9', 'hole', 3, [14, 0, 7], [14, 0, 8]), face('p1', [20, 0, 7], [0, 0, -1], 100)]) : p));
    expect(addJoint(tableOf(lone), EMPTY, layoutOf(lone), { instance: 'pad', feature: 'h9' })).toBeNull();
  });
});

describe('转轴件不离开自己的关节', () => {
  it('在肘那里点了大臂上的孔：换成小臂转，大臂还套在肩上', () => {
    const { own, id } = add(add(EMPTY, 'arm', 'h1').own, 'arm', 'h3');
    expect(of(own, id)).toMatchObject({ on: { instance: 'fore', feature: 's1' }, base: 'arm', moves: ['fore'] });
    const js = jointsOf(t(), own);
    expect(placed(posesOf(js, anglesOf(js, { [id]: 20 }))('arm'), [0, 0, 0])).toEqual([0, 0, 0]);
  });
  it('肘上另穿一根销：点大臂上的孔分不清是哪边转，要人直接点小臂', () => {
    const ps = arm().flatMap((p) => (p.id === 'fore' ? [part('pin', [48, -2, -1], [52, 2, 11], [round('s1', 'shaft', 3.9, [50, 0, 0], [50, 0, 10])]), part('fore', [45, -5, 5], [90, 5, 10], [round('h1', 'hole', 4, [50, 0, 5], [50, 0, 10])])] : [p]));
    const [at, layout] = [tableOf(ps), layoutOf(ps)];
    const o1 = addJoint(at, EMPTY, layout, { instance: 'arm', feature: 'h1' })!.own;
    expect(addJoint(at, o1, layout, { instance: 'arm', feature: 'h3' })).toBeNull();
    expect(addJoint(at, o1, layout, { instance: 'fore', feature: 'h1' })!.own.joints[1].moves).toContain('fore');
  });
  it('改跟着谁转，拿不走别的关节的', () => {
    const o = add(add(EMPTY, 'arm', 'h1').own, 'fore', 's1').own;
    const own = { ...o, joints: o.joints.map((j) => (j.id === 'j2' ? { ...j, base: 'cover' } : j)) };
    expect(follow(own, 'j2', 'arm', true)).toBe(own);
    expect(assign(own, 'arm', null)).toBe(own);
  });
  it('随便怎么设怎么改：转轴件在自己这一节里，一个件只在一节里，不绕圈', () => {
    let seed = 7;
    const any = <T,>(list: T[]) => list[(seed = (seed * 48271) % 2147483647) % list.length];
    const layout = layoutOf(arm());
    const spots = pivotsOf(t(), arm().map((p) => p.id));
    for (let run = 0; run < 300; run++) {
      let own = EMPTY;
      for (let n = 0; n < 8; n++) {
        const part = any(arm()).id;
        const id = own.joints.length ? any(own.joints).id : null;
        const what = id ? any(['add', 'add', 'follow', 'leave', 'assign', 'alone', 'drop']) : 'add';
        if (what === 'add') {
          const at = any(spots);
          own = addJoint(t(), own, layout, { instance: at.instance, feature: at.feature.id })?.own ?? own;
        } else if (what === 'follow' || what === 'leave') own = follow(own, id!, part, what === 'follow');
        else if (what === 'assign') own = assign(own, part, any([id, null]));
        else own = (what === 'alone' ? alone : dropJoint)(own, id!);
        const moves = own.joints.flatMap((j) => j.moves);
        expect(new Set(moves).size).toBe(moves.length);
        expect(own.fixed.filter((p) => moves.includes(p))).toEqual([]);
        for (const j of own.joints) {
          expect(j.moves).toContain(j.on.instance);
          const way = [j.id];
          for (let up = own.joints.find((x) => x.moves.includes(j.base)); up; up = own.joints.find((x) => x.moves.includes(up!.base))) {
            expect(way).not.toContain(up.id);
            way.push(up.id);
          }
        }
      }
    }
  });
});

describe('交给引擎的', () => {
  const ready = () => {
    const own = editJoint(add(EMPTY, 'arm', 'h1').own, 'j1', { label: '肩', limits: [-90, 45] });
    return { ...own, lost: [], fixed: ['bead'], motion: { ...EMPTY.motion, rows: [{ to: { j1: 30, 没有的: 3 }, seconds: 2 }] } };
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

describe('跟着别的关节转的', () => {
  const two = () => add(add(EMPTY, 'arm', 'h1').own, 'fore', 's1').own;
  it('装在领头带着的件上，先猜 −1；写进交出去的台面，「猜」不给引擎', () => {
    const own = followJoint(t(), two(), 'j2', 'j1');
    const [a, b] = jointsOf(t(), own);
    const same = a.axis.dir.reduce((n, v, i) => n + v * b.axis.dir[i], 0) > 0;
    expect(of(own, 'j2')).toMatchObject({ follows: { joint: 'j1', ratio: same ? -1 : 1 }, from: { follows: 'guess' } });
    expect(b.follows).toEqual(of(own, 'j2').follows);
    expect(b.from).toEqual({ axis: 'person', moves: 'guess' });
    // 朝向没歪：两个角度加起来是零
    const at = anglesOf([a, b], { j1: 30 });
    expect(at.j1 * (same ? 1 : -1) + at.j2).toBeCloseTo(0);
  });
  it('动作和姿势里单独写它的去掉；只写了它的那行变成不动', () => {
    const own = followJoint(t(), { ...two(), poses: { 举: { j1: 5, j2: 9 } }, motion: { ...EMPTY.motion, start: { j2: 3 }, rows: [{ to: { j1: 1, j2: 2 } }, { to: { j2: 4 } }, { to: '举' }] } }, 'j2', 'j1');
    expect(own.poses).toEqual({ 举: { j1: 5 } });
    expect(own.motion).toMatchObject({ start: {}, rows: [{ to: { j1: 1 } }, { to: {} }, { to: '举' }] });
  });
  it('不能跟着一个也在跟着别人的；已经有人跟着的，自己得转', () => {
    const own = followJoint(t(), two(), 'j2', 'j1');
    expect(leadsOf(own, 'j1')).toEqual([]);
    expect(followJoint(t(), own, 'j1', 'j2')).toBe(own);
    expect(followJoint(t(), own, 'j2', 'j2')).toBe(own);
    expect(leadsOf(own, 'j2').map((j) => j.id)).toEqual(['j1']);
  });
  it('舵机和照舵机填的行程没了，人写的留着；改回自己转，就没有跟着谁', () => {
    const servos = { s: { travel_deg: { value: 180 } } } as any;
    const own = withServo(two(), 'j2', 's', servos);
    const now = of(followJoint(t(), own, 'j2', 'j1'), 'j2');
    expect(now.servo).toBeUndefined();
    expect(now.limits).toEqual([null, null]);
    const mine = editJoint(two(), 'j2', { limits: [-10, 10], from: { axis: 'person', moves: 'guess', limits: 'person' } });
    expect(of(followJoint(t(), mine, 'j2', 'j1'), 'j2')).toMatchObject({ limits: [-10, 10], from: { limits: 'person' } });
    const back = of(followJoint(t(), followJoint(t(), two(), 'j2', 'j1'), 'j2', null), 'j2');
    expect(back.follows).toBeUndefined();
    expect(back.from).toEqual({ axis: 'person', moves: 'guess' });
  });
  it('设成跟着转、去掉关节：只写了它的那行还在，时间一样长；按转多快写的改成几秒', () => {
    const rows: Own['motion']['rows'] = [{ to: { j2: 30 }, seconds: 5, hold: 2 }, { to: { j1: 60 }, seconds: 3 }, { to: { j2: 0, j1: 50 }, speed: 10 }, { to: { j1: 0 }, speed: 10 }];
    const own = { ...two(), motion: { ...EMPTY.motion, rows } };
    const now = [{ to: {}, seconds: 5, hold: 2 }, { to: { j1: 60 }, seconds: 3 }, { to: { j1: 50 }, seconds: 3 }, { to: { j1: 0 }, speed: 10 }];
    expect(followJoint(t(), own, 'j2', 'j1').motion.rows).toEqual(now);
    expect(dropJoint(own, 'j2').motion.rows).toEqual(now);
    expect(dropJoint(dropJoint(own, 'j2'), 'j1').motion.rows).toEqual([]);
  });
  it('转多少看过以后，件翻了面：又算没看过；翻回来还算', () => {
    const own = ratioTo(t(), followJoint(t(), two(), 'j2', 'j1'), 'j2', 1);
    const j = of(own, 'j2');
    expect(turnGuessed(t(), own, j)).toBe(false);
    expect(turnGuessed(t(), followJoint(t(), two(), 'j2', 'j1'), of(followJoint(t(), two(), 'j2', 'j1'), 'j2'))).toBe(true);
    const flip = (id: string) => ({ ...t(), pieces: t().pieces.map((p) => (p.id === id ? { ...p, pose: [1, 0, 0, 0, 0, -1, 0, 0, 0, 0, -1, 0] as typeof p.pose } : p)) });
    const [mine, lead] = [j.on.instance, of(own, 'j1').on.instance];
    expect(turnGuessed(flip(mine), own, j)).toBe(true);
    expect(turnGuessed(flip(lead), own, j)).toBe(true);
    expect(turnGuessed(t(), own, { ...j, follows: { joint: 'j1', ratio: 1 } })).toBe(true);
    // 两根轴垂直的（伞齿轮），翻面前后夹角都是 90°，也要认得出来
    const across = { ...own, joints: own.joints.map((x) => (x.id === 'j2' ? { ...x, on: { instance: mine, axis: { point: [0, 0, 0] as [number, number, number], dir: [0, 1, 0] as [number, number, number] } } } : x)) };
    const seen = ratioTo(t(), across, 'j2', 1);
    expect(turnGuessed(t(), seen, of(seen, 'j2'))).toBe(false);
    expect(turnGuessed(flip(mine), seen, of(seen, 'j2'))).toBe(true);
  });
  it('没说转多少：不交给引擎；它那几个件跟谁走是知道的，不算说不准', () => {
    const own = followJoint(t(), two(), 'j2', 'j1');
    const blank = { ...own, joints: own.joints.map((j) => (j.follows ? { ...j, follows: { ...j.follows, ratio: null } } : j)) };
    expect(jointsOf(t(), blank).map((j) => j.id)).toEqual(['j1']);
    expect(unset(t(), blank).map((j) => j.id)).toEqual(['j2']);
    expect(unsure(t(), blank)).toEqual(unsure(t(), own));
    const asked = (o: typeof own) => askMove(t(), { ...o, lost: [], motion: { ...o.motion, rows: [{ to: { j1: 5 }, seconds: 1 }] } }, t().pieces.map((p) => ({ id: p.id, name: p.id, kind: 'printed' })), {});
    expect(asked(own)).not.toBeNull();
    expect(asked(blank)).toBeNull();
  });
  it('对着咬的齿轮反着转：包里写了齿数就按齿数，没写就是 −1；轴不平行的不猜', () => {
    const ps = [
      part('plate', [-20, -20, -5], [60, 20, 0], [round('s1', 'shaft', 4, [0, 0, -5], [0, 0, 10]), round('s2', 'shaft', 4, [30, 0, -5], [30, 0, 10]), round('s3', 'shaft', 4, [50, 0, 5], [60, 0, 5])]),
      part('g1', [-10, -10, 1], [10, 10, 5], [round('h1', 'hole', 4.2, [0, 0, 1], [0, 0, 5])]),
      part('g2', [12, -18, 1], [48, 18, 5], [round('h1', 'hole', 4.2, [30, 0, 1], [30, 0, 5])]),
      part('g3', [50, -10, -5], [58, 10, 15], [round('h1', 'hole', 4.2, [51, 0, 5], [58, 0, 5])]),
    ];
    const at = tableOf(ps);
    const own = ['g1', 'g2', 'g3'].reduce((o, id) => addJoint(at, o, layoutOf(ps), { instance: id, feature: 'h1' })!.own, EMPTY);
    const ratio = (table: typeof at, id: string, gear?: () => boolean) => of(followJoint(table, own, id, 'j1', gear), id).follows!.ratio;
    expect(ratio(at, 'j2')).toBe(1);
    expect(ratio(at, 'j2', () => true)).toBe(-1);
    expect(ratio({ ...at, book: { name: '', gears: [{ a: { part: 'g1', teeth: 12 }, b: { part: 'g2', teeth: 24 } }] } }, 'j2')).toBe(-0.5);
    expect(ratio(at, 'j3')).toBeNull();
  });
  it('比例人改了就不是猜的；0、不是数、大得没谱的不收', () => {
    const own = followJoint(t(), two(), 'j2', 'j1');
    expect(of(ratioTo(t(), own, 'j2', -2.5), 'j2')).toMatchObject({ follows: { ratio: -2.5 }, from: { follows: 'person' } });
    for (const bad of [0, NaN, Infinity, 101]) expect(ratioTo(t(), own, 'j2', bad)).toBe(own);
  });
});
it('手上拿的、朝上、电压、线照着交；拿着的件挪开了，拿的地方跟着走；线只留长短', () => {
  const load = { grams: 100, on: 'arm', at: [1, 2, 3] as [number, number, number] };
  const book = { name: 'x', up: [0, 0, 1] as [number, number, number], volts: 6, wires: [{ id: 'w', length: 300, points: [{ on: 'arm', at: [0, 0, 0] as [number, number, number] }] }] };
  const own: Own = { ...add(EMPTY, 'arm', 'h1').own, lost: [], motion: { ...EMPTY.motion, load, rows: [{ to: { j1: 20 } }] } };
  const at = { ...t(), book };
  const asked = askMove(at, own, parts, {})!;
  expect(asked.table).toMatchObject({ up: [0, 0, 1], volts: 6, wires: book.wires });
  expect(asked.motion.load).toEqual(load);
  const off = { ...at, pieces: at.pieces.map((p) => (p.id === 'arm' ? { ...p, pose: moved(p.pose, [0, 0, 3]) } : p)) };
  const less = askMove(off, own, parts, {})!;
  expect(less.motion.load!.at).toEqual([1, 2, 6]);
  expect(less.table.wires).toEqual([{ id: 'w', length: 300 }]);
});
