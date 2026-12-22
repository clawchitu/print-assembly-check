// 动作写成字、表、文件，来回转不走样；写错了说是哪一行。
import { describe, expect, it } from 'vitest';
import sample from '../public/moves/walle_arm.json';
import { type Joint, type Motion, angleAt, legsOf, secondsOf } from '../src/move/motion';
import { ScriptError, fromFile, fromText, fromTimes, read, toFile, toText, toTimes } from '../src/move/script';

const joint = (id: string, label: string, more = {}): Joint => ({ id, label, axis: { point: [0, 0, 0], dir: [0, 0, 1] }, base: 'x', moves: [id], ...more });
const joints = [joint('j1', '肩'), joint('j2', '肘'), joint('j3', '到 顶'), joint('f', '左夹板', { follows: { joint: 'j2', ratio: -1 } })];
const poses = { 歇手: { j1: 70, j2: 20 }, 等一等: { j1: 5 } };
const known = { joints, poses };
const rows = (text: string) => fromText(text, known).rows;
const wrong = (f: () => unknown): [number, string] => {
  try {
    f();
  } catch (e) {
    if (e instanceof ScriptError) return [e.line, e.message];
    throw e;
  }
  throw new Error('没报错');
};

describe('几行字', () => {
  it('六个词，加上「用」和「从」', () => {
    expect(fromText('从 歇手\n肘 到 60\n肩 再转 20 同时 肘 再转 -10 用 3 秒\n等 0.5\n速度 30\n到 歇手', known)).toEqual({
      start: '歇手',
      rows: [{ to: { j2: 60 }, seconds: 2 }, { to: { j1: 90, j2: 50 }, seconds: 3, hold: 0.5 }, { to: '歇手', speed: 30 }],
    });
  });
  it('重复：每一遍的「再转」接着上一遍算，「等」各算各的', () => {
    expect(rows('重复 3 次\n  肩 再转 10\n  等 1\n肘 到 5')).toEqual([{ to: { j1: 10 }, seconds: 2, hold: 1 }, { to: { j1: 20 }, seconds: 2, hold: 1 }, { to: { j1: 30 }, seconds: 2, hold: 1 }, { to: { j2: 5 }, seconds: 2 }]);
  });
  it('全角的数、度、空行、注释都行；名字里有怪字的用「」', () => {
    expect(rows('\n肘　到　－１２．５度　# 往后\n「到 顶」 到 3\n到 「等一等」')).toEqual([{ to: { j2: -12.5 }, seconds: 2 }, { to: { j3: 3 }, seconds: 2 }, { to: '等一等', seconds: 2 }]);
  });
  it.each([
    ['肘 到 60\n腕 到 3', 2, '没有叫「腕」的关节。有：肩、肘、到 顶'],
    ['左夹板 到 3', 1, '「左夹板」跟着别的关节转，不能单独写'],
    ['到 躺下', 1, '没有叫「躺下」的姿势。有：歇手、等一等'],
    ['肘 往下', 1, '看不懂「肘 往下」。写成「肩 到 60」这样'],
    ['肘 到 1 同时 肘 到 2', 1, '「肘」写了两遍'],
    ['等 1', 1, '「等」前面还没有动作'],
    ['  肘 到 1', 1, '这一行往里缩了，可是上面没有「重复」'],
    ['重复 2 次\n肘 到 1', 1, '要重复的写在下面，每行往里空一格'],
    ['重复 99999999 次\n 肘 到 1', 1, '最多 2000 行，重复展开以后超了'],
    ['重复 2001 次\n 肘 到 1', 2, '最多 2000 行，重复展开以后超了'],
    ['肘 到 1\n从 歇手', 2, '「从」只能写在最前面，写一次'],
    ['速度 0', 1, '速度要比 0 大'],
    ['肘 到 1 用 0 秒', 1, '用的秒数至少 0.001'],
    ['肘 到 9999', 1, '「肘」要到 9999 度，最多 3600 度'],
    ['# 空的', 0, '一个动作都没有'],
  ])('写错了说哪一行：%s', (text, line, message) => {
    expect(wrong(() => fromText(text, known))).toEqual([line, message]);
  });
  it('两个关节同名，不替人猜是哪个', () => {
    expect(wrong(() => fromText('肘 到 1', { joints: [...joints, joint('j9', '肘')], poses }))[1]).toBe('有 2 个关节都叫「肘」，先改个名字');
  });
});

const all: [string, Motion, typeof known][] = [
  ...sample.motions.map((m, i): [string, Motion, typeof known] => [`样例 ${i + 1}`, m.motion as Motion, sample as unknown as typeof known]),
  ['都有的', { schema: 'pac.motion/1', name: 'x', start: { j1: -0.1, j3: 1e-7 }, rows: [{ to: { j2: 33.333333333333336 }, seconds: 1.5, hold: 0.25 }, { to: '等一等', speed: 12.5 }, { to: { j1: 1 }, speed: 12.5 }, { to: {}, seconds: 1 }, { to: { j3: 2 }, seconds: 0.001 }] }, known],
];
describe('来回转', () => {
  it.each(all)('%s：表写成字再读回来，一模一样', (_, { start, rows: r }, k) => {
    expect(fromText(toText({ start, rows: r }, k), k)).toEqual({ ...(start !== undefined && { start }), rows: r });
  });
  it.each(all)('%s：写成文件再读回来，一模一样', (_, m, k) => {
    expect(fromFile(JSON.stringify(m), k)).toEqual(m);
  });
  it.each(all)('%s：写成「时间, 角度」再读回来，每一刻走在同一处', (_, m, k) => {
    const back = fromTimes(toTimes(m, k), k);
    const [a, b] = [legsOf(k.joints, k.poses, m), legsOf(k.joints, k.poses, back)];
    expect(secondsOf(b)).toBeCloseTo(secondsOf(a), 5);
    for (let t = 0; t < secondsOf(a); t += secondsOf(a) / 37) for (const [id, v] of Object.entries(angleAt(a, t))) expect(angleAt(b, t)[id]).toBeCloseTo(v, 3);
  });
});

describe('「时间, 角度」和文件', () => {
  it('存成文件：姿势名换成角度，别处也读得了', () => {
    const m: Motion = { schema: 'pac.motion/1', name: '挥手', load: { grams: 100, on: 'palm', at: [1, 2, 3] }, start: '歇手', rows: [{ to: '等一等', seconds: 2 }, { to: { j2: 3 }, speed: 10, hold: 1 }] };
    expect(fromFile(toFile(m, known), { joints, poses: {} })).toEqual({ ...m, start: poses['歇手'], rows: [{ to: poses['等一等'], seconds: 2 }, m.rows[1]] });
  });
  it('从第一行的样子开始，每行用掉两个时刻的差', () => {
    expect(fromTimes('时间,肘\n1,0\n1.5,10\n3,-5', known)).toEqual({ start: { j2: 0 }, rows: [{ to: { j2: 10 }, seconds: 0.5 }, { to: { j2: -5 }, seconds: 1.5 }] });
  });
  it.each([
    ['时间,腕\n0,0\n1,1', 1, '没有叫「腕」的关节。有：肩、肘、到 顶'],
    ['时间,肘\n0,0\n0,1', 3, '时间要一行比一行大'],
    ['时间,肘\n0,0\n1,', 3, '有一格不是数'],
    ['时间,肘\n0,0\n1,1,2', 3, '要 2 个数，这里有 3 个'],
    ['时间,肘,肘\n0,0,0\n1,1,1', 1, '同一个关节写了两列'],
    ['时间,肘\n0,0', 0, '至少要一行名字、两行数：第一行写「时间, 肩, 肘」，下面每行一个时刻'],
  ])('写错了说哪一行：%s', (text, line, message) => {
    expect(wrong(() => fromTimes(text, known))).toEqual([line, message]);
  });
  it.each([
    ['{', '这不是动作文件（pac.motion/1）'],
    ['{"schema":"pac.motion/2","rows":[{}]}', '这不是动作文件（pac.motion/1）'],
    ['{"schema":"pac.motion/1","rows":[{"to":{"腕":1},"seconds":1}]}', '没有叫「腕」的关节。有：肩、肘、到 顶'],
    ['{"schema":"pac.motion/1","rows":[{"to":{"肘":"1"},"seconds":1}]}', '「肘」的角度不对'],
    ['{"schema":"pac.motion/1","rows":[{"to":{"肘":1}}]}', '用几秒和速度，要写一样，只写一样'],
    ['{"schema":"pac.motion/1","rows":[{"to":{"肘":1},"seconds":1,"hold":-1}]}', '停几秒不对'],
    ['{"schema":"pac.motion/1","rows":[null]}', '这一行看不懂'],
    ['{"schema":"pac.motion/1","rows":[{"to":{"肘":1},"seconds":1,"wait":5}]}', '有不认识的「wait」。认识的有：to、seconds、speed、hold'],
    ['{"schema":"pac.motion/1","begin":{"j1":90},"rows":[{"to":{"肘":1},"seconds":1}]}', '有不认识的「begin」。认识的有：schema、name、start、rows、load'],
    ['{"schema":"pac.motion/1","rows":[{"to":{"j2":60,"肘":5},"seconds":1}]}', '「肘」写了两遍'],
    ['{"schema":"pac.motion/1","load":{"on":"x"},"rows":[{"to":{"肘":1},"seconds":1}]}', '手上拿的（load）写得不对'],
  ])('文件写错了：%s', (text, message) => {
    expect(wrong(() => fromFile(text, known))[1]).toBe(message);
  });
  it('名字里有 #、全角数字、长横，写成字读得回来；# 后面的话照样不算', () => {
    for (const name of ['夹爪#1', '关节２', 'a—b', '#', '左＃到 3']) {
      const k = { joints: [joint('j1', name)], poses: {} };
      const r = [{ to: { j1: 5 }, seconds: 1 }];
      expect(fromText(`${toText({ rows: r }, k)} # 说一句「别的」`, k).rows).toEqual(r);
    }
  });
  it('手上拿的读了再写还在；两个关节同名就不猜；自己存的表自己读得了；行号从文件开头数', () => {
    const load = { grams: 500, on: 'arm', at: [0, 0, 0] as [number, number, number] };
    const m: Motion = { schema: 'pac.motion/1', name: 'a', rows: [{ to: { j1: 5 }, seconds: 1 }], load };
    expect(fromFile(toFile(m, known), known).load).toEqual(load);
    expect(wrong(() => fromFile(toFile({ ...m, rows: [{ to: { 肘: 1 }, seconds: 1 }] }, known), { ...known, joints: [...joints, joint('j9', '肘')] }))).toEqual([1, '有 2 个关节都叫「肘」，先改个名字']);
    expect(fromTimes(toTimes({ ...m, rows: [{ to: { j1: 0 }, speed: 10, hold: 1 }] }, known), known).rows).toHaveLength(1);
    const comma = { ...known, joints: [joint('j1', '肩,左')] };
    expect(fromTimes(toTimes({ ...m, rows: [{ to: { j1: 5 }, seconds: 1 }] }, comma), comma).rows).toEqual([{ to: { j1: 5 }, seconds: 1 }]);
    expect(wrong(() => fromTimes('时间, 肩 左\n0, 0\n1, 5', { joints: [joint('j1', '肩,左'), joint('j2', '肩 左')] }))).toEqual([1, '有 2 个关节在表里都叫「肩 左」，先改个名字']);
    expect(wrong(() => read('\n\n时间,肘\n0,0\n0,1', known))[0]).toBe(5);
  });
  it('自己认得出是哪一种；别人的文件关节按名字对上', () => {
    expect(read('时间\t肘\n0\t0\n1\t2', known).rows).toEqual([{ to: { j2: 2 }, seconds: 1 }]);
    expect(read('肘 到 2', known).rows).toEqual([{ to: { j2: 2 }, seconds: 2 }]);
    expect(read('{"schema":"pac.motion/1","name":"挥手","rows":[{"to":{"肘":2},"seconds":1}]}', known)).toMatchObject({ name: '挥手', rows: [{ to: { j2: 2 }, seconds: 1 }] });
  });
});
