// 一段动作的结果先说哪几句：每种情况一条。没查完的、改过的，哪里都不许像通过。
import { describe, expect, it } from 'vitest';
import data from '../public/moves/walle_arm.json';
import { type Motion, legsOf } from '../src/move/motion';
import { type Bundle, type CheckedItem, type MotionReport, checkedFor, deg, tell } from '../src/move/result';

const b = data as unknown as Bundle;
const [bad, good] = b.motions;
const say = (checked: MotionReport | null, m: Motion = bad.motion, all = b) => tell(m, legsOf(b.joints, b.poses, m), all, checked);
/** 样例的结果改掉几项；别的都算查过了 */
const changed = (by: Record<string, Partial<CheckedItem>>, rest: Partial<CheckedItem> = { status: 'pass' }, complete = true): MotionReport => ({
  ...good.checked, complete, items: good.checked.items.map((i) => ({ ...i, ...(i.status === 'unchecked' ? rest : {}), ...by[i.id.slice(7)] })),
});

it('碰了：谁碰谁、在哪、改成多少不碰（查过的才说），后面的写没查', () => {
  const t = say(bad.checked);
  expect(t).toMatchObject({ mark: 'fail', head: '会碰：手掌底板碰肩模块', why: '肘转到 −118.8°，手掌底板碰到肩模块（第 2 行，第 6.30 秒）', how: '肘只转到 −115°（查过：整段不碰）', open: '还有 10 项没查，6.30 秒以后的也没查', rows: ['pass', 'fail', 'unchecked'] });
  expect(t.better).toBe(good.motion);
  expect(t.segs.map((s) => [s.from, s.to, s.kind])).toEqual([[0, 6.299, 'clear'], [6.299, 9.5, 'open']]);
});
it('没有查过的改法，就说到几度为止不碰；一开始就碰的说改开始的姿势', () => {
  expect(say(bad.checked, bad.motion, { ...b, motions: [bad] })).toMatchObject({ how: '肘到 −118.7° 之前这两个件不碰，少转一点', better: null });
  const hits = bad.checked.items.find((i) => i.id === 'motion.clear')!.details.hits!.map(({ clear: _, ...h }) => h);
  expect(say(changed({ clear: { status: 'fail', details: { hits } } }), bad.motion, { ...b, motions: [bad] }).how).toBe('一开始就碰着，先改开始的姿势');
});
it('碰之前还有没查清的：前面那段不画成不碰，那几行也不算过', () => {
  const details = { ...bad.checked.items.find((i) => i.id === 'motion.clear')!.details, unknowns: ['第 1 行第 0.10 到 0.20 秒，甲和乙贴得太近，分不清碰没碰'] };
  const t = say(changed({ clear: { status: 'fail', details } }));
  expect(t.segs.every((s) => s.kind === 'open')).toBe(true);
  expect(t.rows).toEqual(['unchecked', 'fail', 'unchecked']);
});
it('绿的只画到引擎证明过的那一刻，每一处都算', () => {
  const [one] = bad.checked.items.find((i) => i.id === 'motion.clear')!.details.hits!;
  const hitAs = (...hits: object[]) => changed({ clear: { status: 'fail', details: { hits: hits.map((h) => ({ ...one, ...h })) } } });
  const at = (seconds: number) => ({ clear: { seconds, angles: one.clear!.angles } });
  const t = say(hitAs(at(1)));
  expect(t.segs).toEqual([{ from: 0, to: 1, kind: 'clear' }, { from: 1, to: 9.5, kind: 'open' }]);
  expect(t.rows).toEqual(['unchecked', 'fail', 'unchecked']);
  expect(say(hitAs({}, at(1))).segs[0].to).toBe(1);
  // 先停两秒，一开始就碰着；头一行不花时间也不算过
  for (const hold of [2, 0]) {
    const m: Motion = { ...bad.motion, start: { shoulder: 10, elbow: -122 }, rows: [{ to: { elbow: -122 }, speed: 30, hold }, { to: { elbow: -90 }, seconds: 2 }] };
    const s = say(hitAs({ row: 2, seconds: hold, clear: undefined }), m);
    expect(s.segs.every((x) => x.kind === 'open')).toBe(true);
    expect(s.rows).toEqual(['unchecked', 'fail']);
  }
});
it('整段不碰但有没查的：先说不碰，顶上写没查完，不给绿勾', () => {
  const t = say(good.checked, good.motion);
  expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: '整段不碰；还有 9 项没查', how: '补上舵机的行程和转速再查；齿面还不会查' });
  expect(t.segs).toEqual([{ from: 0, to: 9.5, kind: 'clear' }]);
});
it('都查了都过了才是绿勾；时间到了没查完的不是', () => {
  expect(say(changed({}), good.motion)).toMatchObject({ mark: 'pass', head: '全程不碰', why: '整段 9.5 秒都查了', open: '' });
  expect(say(changed({}, undefined, false), good.motion).mark).toBe('unchecked');
  const late = say(changed({ clear: { status: 'unchecked', summary: '未查：时间到了没查完：只查完前 3.20 秒', details: { unknowns: ['时间到了没查完：只查完前 3.20 秒'] } } }, undefined, false), good.motion);
  expect(late).toMatchObject({ mark: 'unchecked', why: '时间到了没查完：只查完前 3.20 秒', how: '再查一次，或者把动作分成两段' });
  expect(late.segs.every((s) => s.kind === 'open')).toBe(true);
});
it('转过头：到哪、最多到哪；后面的没查', () => {
  const over = [{ row: 2, joint: 'elbow', label: '肘', asked: -125, limits: [-115, 115] as [number, number] }];
  const t = say(changed({ limits: { status: 'fail', details: { over } }, clear: { status: 'unchecked', details: { unknowns: ['第 6.18 秒起有关节超了限位，那以后没查'] } } }));
  expect(t).toMatchObject({ mark: 'fail', head: '转过头：肘', why: '第 2 行肘要到 −125°，最多只能到 −115°', how: '把这一行的肘改到 −115° 以内', open: '还有 1 项没查，转过头以后的没查', rows: ['unchecked', 'fail', 'unchecked'] });
  expect(say(changed({ limits: { status: 'fail', details: { over: [{ ...over[0], row: 0 }] } } })).why).toBe('开始的姿势肘要到 −125°，最多只能到 −115°');
});
it('空隙小：再转多少就碰；碰不碰没查清的要说出来', () => {
  const near = [{ row: 2, seconds: 6.5, angles: { elbow: -115 }, parts: ['palm_plate', 'shoulder_module'] as [string, string], apart: 0.204, onward: { elbow: 3.68 } }];
  const gap = { status: 'fail' as const, category_zh: '余量小', details: { near } };
  expect(say(changed({ gap }), good.motion)).toMatchObject({ mark: 'low_margin', why: '肘 −115° 时手掌底板离肩模块只有 0.20 mm', how: '肘再多转 3.7° 就碰，往回收一点', open: '', spot: { t: 6.5, mark: 'low_margin' } });
  const t = say(changed({ gap: { ...gap, details: { near: [{ ...near[0], onward: { elbow: null } }] } }, clear: { status: 'unchecked', details: { unknowns: ['x'] } } }), good.motion);
  expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: 'x', open: '还有 1 项没查', bad: [{ mark: 'low_margin', text: '空隙小：手掌底板离肩模块只有 0.20 mm' }], spot: { t: 6.5, mark: 'low_margin' } });
  expect(t.segs[0].kind).toBe('open');
});
it('碰了又有别的不行：一项一行，写出是哪项；同一对件碰上带出来的空隙小不写', () => {
  const hits = bad.checked.items.find((i) => i.id === 'motion.clear')!.details.hits!;
  const near = (...parts: [string, string]) => ({ status: 'fail' as const, category_zh: '余量小', details: { near: [{ row: 2, seconds: 6, angles: { elbow: -100 }, parts, apart: 0.5 }] } });
  const all = (gap: ReturnType<typeof near>) => say(changed({ clear: { status: 'fail', details: { hits } }, gap, travel: { status: 'fail' } })).bad;
  expect(all(near('servo_el', 'forearm'))).toEqual([{ mark: 'fail', text: '舵机转不到' }, { mark: 'low_margin', text: `空隙小：${b.parts.servo_el?.label ?? 'servo_el'}离${b.parts.forearm.label}只有 0.50 mm` }]);
  expect(all(near('shoulder_module', 'palm_plate'))).toEqual([{ mark: 'fail', text: '舵机转不到' }]);
  // 它后面还有别的一对，照说
  const two = near('shoulder_module', 'palm_plate');
  two.details.near.push(...near('servo_el', 'forearm').details.near);
  expect(all(two)).toEqual(all(near('servo_el', 'forearm')));
});
it('舵机转不到、不认识的检查没过：不碰也不能说没事', () => {
  expect(say(changed({ travel: { status: 'fail', summary: '肘要 250 度，舵机最多 180' } }), good.motion)).toMatchObject({ mark: 'fail', head: '舵机转不到', why: '肘要 250 度，舵机最多 180' });
  expect(say(changed({ gap: { status: 'fail', summary: '不够' } }), good.motion)).toMatchObject({ mark: 'fail', why: '不够' });
  const odd = changed({});
  odd.items.push({ id: 'motion.cable', title: '线够不够长', status: 'fail', status_zh: '不通过', category_zh: null, summary: '线短了 3 mm', details: {} });
  expect(say(odd, good.motion)).toMatchObject({ mark: 'fail', head: '不行', why: '线短了 3 mm' });
});
it('模型不准的那一刻标出来，还是没查', () => {
  const t = say(changed({ clear: { status: 'unchecked', details: { unknowns: ['甲会碰到乙，可是有一个的模型不准，要对实物', '别的'], rough: [{ seconds: 3 }] } } }), good.motion);
  expect(t).toMatchObject({ mark: 'unchecked', why: '甲会碰到乙，可是有一个的模型不准，要对实物；没查清的还有 1 处', spot: { t: 3, mark: 'unchecked' } });
});
it('动作改了一个数，原来的结果就不算了；改回来又算', () => {
  const m: Motion = { ...bad.motion, rows: bad.motion.rows.map((r, i) => (i === 1 ? { ...r, seconds: 5 } : r)) };
  expect(checkedFor(m, b.poses, b)).toBeNull();
  expect(checkedFor(structuredClone(bad.motion), b.poses, b)).toBe(bad.checked);
  // 名字没变，代表的角度变了，也不算；换个写法、角度一样，还算
  expect(checkedFor(good.motion, { ...b.poses, 歇手: { ...b.poses['歇手'], elbow: -125 } }, b)).toBeNull();
  expect(checkedFor({ ...bad.motion, start: b.poses['举平'] }, b.poses, b)).toBe(bad.checked);
  const t = say(null, m);
  expect(t).toMatchObject({ mark: 'unchecked', head: '改过，还没查', rows: ['unchecked', 'unchecked', 'unchecked'], items: [] });
  expect(t.segs.every((s) => s.kind === 'open')).toBe(true);
});
it('跟着转的件还是猜的：全过了也不给绿的，先说整段不碰，再请人看一眼', () => {
  const at = (r: MotionReport) => tell(good.motion, legsOf(b.joints, b.poses, good.motion), b, r, null, [], ['肩', '肘']);
  const t = at(changed({}));
  expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: '整段不碰，但跟着转的件是猜的，请看一眼对不对', bad: [] });
  expect([t.rows.includes('pass'), t.segs.some((s) => s.kind === 'clear')]).toEqual([false, false]);
  // 本来就不通过的，原因照说，另起一行
  const bad = at(changed({ limits: { status: 'fail', details: { over: [{ row: 1, joint: b.joints[0].id, label: '肩', asked: 200, limits: [-90, 90] }] } } }));
  expect(bad.mark).toBe('fail');
  expect(bad.bad.at(-1)).toEqual({ mark: 'unchecked', text: '跟着肩、肘转的件是猜的，请看一眼对不对' });
});
it('有会动的件没算进去：全过了也不给绿的，写明少算了什么', () => {
  const t = tell(good.motion, legsOf(b.joints, b.poses, good.motion), b, changed({}), null, ['夹爪只算了 1 个件']);
  expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: '算到的件整段不碰', bad: [{ mark: 'unchecked', text: '夹爪只算了 1 个件' }] });
  expect([t.segs.some((s) => s.kind === 'clear'), t.rows.includes('pass')]).toEqual([false, false]);
  expect(tell(bad.motion, legsOf(b.joints, b.poses, bad.motion), b, bad.checked, null, ['x']).mark).toBe('fail');
});
it('角度：整数不带小数，用真的减号，没有负零', () => {
  expect([-118.778, 10, -0.02, 22.662].map(deg)).toEqual(['−118.8°', '10°', '0°', '22.7°']);
});

describe('没查完，说清是哪一种', () => {
  const clear = (details: object, unknowns = ['引擎的原话（follows）']) => say(changed({ clear: { status: 'unchecked', summary: `未查：${unknowns[0]}`, details: { unknowns, ...details } } }), good.motion);
  const [one, two, three] = Object.keys(b.parts);
  const name = (p: string) => b.parts[p].label;
  it('不知道跟谁走：说是哪个件，去说', () => {
    const t = clear({ lost: [one] });
    expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', how: '说清跟着谁，或者不动', fix: { ask: [one] } });
    expect(t.why).toContain('挨着会动的件，没说跟谁走');
    expect(clear({ lost: [one, two, three] }, ['a', 'b']).why).toMatch(/等 3 个件挨着.*；没查清的还有 1 处$/);
  });
  it('销孔对不上：说是哪个关节跟着谁，去改', () => {
    const j = b.joints.find((x) => x.follows)!;
    const t = clear({ torn: [[one, j.moves[0]]] });
    expect(t.fix).toEqual({ joint: j.id });
    expect(t.why.replaceAll(' ', '')).toContain(`跟着${b.joints.find((x) => x.id === j.follows!.joint)!.label}转，转起来`.replaceAll(' ', ''));
    expect(t.why.replaceAll(' ', '')).toContain(name(j.moves[0]).replaceAll(' ', ''));
    expect(t.why).not.toContain('follows');
  });
  it('时间到了：查完前几秒；还有别的没查清就用原话，不丢', () => {
    expect(clear({ until: 3.9 }).why).toBe('只查完前 3.9 秒，时间到了');
    expect(clear({ until: 0 }).why).toBe('第一行还没查完，时间就到了');
    expect(clear({ until: 3.9 }, ['甲和乙贴得太近', '时间到了']).why).toBe('甲和乙贴得太近；没查清的还有 1 处');
  });
  it('碰的件跟着别的关节转：补上它自己几度', () => {
    const j = b.joints.find((x) => x.follows)!;
    const row = { to: { [j.follows!.joint]: 40 }, seconds: 1 };
    const m = { ...good.motion, rows: [row] };
    const t = tell(m, legsOf(b.joints, b.poses, m), b, changed({ clear: { status: 'fail', details: { hits: [{ row: 1, seconds: 0.5, angles: { [j.follows!.joint]: 20, [j.id]: -20 }, parts: [j.moves[0], one], point: [0, 0, 0] }] } } }));
    expect(t.why).toContain(`（${j.label}跟到 −20°）`);
  });
});
