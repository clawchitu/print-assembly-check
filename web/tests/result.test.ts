// 一段动作的结果先说哪几句：每种情况一条。没查完的、改过的，哪里都不许像通过。
import { describe, expect, it } from 'vitest';
import data from '../public/moves/walle_arm.json';
import { type Motion, legsOf } from '../src/move/motion';
import { type Bundle, type CheckedItem, type MotionReport, checkedFor, deg, itemText, tell } from '../src/move/result';

const b = data as unknown as Bundle;
const [bad, good] = b.motions;
const say = (checked: MotionReport | null, m: Motion = bad.motion, all = b) => tell(m, legsOf(b.joints, b.poses, m), all, checked);
/** 样例的结果改掉几项；别的都算查过了 */
const changed = (by: Record<string, Partial<CheckedItem>>, rest: Partial<CheckedItem> = { status: 'pass' }, complete = true): MotionReport => ({
  ...good.checked, complete, items: good.checked.items.map((i) => ({ ...i, ...(i.status === 'unchecked' ? rest : {}), ...by[i.id.slice(7)] })),
});

it('碰了：谁碰谁、在哪、改成多少不碰（查过的才说），后面的写没查', () => {
  const t = say(bad.checked);
  expect(t).toMatchObject({ mark: 'fail', head: '会碰：手掌底板碰肩模块', why: '肘转到 −118.8°，手掌底板碰到肩模块（第 2 行，第 6.30 秒）', how: '肘只转到 −115°（查过：整段不碰）', open: '还有 5 项没查，6.30 秒以后的也没查', rows: ['pass', 'fail', 'unchecked'] });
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
  expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: '整段不碰；还有 4 项没查', how: '补上朝上、电压、重量等 5 样，写进装配包再查' });
  expect(t.segs).toEqual([{ from: 0, to: 9.5, kind: 'clear' }]);
});
it('都查了都过了才是绿勾；时间到了没查完的不是', () => {
  expect(say(changed({}), good.motion)).toMatchObject({ mark: 'pass', head: '全程不碰', why: '整段 9.5 秒不碰；舵机托得住（估）', open: '' });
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

describe('舵机托不托得住、线够不够长', () => {
  const stall = { value: 16.5, source: 'estimated', range: [14.5, 18.5] };
  const pull = (joint: string, status: string, part: number | undefined, more: object = {}, low = false): any => ({ id: `motion.torque.${joint}`, title: `${joint}的舵机`, status, status_zh: '', category_zh: low ? '余量小' : null, summary: '', details: { joint, volts: '6', load_g: 0, stall_kgcm: stall, missing: [], why: [], needs_kgcm: 6.1, part_of_allowed: part, row: 2, seconds: 2.973, ...more } });
  const cable = (status: string, more: object = {}): any => ({ id: 'motion.wire.shoulder', title: '肩线：照写的走法拉直够不够长', status, status_zh: '', category_zh: null, summary: '', details: { length: { value: 300, source: 'measured', range: null }, needs: 311.4, row: 2, seconds: 1.3, why: [], ...more } });
  const never: any[] = ['torque.dynamic', 'wire.pinch'].map((id) => ({ id: `motion.${id}`, title: id, status: 'unchecked', status_zh: '未查', category_zh: null, summary: '未查：还不会', details: {} }));
  const base = good.checked.items.filter((i) => !/torque|wire/.test(i.id)).map((i) => ({ ...i, status: 'pass' as const }));
  const at = (...items: any[]) => say({ ...good.checked, complete: true, items: [...base, ...items, ...never] }, good.motion);
  const pinch = '起步急停的冲力、摩擦、夹东西的力、线会不会被夹、磨到，引擎还不会查';

  it('只剩引擎永远不会查的两样：能给绿，那句一直看得见；最吃力的说一句', () => {
    expect(at(pull('shoulder', 'pass', 0.2), pull('elbow', 'pass', 0.352), cable('pass'))).toMatchObject({
      mark: 'pass', head: '全程不碰', why: '整段 9.5 秒不碰；舵机托得住（估），线够长', open: '', never: pinch, by: '按 6 V、空手算', bad: [{ mark: 'pass', text: '肘最吃力：第 2.97 秒用到 35%（估）' }],
    });
  });
  it('舵机没写行程转速、齿面还不会查：各说一次，不算进「还有几项」，也不给绿', () => {
    const swap = (id: string, more: object) => say({ ...good.checked, complete: true, items: [...base.map((i) => i.id === id ? { ...i, ...more } : i), pull('elbow', 'pass', 0.3), ...never] } as MotionReport, good.motion);
    expect(swap('motion.travel', { status: 'unchecked', summary: '未查：肩的舵机没写行程' })).toMatchObject({ mark: 'unchecked', why: '整段不碰', how: '', bad: [{ mark: 'pass' }, { mark: 'unchecked', text: '舵机资料里没写行程，这一项查不了' }] });
    const gear = say({ ...good.checked, complete: true, items: [...base, { ...never[0], id: 'motion.gear.x', summary: '未查：齿面还不会查' }, ...never] } as MotionReport, good.motion);
    expect(gear).toMatchObject({ mark: 'unchecked', head: '没查完', why: '整段不碰', never: '起步急停的冲力、摩擦、夹东西的力、齿和齿碰不碰，引擎还不会查' });
  });
  it('手上拿着东西：它碰不碰没查，不给绿', () => {
    const t = say({ ...good.checked, complete: true, items: [...base, pull('elbow', 'pass', 0.3, { load_g: 100 }), cable('pass'), ...never] } as MotionReport, { ...good.motion, load: { grams: 100, on: 'palm', at: [0, 0, 0] } });
    expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: '整段不碰；手上拿的东西碰不碰没查', by: '按 6 V、手上拿 100 克算' });
  });
  it('说不准的排在过了的前面，说过的不再数一遍；夹爪不当主角', () => {
    const t = at(pull('elbow', 'pass', 0.95), pull('wrist', 'unchecked', 0.94), pull('shoulder', 'unchecked', 0.79), pull('grip', 'unchecked', 0.99, { why: ['只算了托住重量的力，夹东西的力、连杆的摩擦没算'] }), cable('pass'));
    expect(t.bad).toEqual([{ mark: 'unchecked', text: '手腕托不托得住说不准：第 2.97 秒用到 94%（估）' }]);
    expect(t.why).toBe('整段不碰；还有 2 项没查');
    expect(at(pull('grip', 'unchecked', 0.04, { why: ['夹东西的力没算'] })).bad[0].text).toContain('夹爪托不托得住说不准');
  });
  it('带不动、吃力、线短：说哪个、什么时候、怎么办；那一行不能还是没事', () => {
    const t = at(pull('shoulder', 'fail', 1.4), pull('elbow', 'fail', 1.1, {}, true), cable('fail'));
    expect(t).toMatchObject({ mark: 'fail', head: '带不动：肩', why: '第 2 行 2.97 秒：肩要 6.1 kg·cm，堵转才 16.5（估）', how: '少拿一点，或者换劲大的舵机' });
    expect(t.bad.map((x) => x.text)).toEqual(['肩线短 12 mm（第 2 行，第 1.30 秒）', '吃力：肘']);
    expect(t.rows).toEqual(['pass', 'fail', 'pass']);
    expect(at(pull('elbow', 'fail', 1.1, {}, true), cable('pass'))).toMatchObject({ mark: 'low_margin', head: '吃力：肘', rows: ['pass', 'low_margin', 'pass'] });
    expect(at(pull('elbow', 'pass', 0.3), cable('fail', { length: { value: 290, source: 'estimated', range: [290, 300] } }))).toMatchObject({ mark: 'fail', head: '线不够长：肩线', why: '肩线至少短 12 mm（线长是估的）（第 2 行，第 1.30 秒）' });
  });
  it('又碰又带不动：碰的在前，带不动另起一行', () => {
    const r = { ...bad.checked, items: [...bad.checked.items.filter((i) => !/torque|wire/.test(i.id)), pull('shoulder', 'fail', 1.4)] };
    const t = say(r as MotionReport);
    expect(t.head).toMatch(/^会碰/);
    expect(t.bad).toContainEqual({ mark: 'fail', text: '带不动：肩' });
  });
  it('自己的零件缺重量和电压：说补什么，给去补的按钮；线没填，单说', () => {
    const blank = { volts: null, load_g: null, stall_kgcm: null, why: ['没写哪边朝上（up）'], part_of_allowed: undefined };
    const t = say({ ...good.checked, complete: true, items: [...base, pull('elbow', 'unchecked', undefined, blank), { ...cable('unchecked'), id: 'motion.wire' }, ...never] }, good.motion, { ...b, fill: true });
    expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: '整段不碰；还有 1 项没查', how: '补上哪面朝下、电压、手上拿多重，再查', fix: { load: true }, bad: [{ mark: 'unchecked', text: '线没查：还没填' }] });
  });
  it('行程的数是估的、没写范围：不是没写，照样数进还有几项', () => {
    const items = base.map((i) => (i.id === 'motion.travel' ? { ...i, status: 'unchecked', summary: '未查：肩要 80 度，舵机的数是估的，没写范围' } : i));
    const t = say({ ...good.checked, complete: true, items } as MotionReport, good.motion);
    expect(t.why).toContain('还有 1 项没查');
    expect(t.bad.some((x) => x.text.includes('没写行程'))).toBe(false);
  });
  it('几个关节的原因不一样：不全是没写行程，就不收成那一句', () => {
    const items = base.map((i) => (i.id === 'motion.travel' ? { ...i, status: 'unchecked', summary: '未查：肩的舵机没写行程；肘要 80 度，舵机的数是估的，没写范围' } : i));
    expect(say({ ...good.checked, complete: true, items } as MotionReport, good.motion).why).toContain('还有 1 项没查');
  });
  it('线写了、件挪开了：说的是挪开了，也不再数一遍', () => {
    const w = { ...cable('unchecked'), details: { why: ['没写走线点（points）'] } };
    const t = say({ ...good.checked, complete: true, items: [...base, pull('elbow', 'pass', 0.3), w, ...never] } as MotionReport, good.motion, { ...b, fill: true });
    expect(t.why).toBe('整段不碰');
    expect(t.bad.at(-1)!.text).toBe('线没查：装配包没写全，或者件不在画的位置了');
    expect(t.mark).toBe('unchecked');
  });
  it('线够不够长说不准：说至少要多长、贴着谁；不叫人再多点几个点', () => {
    const part = Object.keys(b.parts)[0];
    const w = { ...cable('unchecked', { needs: 227.2, blocked: { part } } as object), summary: '有一段照直线走会穿过或贴着大臂（第 1 行第 0.50 秒），真的线要绕，会更长：在那里多写几个走线点。最长要 227.2' };
    const t = say({ ...good.checked, complete: true, items: [...base, pull('elbow', 'pass', 0.3), w, ...never] } as MotionReport, good.motion, { ...b, fill: true });
    expect(t).toMatchObject({ mark: 'unchecked', why: '整段不碰', how: '要证明够长，在装配包里写走线' });
    expect(t.bad.at(-1)).toEqual({ mark: 'unchecked', text: `肩线够不够长说不准：最长的一刻至少要 228 mm，贴着${b.parts[part].label}` });
    expect(itemText(w as never, true)).toBe('有一段照直线走会穿过或贴着大臂（第 1 行第 0.50 秒），真的线要绕，会更长。要证明够长，在装配包里写走线。最长要 227.2');
    expect(itemText(w as never)).toContain('多写几个走线点');
  });
  it('舵机没写堵转力矩：补别的也查不出，不叫人去补', () => {
    const blank = { volts: null, load_g: null, stall_kgcm: null, why: ['没写哪边朝上（up）'], part_of_allowed: undefined };
    const t = say({ ...good.checked, complete: true, items: [...base, pull('elbow', 'unchecked', undefined, blank), ...never] } as MotionReport, good.motion, { ...b, fill: true, noStall: true });
    expect(t).toMatchObject({ mark: 'unchecked', why: '整段不碰', how: '', fix: null, bad: [{ mark: 'unchecked', text: '装配包里的舵机没写堵转力矩，托不托得住查不了' }] });
  });
  it('自己填的线：没称重量算「重量」没补，点过的件拿走了照实说', () => {
    const heavy = { why: ['1 样没写重量：肩的线'], missing: [{ wire: 'own-1', what: '重量' }], part_of_allowed: undefined };
    const gone = { ...cable('unchecked'), details: { wire: 'own-1', why: ['没写走线点（points）'] } };
    const t = say({ ...good.checked, complete: true, items: [...base, pull('elbow', 'unchecked', undefined, heavy), gone, ...never] } as MotionReport, good.motion, { ...b, fill: true });
    expect(t.how).toBe('补上重量，再查');
    expect(t.bad.at(-1)!.text).toBe('线没查：经过的件拿走了');
  });
  it('自己填的线，引擎说够也不算够：两点之间是拉直了算的；装配包里写的照算', () => {
    const items = (wire: string) => ({ ...good.checked, complete: true, items: [...base, pull('elbow', 'pass', 0.3), cable('pass', { wire, needs: 175.4 } as object), ...never] }) as MotionReport;
    const t = say(items('own-1'), good.motion, { ...b, fill: true });
    expect(t).toMatchObject({ mark: 'unchecked', head: '没查完', why: '整段不碰', how: '要证明够长，在装配包里写走线' });
    expect(t.bad.at(-1)).toEqual({ mark: 'unchecked', text: '肩线够不够长说不准：最长的一刻至少要 176 mm，网页上点的走线不够细' });
    expect(t.items.find((i) => i.id === 'motion.wire.shoulder')).toMatchObject({ status: 'unchecked', summary: expect.stringMatching(/^未查/) });
    expect(say(items('shoulder'), good.motion, { ...b, fill: true })).toMatchObject({ mark: 'pass', why: expect.stringContaining('线够长') });
  });
  it('有线没填全：别的都过也不给绿，说是哪根、差什么', () => {
    const r = { ...good.checked, complete: true, items: [...base, pull('elbow', 'pass', 0.3), cable('pass'), ...never] } as MotionReport;
    const t = say(r, good.motion, { ...b, fill: true, gaps: ['foot的线没查：没填线长'] });
    expect(t).toMatchObject({ mark: 'unchecked', why: '整段不碰', how: '补上没填全的线，再查', fix: { load: true } });
    expect(t.bad.at(-1)!.text).toBe('foot 的线没查：没填线长');
    // 引擎也报了这一根，不说两遍
    const twice = say({ ...r, items: [...base, pull('elbow', 'pass', 0.3), { ...cable('unchecked'), details: { wire: 'own-1', length: null, needs: 10, why: ['没写线长（length）'] } }, ...never] } as MotionReport, good.motion, { ...b, fill: true, gaps: ['foot的线没查：没填线长'] });
    expect(twice.bad.filter((x) => /线/.test(x.text)).map((x) => x.text)).toEqual(['foot 的线没查：没填线长']);
  });
  it('按别的重量查的，不能拿来配这一段', () => {
    const m = { ...good.motion, load: { grams: 100, on: 'x' } };
    expect(checkedFor(m, b.poses, b)).toBeNull();
    expect(checkedFor(good.motion, b.poses, b)).toBe(good.checked);
  });
  it('编号以 pinch、dynamic 开头的线和关节，不行也得说', () => {
    expect(at(pull('elbow', 'pass', 0.3), { ...cable('fail'), id: 'motion.wire.pincher' }).mark).toBe('fail');
    expect(at({ ...cable('unchecked'), id: 'motion.wire.pinch' }).mark).toBe('unchecked');
    expect(at(pull('dynamic_arm', 'fail', 1.4)).mark).toBe('fail');
    expect(at(pull('dynamic', 'fail', 1.4)).mark).toBe('fail');
  });
  it('没选舵机、手上拿着东西：不给绿；空手写 0 克的可以，也说清托不托得住没查', () => {
    const got = (grams: unknown) => say({ ...good.checked, complete: true, items: base }, { ...good.motion, load: { grams, on: 'palm', at: [0, 0, 0] } });
    for (const g of [200, { value: 200, source: 'measured' }, { value: 0, range: [0, 50] }, null]) expect(got(g)).toMatchObject({ mark: 'unchecked', why: expect.stringContaining('手上拿的东西碰不碰没查') });
    expect(got(0)).toMatchObject({ mark: 'pass', bad: [{ mark: 'unchecked', text: '舵机托不托得住、线够不够长没查' }] });
  });
  it('碰不碰没查清，吃力的照样说；还有关节没算出来，不说谁最吃力', () => {
    const open = base.map((i) => (i.id === 'motion.clear' ? { ...i, status: 'unchecked', summary: '未查：不知道', details: {} } : i));
    const t = say({ ...good.checked, complete: true, items: [...open, pull('elbow', 'fail', 1.2, {}, true), ...never] } as MotionReport, good.motion);
    expect(t.mark).toBe('unchecked');
    expect(t.bad.map((x) => x.text)).toContain('吃力：肘');
    expect(at(pull('elbow', 'pass', 0.3), pull('shoulder', 'unchecked', undefined)).bad[0].text).toMatch(/^查过的里面，肘最吃力/);
  });
});
