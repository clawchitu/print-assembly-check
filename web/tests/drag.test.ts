// 拖、吸、松、记，都用真零件和一个假的平行镜头走一遍，不开画面。
import { describe, expect, it } from 'vitest';
import parts from '../public/parts/walle_step14.json';
import type { Features, Plane } from '../src/assemble/features';
import { EYE, firstTry, onScreenBox, spread } from '../src/assemble/layout';
import { find } from '../src/assemble/mate';
import { type Cam, type Drag, depthNow, dragTo, grab, pivotOf, pull, rank, second, setDepth, slideBy, snapTo, targetsFor, turnBy, waysOf } from '../src/assemble/near';
import { add, dot, moved, placed, spun, sub, turned, unit } from '../src/assemble/pose';
import { type Table, commit, groupOf, letGo, openCount, pieceOf, record, redo, snapMore, start, tableOf, undo } from '../src/assemble/table';
import type { Vec3 } from '../src/model/types';

const MM = 0.2;
const cam: Cam = {
  project: (p) => ({ x: 700 + dot(p, EYE.RIGHT) / MM, y: 450 - dot(p, EYE.UP) / MM }),
  span: (dx, dy) => add(add([0, 0, 0], EYE.RIGHT, dx * MM), EYE.UP, -dy * MM),
  toward: EYE.NEAR,
};
const list = parts.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, features: p.features as unknown as Features }));
const id = (name: string) => list.find((p) => p.name.includes(name))!.id;
const [PALM, PIN, LINK] = [id('手掌'), id('左 A 销'), id('左内连杆')];
const table = (): Table => tableOf(spread(list, PIN));
const take = (t: Table, who: string, allowed: string[] = [], hidden: Parameters<typeof targetsFor>[2] = (at, out) => dot(out, EYE.NEAR) < 0 || under(at)): Drag =>
  grab(t, who, groupOf(t, who), targetsFor(pieceOf(t, who), t.pieces.filter((p) => p.id !== who), hidden), allowed);
/** 护板底下的孔口，镜头看不见（真页面里是量出来的） */
const under = (at: Vec3) => Math.abs(at[0]) < 19 && at[1] > 10 && at[2] < 22;
const hole = (t: Table, h: string, who = PALM) => find(t.pieces, { instance: who, feature: h }) as any;
/** 把 who 的 s 那根轴的尖拖到 to 这一点（画面上），一次走 8 像素；返回最后的样子 */
function pullTo(t: Table, d: Drag, from: Vec3, to: Vec3, extra = { x: 0, y: 0 }, alt = false) {
  const [a, b] = [cam.project(from), cam.project(to)];
  const [dx, dy] = [b.x - a.x + extra.x, b.y - a.y + extra.y];
  const n = Math.ceil(Math.hypot(dx, dy) / 8);
  let now = t;
  for (let i = 1; i <= n; i++) now = dragTo(d, (dx * i) / n, (dy * i) / n, alt, cam);
  return { now, dx, dy };
}
const tipOf = (t: Table) => placed(pieceOf(t, PIN).pose, (find(list.map((p) => ({ ...p, pose: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0] as const })), { instance: PIN, feature: 's1' }) as any).ends[1].mouth);
const pinned = () => {
  const t = table();
  return pullTo(t, take(t, PIN), tipOf(t), hole(t, 'h2').ends[0].mouth).now;
};

describe('零件排开', () => {
  it('最大的在原处当底座，画面上谁也不压着谁', () => {
    const all = table().pieces.map(onScreenBox);
    all.forEach((a, i) => all.slice(i + 1).forEach((b) => expect(Math.abs(a.x - b.x) >= (a.w + b.w) / 2 || Math.abs(a.y - b.y) >= (a.h + b.h) / 2).toBe(true)));
    expect(pieceOf(table(), PALM).pose[3]).toBeCloseTo(0);
  });
  it('先试的是吸上以后最不用操心的件：销', () => {
    expect(firstTry(list)).toEqual({ id: PIN, base: PALM });
    expect(firstTry(list.filter((p) => p.id === PALM || p.id === LINK))).toBeNull();
  });
});

describe('拖销进孔', () => {
  it('一次拖动就吸上：轴线和孔、停在孔口时的位置，差都不超过 1e-6 mm，没定的只有插多深', () => {
    const t = pinned();
    expect(t.held).toMatchObject({ id: PIN, mates: [{ kind: 'coaxial', mine: 's1', to: { instance: PALM, feature: 'h2' }, flip: false }], picked: false });
    const to = hole(t, 'h2').ends[0].mouth;
    // 吸上以后鼠标还往下走了一点，只看横着差多少；退回孔口再看全部
    for (const i of [0, 1]) expect(Math.abs(tipOf(t)[i] - to[i])).toBeLessThan(1e-6);
    tipOf(setDepth(t, 0)).forEach((x, i) => expect(Math.abs(x - to[i])).toBeLessThan(1e-6));
    expect(openCount(t.held!)).toBe(1);
  });
  it('不松手接着往下送，深度跟着鼠标，靠近刻度粘住；拉开 36 像素才松', () => {
    const t = table();
    const d = take(t, PIN);
    const { dx, dy } = pullTo(t, d, tipOf(t), hole(t, 'h2').ends[0].mouth);
    const snapped = d.from;
    const perMm = 1 / MM * Math.hypot(EYE.UP[2]);
    const down = (mm: number, aside = 0) => dragTo(d, snapped.x + aside, snapped.y + mm * perMm, false, cam);
    expect(depthNow(down(5))!.now).toBeCloseTo(5, 6);
    expect(depthNow(down(11.2))!.now).toBeCloseTo(12, 9);
    expect(down(5, d.off - 34).held).not.toBeNull();
    // 再过去就是旁边那个孔，可以吸到它上，但不能还赖在这个孔里
    expect(down(5, d.off - 40).held?.mates[0].to.feature).not.toBe('h2');
    expect(dx + dy).not.toBeNaN();
  });
  it('按住 Alt 不吸；没吸上松手，留在松手的地方，不算一步', () => {
    const t = table();
    const { now } = pullTo(t, take(t, PIN), tipOf(t), hole(t, 'h2').ends[0].mouth, undefined, true);
    expect(now.held).toBeNull();
    expect(now.steps).toHaveLength(0);
    expect(pieceOf(now, PIN).pose).not.toEqual(pieceOf(t, PIN).pose);
  });
  it('认不准的孔：拖到跟前也不吸；人指名以后才吸，并记着是人选的', () => {
    const t = table();
    // 只留这一个认不准的孔，免得吸到旁边去
    const sure = (allowed: string[]) => {
      const d = take(t, PIN, allowed, () => false);
      d.targets = d.targets.filter((x) => x.instance === PALM && x.feature.id === 'h1');
      expect(d.targets.length).toBeGreaterThan(0);
      return { d, now: pullTo(t, d, tipOf(t), hole(t, 'h1').ends[0].mouth).now };
    };
    const no = sure([]);
    expect(no.d.near[0].d).toBeLessThan(1);
    expect(pull(no.d.near)).toBeNull();
    expect(no.now.held).toBeNull();
    const yes = sure([no.d.targets[0].key]).now;
    expect(yes.held).toMatchObject({ picked: true, mates: [{ to: { feature: 'h1' } }] });
    expect(record(yes).steps[0].picked).toBe(true);
  });
  it('粗的轴不亮细的孔：差 0.5 mm 以上不算候选', () => {
    const t = table();
    for (const x of take(t, id('夹爪舵机')).targets) if (x.feature.kind === 'hole') expect(x.feature.drawn_diameter).toBeGreaterThan(3.45);
  });
  it('拖着手掌去套销也行', () => {
    const t = table();
    const { now } = pullTo(t, take(t, PALM), hole(t, 'h2').ends[0].mouth, tipOf(t));
    expect(now.held?.id).toBe(PALM);
    const [h, p] = [hole(now, 'h2'), tipOf(now)];
    // 吸的是手掌上哪个 Ø2 的孔不要紧，轴线重合就对
    const m = find(now.pieces, { instance: PALM, feature: now.held!.mates[0].mine }) as any;
    const off = sub(p, m.axis.point);
    expect(Math.hypot(...sub(off, m.axis.dir.map((x: number) => x * dot(off, m.axis.dir)) as Vec3))).toBeLessThan(1e-6);
    expect(h).toBeTruthy();
    // 吸上以后鼠标往哪走，手掌就往哪走
    const d = take(now, PALM);
    const a = depthNow(now)!;
    const [p0, p1] = [cam.project(a.mouth), cam.project(add(a.mouth, a.inward, -8))];
    const [dx, dy] = [p1.x - p0.x, p1.y - p0.y];
    const deeper = dragTo(d, dx, dy, false, cam);
    const [was, is] = [now, deeper].map((x) => cam.project(pieceOf(x, PALM).pose.filter((_, i) => i % 4 === 3) as Vec3));
    expect((is.x - was.x) * dx + (is.y - was.y) * dy).toBeGreaterThan(0);
    expect(depthNow(deeper)!.now).toBeGreaterThan(a.now + 1);
  });
});

it('自己这边的轴认不准：拖到跟前也不自动吸', () => {
  const doubt = { certain: false, doubts: [{ code: 'several_solids', text: '文件里不止一个实体' }] };
  const base = table();
  const t = { ...base, pieces: base.pieces.map((p) => (p.id === PIN ? { ...p, features: { ...p.features, features: p.features.features.map((f) => (f.kind === 'shaft' ? { ...f, ...doubt } : f)) } as Features } : p)) };
  const d = take(t, PIN);
  const { now } = pullTo(t, d, tipOf(t), hole(t, 'h2').ends[0].mouth);
  expect(now.held).toBeNull();
  // 照样指给人看能对哪里
  expect(d.near[0]).toMatchObject({ sure: false, target: { instance: PALM } });
});

describe('侧面也贴上以后，只剩顺着一条线能挪', () => {
  const at = (t: Table, who: string, f: string) => find(t.pieces, { instance: who, feature: f }) as Plane;
  const gap = (t: Table, mine: string, to: string) => Math.abs(dot(sub(at(t, PALM, to).point, at(t, LINK, mine).point), unit(at(t, PALM, to).normal)));
  const two = () => {
    const t = table();
    const flat = snapTo(t, LINK, pieceOf(t, LINK).features.features.find((f) => f.id === 'p1')!, { instance: PALM, feature: at(t, PALM, 'p8'), side: 0 }, false);
    const side = snapMore(flat, 'p3', { instance: PALM, feature: 'p1' })!;
    expect(gap(side, 'p3', 'p1')).toBeLessThan(1e-6);
    // 面对着面，不是背靠背
    expect(dot(unit(at(side, LINK, 'p3').normal), unit(at(side, PALM, 'p1').normal))).toBeCloseTo(-1, 9);
    return side;
  };
  it('再对一个孔：对不上就不动，不把侧面挪开', () => {
    expect(snapMore(two(), 'h1', { instance: PALM, feature: 'h2' })).toBeNull();
  });
  it('拖它、按键挪它：真挪了，侧面还贴着', () => {
    const t = two();
    for (const now of [dragTo(take(t, LINK), 40, 25, false, cam), slideBy(t, [5, 5, 0])]) {
      expect(pieceOf(now, LINK).pose).not.toEqual(pieceOf(t, LINK).pose);
      expect([gap(now, 'p3', 'p1'), gap(now, 'p1', 'p8')].every((x) => x < 1e-6)).toBe(true);
    }
  });
});

describe('拖着吸上那一刻', () => {
  const only = (t: Table, who: string, key: string) => {
    const d = take(t, who);
    d.targets = d.targets.filter((x) => x.key === key);
    return d;
  };
  const face = (t: Table) => (find(t.pieces, { instance: LINK, feature: 'p1' }) as Plane).point;
  it('贴面：两个面的中间对着，不隔着老远', () => {
    const t = table();
    const d = only(t, LINK, `${PALM}|p8|0`);
    const [a, b] = [cam.project(face(t)), cam.project(d.targets[0].at)];
    const now = dragTo(d, b.x - a.x, b.y - a.y, false, cam);
    expect(now.held!.mates[0]).toMatchObject({ mine: 'p1', to: { instance: PALM, feature: 'p8' } });
    expect(Math.hypot(...sub(face(now), d.targets[0].at))).toBeLessThan(1e-6);
  });
  it('进孔：偏 10 像素吸上，往两边都是离轴线 36 像素才松', () => {
    const t = table();
    for (const side of [1, -1]) {
      const d = only(t, PIN, `${PALM}|h2|0`);
      const [a, b] = [cam.project(tipOf(t)), cam.project(hole(t, 'h2').ends[0].mouth)];
      const at = (x: number) => dragTo(d, b.x - a.x + x, b.y - a.y, false, cam).held;
      expect(at(10)).not.toBeNull();
      expect(Math.abs(d.off)).toBeCloseTo(10, 6);
      expect(at(35 * side)).not.toBeNull();
      expect(at(37 * side)).toBeNull();
    }
  });
  it('从面上路过：离面的中间 36 像素就松，不会又吸回去', () => {
    const t = table();
    const d = only(t, LINK, `${PALM}|p8|0`);
    const [a, b] = [cam.project(face(t)), cam.project(d.targets[0].at)];
    const held = [-40, -30, -20, -10, 0, 10, 20, 30, 35, 37, 40, 44, 50, 60].map((x) => !!dragTo(d, b.x - a.x + x, b.y - a.y, false, cam).held);
    expect(held.lastIndexOf(true)).toBe(8);
    expect(held.slice(held.indexOf(true), 9).every(Boolean)).toBe(true);
  });
  it('拖带孔的件去套销：不为了套朝上的那一头翻个底朝天', () => {
    const t = table();
    const d = only(t, PALM, `${PIN}|s1|0`);
    d.targets.push(...take(t, PALM).targets.filter((x) => x.instance === PIN && x.key !== d.targets[0]?.key));
    const { now } = pullTo(t, d, hole(t, 'h3').ends[0].mouth, tipOf(t));
    expect(now.held!.id).toBe(PALM);
    expect(turned(pieceOf(now, PALM).pose, [0, 0, 1])[2]).toBeCloseTo(1, 9);
  });
});

describe('吸上以后', () => {
  it('松开：回到拖它以前的地方；撤销、重做', () => {
    const t = table();
    const h = commit(start(t), pinned());
    expect(pieceOf(letGo(h.now), PIN).pose).toEqual(pieceOf(t, PIN).pose);
    expect(undo(h).now).toBe(t);
    expect(redo(undo(h)).now).toBe(h.now);
    expect(undo(undo(h)).now).toBe(t);
    expect(commit(undo(h), t).next).toHaveLength(1);
  });
  it('记成一步：没定的那几样写成人摆的，不悄悄当成定了；两个件从此一起挪', () => {
    const t = record(setDepth(pinned(), 7.3));
    expect(t.held).toBeNull();
    expect(t.steps[0]).toMatchObject({ n: 1, id: PIN, open: [{ kind: 'slide', settled_by: 'person' }, { kind: 'turn', settled_by: 'same_shape' }, { kind: 'flip', settled_by: 'same_shape' }] });
    expect(groupOf(t, PALM).sort()).toEqual([PALM, PIN].sort());
    const [was, now] = [t, dragTo(take(t, PALM), 50, -30, false, cam)];
    const gap = (x: Table) => sub(tipOf(x), hole(x, 'h2').ends[0].mouth);
    gap(now).forEach((x, i) => expect(x).toBeCloseTo(gap(was)[i], 9));
    expect(now.held).toBeNull();
  });
  it('盲孔、台肩：不能比到底更深；通孔可以穿过去', () => {
    const t = pinned();
    expect(depthNow(setDepth(t, 99))!.now).toBeCloseTo(depthNow(t)!.max, 9);
    expect(depthNow(setDepth(t, -3))!.now).toBeCloseTo(0, 9);
    const horn = id('夹爪舵盘');
    const servo = id('夹爪舵机');
    const f = hole(t, 's1', servo);
    const on = snapTo(table(), horn, list.find((p) => p.id === horn)!.features.features.find((x) => x.id === 'h6')!, { instance: servo, feature: f, side: 1 }, false);
    const deep = depthNow(on)!;
    expect(deep.stops.some((s) => s.kind === 'tip_at_bottom' || s.kind === 'shoulder')).toBe(true);
    const hard = deep.stops.filter((s) => s.kind === 'tip_at_bottom' || s.kind === 'shoulder').map((s) => s.depth);
    expect(depthNow(setDepth(on, 99))!.now).toBeCloseTo(Math.min(...hard), 9);
  });
  it('螺丝只有尖那头先进；销两头都行，孔两头都通时能从另一头进', () => {
    const f = (who: string, x: string) => list.find((p) => p.id === id(who))!.features.features.find((q) => q.id === x) as any;
    expect(waysOf(f('舵盘中心', 's2'), f('手掌', 'h3'))).toHaveLength(1);
    expect(waysOf(f('左 A 销', 's1'), f('手掌', 'h3'))).toHaveLength(2);
    expect(waysOf(f('左 A 销', 's1'), f('左内连杆', 'h1'))).toHaveLength(4);
  });
  it('面贴面：在面上挪、绕着转都不离开那个面；再对上一个孔，挪就定了，只剩绕孔转', () => {
    const t = table();
    const link = list.find((p) => p.id === LINK)!.features.features;
    const under = link.filter((x: any) => x.kind === 'plane' && x.normal[2] < -0.99).sort((a: any, b: any) => b.area - a.area)[0];
    const top = pieceOf(t, PALM).features.features.filter((x: any) => x.kind === 'plane' && x.normal[2] > 0.99).sort((a: any, b: any) => b.area - a.area)[0] as any;
    let on = snapTo(t, LINK, under, { instance: PALM, feature: top, side: 0 }, false);
    expect(on.held!.open.map((o) => o.kind)).toEqual(['slide_on', 'turn']);
    const high = (x: Table) => (find(x.pieces, { instance: LINK, feature: under.id }) as any).point[2];
    expect(high(on)).toBeCloseTo(top.point[2], 9);
    // 真挨着，不是在同一个高度上隔着老远
    expect(Math.hypot(...sub((find(on.pieces, { instance: LINK, feature: under.id }) as any).point, top.point))).toBeLessThan(1e-6);
    on = turnBy(slideBy(on, [3, -4, 0]), 0.4);
    expect(high(on)).toBeCloseTo(top.point[2], 9);
    // 挪到离护板孔 1 毫米的地方，就对上了
    const miss = sub(hole(on, 'h2').axis.point, hole(on, 'h1', LINK).axis.point);
    const near = slideBy(on, [miss[0] + 1, miss[1], 0]);
    // 两边有一边认不准，就不自动对
    for (const [who, f] of [[LINK, 'h1'], [PALM, 'h2']]) {
      const unsure = { ...near, pieces: near.pieces.map((p) => (p.id === who ? { ...p, features: { ...p.features, features: p.features.features.map((x) => (x.id === f ? { ...x, certain: false } : x)) } as Features } : p)) };
      expect(second(unsure, cam)?.held!.mates[1]).not.toMatchObject({ mine: 'h1', to: { instance: PALM, feature: 'h2' } });
    }
    const got = second(near, cam)!;
    expect(got.held!.mates[1]).toMatchObject({ mine: 'h1', to: { instance: PALM, feature: 'h2' } });
    expect(got.held!.mates).toHaveLength(2);
    expect(got.held!.open.filter((o) => o.settled_by === null).map((o) => o.kind)).toEqual(['turn']);
    const apart = (x: Table) => sub(hole(x, 'h2').axis.point, hole(x, 'h1', LINK).axis.point);
    expect(Math.hypot(...(apart(got).slice(0, 2) as [number, number]))).toBeLessThan(1e-6);
    // 转的时候绕着孔，不是绕着面的中心
    const swung = turnBy(got, 1);
    expect(Math.hypot(...(apart(swung).slice(0, 2) as [number, number]))).toBeLessThan(1e-6);
    expect(pivotOf(swung)!.dir[2]).toBeCloseTo(-1);
  });
  it('螺丝头从大孔里穿得过去的，插得到装好的深度', () => {
    const [screw, link] = [id('舵盘中心'), id('右内连杆 v2')];
    const t = table();
    const s2 = pieceOf(t, screw).features.features.find((f) => f.id === 's2')!;
    const on = snapTo(t, screw, s2, { instance: link, feature: hole(t, 'h5', link), side: 0 }, false);
    expect(depthNow(setDepth(on, 8.4))!.now).toBeCloseTo(8.4, 9);
  });
  it('第二处对不上（方向不平行、早就定了）就不动', () => {
    const t = pinned();
    expect(snapMore(t, 's1', { instance: LINK, feature: 'h1' })).toBeNull();
  });
});

it('歪着的件拖过去也对正，转得最少', () => {
  const t0 = table();
  const p = pieceOf(t0, PIN);
  const t = { ...t0, pieces: t0.pieces.map((x) => (x.id === PIN ? { ...x, pose: spun(moved(p.pose, [0, 0, 0]), tipOf(t0), [1, 0, 0], 2.6) } : x)) };
  const { now } = pullTo(t, take(t, PIN), tipOf(t), hole(t, 'h2').ends[0].mouth);
  expect(now.held?.mates[0].to).toEqual({ instance: PALM, feature: 'h2' });
  const dir = turned(pieceOf(now, PIN).pose, [0, 0, -1]);
  // 倒着的就倒着进：两头一样，不用翻过来
  expect(Math.abs(dir[2])).toBeCloseTo(1, 9);
  expect(dir[2]).toBeGreaterThan(0);
  expect(rank(pieceOf(now, PIN), take(t, PIN).targets, cam)[0].target.feature.id).toBe('h2');
});

it('拖带通孔的件去套销：对着销露出来的那一头，就套在那一头，不跳到埋在手掌里的另一头', () => {
  const t = record(setDepth(pinned(), 7));
  const d = take(t, LINK, [], (_, out) => dot(out, EYE.NEAR) < 0);
  const top = d.targets.find((x) => x.key === `${PIN}|s1|0`)!;
  const { now } = pullTo(t, d, hole(t, 'h1', LINK).ends[1].mouth, top.at);
  expect(now.held!.mates[0].to).toEqual({ instance: PIN, feature: 's1' });
  const at = depthNow(setDepth(now, 0))!.mouth;
  expect(Math.hypot(...sub(at, top.at))).toBeLessThan(1e-6);
});
