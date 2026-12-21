import { describe, expect, it } from 'vitest';
import { comparePairs, type Group } from '../src/model/compare';
import { detailOf } from '../src/model/detail';
import { buildModel, markOf, uncheckedSteps } from '../src/model/model';
import { buildScene, labelsOf } from '../src/model/scene';
import { headline, tally, tallySteps } from '../src/model/verdict';
import { conclude, DESIGN, design, designBundle, sample, samples } from './fixtures';

const text = (v: unknown) => JSON.stringify(v);

describe('三态', () => {
  it.each(DESIGN)('%s：数和报告的 counts 一致', (name) => {
    const m = design(name);
    const n = { pass: 0, fail: 0, unchecked: 0 };
    for (const i of m.issues) n[i.status]++;
    expect(n).toEqual(m.bundle.report.counts);
  });

  it.each(samples.map((s) => s.name))('公开样例 %s：同上', (name) => {
    const m = sample(name);
    const n = { pass: 0, fail: 0, unchecked: 0 };
    for (const i of m.issues) n[i.status]++;
    expect(n).toEqual(m.bundle.report.counts);
  });

  it('不认识的结果按未查，绝不按通过', () => {
    const b = structuredClone(designBundle('original'));
    for (const i of b.report.items) i.status = 'PASS';
    const m = buildModel(b);
    expect(m.issues.every((i) => i.status === 'unchecked' && i.reason)).toBe(true);
    expect(m.steps[13].mark).toBe('unchecked');
    expect(headline(m, 14)).not.toContain('能装上');
  });

  it('不通过但不知道归哪类，照样是不通过', () => {
    const b = structuredClone(designBundle('original'));
    b.report.items.push({ id: '14c.brand_new', step: '14c', title: '新检查', status: 'fail', summary: '…' });
    expect(markOf(buildModel(b).issues.at(-1)!)).toBe('other');
    b.report.items.at(-1)!.category = 'something_else';
    expect(markOf(buildModel(b).issues.at(-1)!)).toBe('other');
  });

  it('一步里有没查的，这一步就不能标成通过', () => {
    const b = structuredClone(designBundle('original'));
    for (const i of b.report.items) if (i.status === 'fail') i.status = 'pass';
    const m = buildModel(b);
    expect(m.steps[13].mark).toBe('unchecked');
  });

  it('缺销径那份：8 条未查都写了原因', () => {
    const un = design('missing_pin_diameter').issues.filter((i) => i.status === 'unchecked');
    expect(un).toHaveLength(8);
    expect(un.every((i) => i.reason.length > 4)).toBe(true);
  });

  it('文件版本对不上要提示，不露文件名', () => {
    expect(design('wrong_pin_version').problems).toEqual([{ part: 'pin_al', text: '左 A 销 Φ2×12：文件版本和说明不符' }]);
  });
});

describe('结论', () => {
  it('公开样例的三句', () => {
    expect(headline(sample('原样'), 14)).toBe('难装，装上后拆不出；左内连杆放入路线等 3 项没查');
    expect(headline(sample('试改 A'), 14)).toBe('装上后拆不出；左内连杆放入路线等 4 项没查');
    expect(headline(sample('试改 B'), 14)).toBe('左 A 销 Φ2×12 被线夹挡住，装不上；另有 5 项没查');
  });
  it('照抄引擎按步写的，动作号换成第几个动作；没写就不替它下结论', () => {
    const b = structuredClone(designBundle('original'));
    conclude(b, 14, '已查的都通过（只查了动作 14a、14c）');
    expect(headline(buildModel(b), 14)).toBe('已查的都通过（只查了动作 1、3）');
    conclude(b, 14, '');
    expect(headline(buildModel(b), 14)).toBe('报告没写这一步的结论，看下面每一条');
    expect(headline(buildModel(b), 13)).toBe('未查：只写了装完的状态，没有检查');
    delete b.report.plan;
    expect(headline(buildModel(b), 13)).toBe('这一步还没查');
  });
  it.each(DESIGN)('%s：不说没证明的话，有没查的就说有', (name) => {
    const t = headline(design(name), 14);
    expect(t).not.toMatch(/能装上|压得进|全部通过/);
    expect(t).toMatch(/没查(（只查了动作 [\d、]+）)?$/);
  });
  it('按类拆开的数，和其余步数', () => {
    const m = design('original');
    expect(tally(m, 14)).toEqual([
      { mark: 'hard', n: 3 }, { mark: 'cannot_remove', n: 1 }, { mark: 'unchecked', n: 3 }, { mark: 'pass', n: 5 },
    ]);
    expect(uncheckedSteps(m)).toBe(27);
    expect(tallySteps(m).reduce((a, t) => a + t.n, 0)).toBe(28);
  });
  it('没有完整步骤表就不说其余几步，步骤号从编号里认', () => {
    const m = design('legacy_v1');
    expect(m.planKnown).toBe(false);
    expect(m.steps.map((s) => [s.n, s.checked])).toEqual([[13, false], [14, true]]);
  });
  it('步骤和动作不用数字编号时，跟着计划的先后走', () => {
    const b: any = JSON.parse(JSON.stringify(designBundle('original')).replaceAll('"14a"', '"link#1"').replaceAll('"14b"', '"link#2"').replaceAll('"14c"', '"24c#1"').replaceAll('"plan_step":"14"', '"plan_step":"link"'));
    b.report.plan.steps[13].id = 'link';
    b.report.items[0].summary = '靠第 24c#1 步定位，孔径 24c';
    const m = buildModel(b);
    expect(m.issues.every((i) => i.step === 14 && i.action > 0)).toBe(true);
    expect(m.actions.map((a) => [a.step, a.n])).toEqual([[14, 1], [14, 2], [14, 3]]);
    expect(m.issues[0].summary).toBe('靠第 14 步动作 3 定位，孔径 24c');
    expect(m.steps).toHaveLength(28);
  });
  it('没说确认过，就写没确认', () => {
    const b = structuredClone(designBundle('original'));
    expect(buildModel(b).agreed.state).toBe('none');
    b.report.baseline = { status: '以后才有的状态' };
    expect(buildModel(b).agreed.state).toBe('none');
    delete b.report.baseline;
    expect(buildModel(b).agreed.state).toBe('none');
  });
});

describe('问题卡的内容', () => {
  const m = design('original');
  const issue = (id: string) => m.issues.find((i) => i.id === id)!;

  it('标题和报告逐字一致', () => {
    for (const i of m.issues) expect(i.sub ? `${i.heading}：${i.sub}` : i.heading).toBe(i.raw.title);
  });
  it('几个关键数都在，小数位不变', () => {
    const all = text(m.issues.map((i) => detailOf(m, i)));
    for (const n of ['3.65 mm', '38.6 mm', '30 mm', '3.66 mm', '5.61 mm', '0.10 mm']) expect(all).toContain(n);
  });
  it('反向顶出：先给不用重打的，没查的那句跟着', () => {
    const d = detailOf(m, issue('14c.removal'));
    expect(d.remedies.map((x) => [x.kind, x.verified])).toEqual([['no_reprint', true], ['change_model', false]]);
    expect(d.remedies[0].text).toBe('先拆夹爪舵机 SC09，再从入口那头往里顶');
    expect(d.unknown).toContain('还要拆哪些件，本轮未查');
  });
  it('找孔：2.0 后面带「以上」，办法先写不用重打的', () => {
    const d = detailOf(m, issue('14c.entry'));
    expect(d.body[0].text).toBe('左内连杆是活动件，不扶能偏 2.0 mm 以上，孔只容许偏 0.10 mm。左内连杆和顶板的孔口看不见，也没有导向（没有倒角或喇叭口）。');
    expect(d.remedies.map((x) => x.kind)).toEqual(['no_reprint', 'change_model', 'change_model']);
  });
  it('报告自己给了办法就用它的，空的那类写明没有', () => {
    const b = structuredClone(designBundle('original'));
    const raw = b.report.items.find((i) => i.id === '14b.locating')!;
    raw.suggestions = [{ kind: 'change_model', text: '加定位台阶' }];
    const mm = buildModel(b);
    const d = detailOf(mm, mm.issues.find((i) => i.id === '14b.locating')!);
    expect(d.remedies[0].text).toBe('加定位台阶');
    expect(d.noRemedy).toEqual(['no_reprint']);
  });
  it('每条问题各用各的证据', () => {
    const titles = ['14b.locating', '14c.entry', '14c.press', '14c.removal'].map((id) => detailOf(m, issue(id)).evidence!.title);
    expect(new Set(titles).size).toBe(4);
  });
  it.each(DESIGN)('%s：写给人看的文字里没有内部编号', (name) => {
    const mm = design(name);
    const seen = text([
      mm.problems.map((p) => p.text),
      headline(mm, 14),
      mm.issues.map((i) => [i.heading, i.sub, detailOf(mm, i)]),
      mm.issues.map((i) => labelsOf(mm, i)),
    ]);
    expect(seen).not.toMatch(/link_a|palm|servo_gr|pin_al|14[abc]|undefined|NaN/);
  });
});

describe('3D 里摆什么', () => {
  const m = design('original');
  const at = (mm: typeof m, action: number, id?: string) => buildScene(mm, 14, action, mm.issues.find((i) => i.id === id) ?? null);
  const role = (s: ReturnType<typeof at>, n: string) => s.parts.find((p) => p.name === n)?.role;

  it('销是动作 3 才装的，动作 1、2 没有它', () => {
    expect(at(m, 1).parts.some((p) => p.name === 'pin_al')).toBe(false);
    expect(at(m, 2, '14b.locating').parts.some((p) => p.name === 'pin_al')).toBe(false);
    expect(at(m, 3).parts.some((p) => p.name === 'pin_al')).toBe(true);
  });
  it('颜色从报告来', () => {
    expect(role(at(m, 1), 'link_a_l')).toBe('new');
    expect(role(at(m, 2), 'link_a_l')).toBe('fail');
    expect(role(at(design('fix_slip_boss'), 2), 'link_a_l')).toBe('ok');
    expect(role(at(m, 3), 'pin_al')).toBe('fail');
    expect(role(at(m, 3), 'servo_gr')).toBe('blocker');
  });
  it('压销从入口上方 20 mm 进来', () => {
    expect(at(m, 3).parts.find((p) => p.name === 'pin_al')!.from).toEqual([0, 0, 20]);
  });
  it('半路被挡住的销停在被挡的地方，不画成装到位', () => {
    const b = sample('试改 B');
    expect(at(b, 3).parts.find((p) => p.name === 'pin_al')!.offset[2]).toBeCloseTo(16.297);
    expect(at(b, 3, '14c.removal').parts.find((p) => p.name === 'pin_al')!.offset).toEqual([0, 0, 0]);
  });
  it('3.65 只标一次，标在销底和舵机之间', () => {
    const l = at(m, 3, '14c.removal').labels;
    expect(l.filter((x) => x.lines.join().includes('3.65'))).toHaveLength(1);
    expect(l[0].at[2]).toBeCloseTo(13.2);
    expect(l[0].to![2]).toBeCloseTo(9.55);
  });
  it('文件不能用的件不画，并说出来', () => {
    const b = structuredClone(designBundle('original'));
    delete b.meshes.pin_al;
    expect(at(buildModel(b), 3).missing).toEqual(['左 A 销 Φ2×12']);
  });
});

describe('对比', () => {
  const count = (pairs: ReturnType<typeof comparePairs>) => {
    const n: Record<Group, number> = { changed: 0, appeared: 0, remains: 0, solved: 0, unchecked: 0, always_pass: 0 };
    for (const p of pairs) n[p.group]++;
    return Object.values(n);
  };
  it('同一版引擎的 9 份里，原样对试改 B', () => {
    expect(count(comparePairs(design('original'), design('fix_slip_boss_clip'), 14))).toEqual([0, 1, 1, 1, 5, 4]);
  });
  it('公开样例（新一版引擎）：两条从不通过变成未查，不算解决', () => {
    const pairs = comparePairs(sample('原样'), sample('试改 B'), 14);
    expect(count(pairs)).toEqual([0, 1, 1, 1, 5, 4]);
    expect(pairs.filter((p) => p.left?.status === 'fail' && p.right?.status === 'unchecked').every((p) => p.group === 'unchecked')).toBe(true);
  });
});
