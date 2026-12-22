// 要求有没有人确认过。数据是真引擎出的：没确认、确认过没变、确认后改了护板的配合、确认记录坏了
import { cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { copyText } from '../src/model/copy';
import { type Model, buildModel } from '../src/model/model';
import { askedOf, changeText } from '../src/model/requirements';
import type { Bundle, Change } from '../src/model/types';
import { Compare } from '../src/pages/Compare';
import { Agreed, Verdict } from '../src/ui/Verdict';
import { design, designBundle, stubCompare } from './fixtures';

const NOT_PASS = '结果只供参考，不算通过';
const copy = (m: Model, id = '14c.press') => copyText(m, m.issues.find((i) => i.id === id)!);
const edit = (name: string, fn: (b: any) => void) => {
  const b: Bundle = structuredClone(designBundle(name));
  fn(b);
  return buildModel(b);
};

describe('页面上看得出要求确认没确认', () => {
  it.each([
    ['original', '装配要求（怎么配合、怎么固定、分几步）还没人确认', true],
    ['agreed', '装配要求已锁定：「测试」', false],
    ['agreed_then_fix_slip_boss', ' 确认的有 1 处不一样，要重新确认', true],
    ['agreed_record_broken', '装配要求的确认记录坏了或被改过，要重新确认', true],
  ])('%s', (name, says, warns) => {
    const { container } = render(<><Verdict model={design(name)} step={14} /><Agreed model={design(name)} /></>);
    const line = container.querySelector('.verdict-base')!.textContent!;
    expect(line).toContain(says);
    expect(line.includes(NOT_PASS)).toBe(warns);
    expect(!!container.querySelector('.verdict-base [data-mark="unchecked"]')).toBe(warns);
  });
  it('锁定了也不说通过，没查的照样写', () => {
    const { container } = render(<Verdict model={design('agreed')} step={14} />);
    expect(container.textContent).toContain('其余 27 步都没查');
    expect(container.textContent).not.toMatch(/通过|能装/);
  });
  it('变过的，列得出哪里变了', () => {
    const { container } = render(<Verdict model={design('agreed_then_fix_slip_boss')} step={14} />);
    expect([...container.querySelectorAll('.verdict-changes li')].map((x) => x.textContent)).toEqual(['「护板」孔：配合原来是紧配合，现在是滑配合']);
  });
});

describe('变了哪里，写成人话', () => {
  const m = design('agreed');
  const entries = m.bundle.report.requirements!.entries!;
  const text = (ref: string, patch: object, kind = 'modified') =>
    changeText(m, { ref, kind, before: kind === 'added' ? null : entries[ref], after: kind === 'removed' ? null : { ...entries[ref], ...patch } } as Change);
  it.each([
    ['holes.palm.A_l.guard', { bore: 2, reaches: [2] }, '「护板」孔：指的是哪一段孔改了'],
    ['holes.palm.A_l.guard', { part: 'link_a_l' }, '「护板」孔：所在零件原来是「手掌 v3」，现在是「左内连杆」'],
    ['steps.14c', { through: ['palm.A_l.guard'] }, '要穿过的孔原来是「护板」、「左内连杆」、「顶板」，现在是「护板」'],
    ['steps.14c', { direction: [1, 0, 0] }, '插入的方向改了'],
    ['before.14c', { link_a_l: 'fixed' }, '「左内连杆」原来是没固定，现在是固定'],
    ['limits', { gear_min_depth_coef: 1.5 }, '检查用的界限：齿咬进去至少原来是1.7 个模数，现在是1.5 个模数'],
    ['limits', { gear_min_depth_coef: { g1: 1.7, g2: 2.04 } }, '齿咬进去至少原来是1.7 个模数，现在是每对各算，1.7～2.04 个模数'],
    ['limits', { gear_min_depth_coef: { g1: 2.04 } }, '现在是2.04 个模数'],
    ['limits', { gear_min_contact_ratio: 1.1 }, '检查用的界限：齿轮的重合度至少原来是1.2，现在是1.1'],
    ['limits', { slip_max_clearance: 0.6 }, '检查用的界限：滑配合的间隙最多原来是0.4 mm，现在是0.6 mm'],
    ['tools.hex_1p5', { reach: { value: 60, source: 'measured', range: null } }, '能伸多长原来是40 mm（30～50，估的），现在是60 mm（实测）'],
    ['tools.hex_1p5', { socket: true }, '套不套住螺丝头原来是没写，现在是套住的'],
    ['standard_parts.bolt_m3x20', { insert_length: { value: 4, source: 'nominal', range: null } }, '插进口里多长原来是没写，现在是4 mm'],
  ])('%s %o', (ref, patch, want) => expect(text(ref, patch)).toContain(want));

  it('每一处要求，改、加、删都说得出来，不露内部编号', () => {
    for (const [ref, v] of Object.entries(entries)) {
      const patches = v && !Array.isArray(v) ? Object.keys(v).map((k) => ({ [k]: null })) : [{}];
      for (const t of [text(ref, {}, 'added'), text(ref, {}, 'removed'), ...patches.map((p) => text(ref, p))]) {
        expect(t).not.toMatch(/link_a|palm|servo_|pin_al|hex_|_screw|14[abc]|undefined|NaN|null|\[object|写法改了/);
      }
    }
  });
  it('说明里已经没有的孔，用零件叫它', () => {
    const c: Change = { ref: 'holes.gone', kind: 'removed', before: { part: 'palm', fit: 'tight' }, after: null };
    expect(changeText(m, c)).toBe('「手掌 v3」上的一个孔：确认过，现在的说明里没有了');
  });
  it('步骤少了，说几步变几步', () => {
    expect(changeText(m, { ref: 'plan', kind: 'modified', before: ['1', '2'], after: ['1'] })).toBe('步骤总表：确认时有 2 步，现在有 1 步');
  });
});

describe('变了哪里，不说错也不多说', () => {
  const m = design('agreed');
  const entries = m.bundle.report.requirements!.entries!;
  const guard = entries['holes.palm.A_l.guard'];
  const blank = { bore: null, reaches: null, ends: null, beyond: null, at: null };
  const text = (ref: string, before: unknown, after: unknown) => changeText(m, { ref, kind: 'modified', before, after });
  it('步骤总表整张没了、后来才写', () => {
    expect(text('plan', entries.plan, null)).toBe('步骤总表：确认时有 28 步，现在的说明里没有总表了');
    expect(text('plan', null, entries.plan)).toBe('步骤总表：确认时没写，现在写了 28 步');
  });
  it('确认时零件读不了：不说成孔改了', () => {
    expect(text('holes.palm.A_l.guard', { ...guard, ...blank }, guard)).toBe('「护板」孔：确认的时候这个零件读不了，指的是哪一段孔没人看过，要重新确认');
  });
  it('认不出是哪个圆孔：说一句，别的改动照说', () => {
    const lost = { ...guard, fit: 'slip', bore: 0, reaches: [], ends: null, beyond: null, at: [[0, 0, 0], [0, 0, 1]] };
    expect(text('holes.palm.A_l.guard', guard, lost)).toBe('「护板」孔：现在写的位置认不出是哪个圆孔；配合原来是紧配合，现在是滑配合');
  });
  it('现在零件读不了，但别的也改了：只说别的', () => {
    expect(text('holes.palm.A_l.guard', guard, { ...guard, ...blank, fit: 'slip' })).toBe('「护板」孔：配合原来是紧配合，现在是滑配合');
  });
  it('少穿一个孔，不连带说孔对不上；真偏了才说', () => {
    const s = entries['steps.14c'];
    const { 'palm.A_l.deck': _, ...off } = s.off_axis;
    expect(text('steps.14c', s, { ...s, through: s.through.slice(0, 2), off_axis: off })).not.toContain('对不对得上');
    expect(text('steps.14c', s, { ...s, off_axis: { ...s.off_axis, 'palm.A_l.deck': 3 } })).toContain('孔和销对不对得上改了');
  });
  it('还是认不出是哪个圆孔、位置又挪了：说位置改了', () => {
    const lost = { ...guard, bore: 0, reaches: [], ends: null, beyond: null, at: [[0, 0, 0], [0, 0, 1]] };
    expect(text('holes.palm.A_l.guard', lost, { ...lost, at: [[1, 0, 0], [1, 0, 1]] })).toBe('「护板」孔：孔的位置改了，确认时和现在写的位置都认不出是哪个圆孔');
  });
  it('买来的件改成打印件：文件没动，不说文件改了', () => {
    const { sha256: _, ...p } = entries['parts.servo_gr'];
    expect(text('parts.servo_gr', entries['parts.servo_gr'], { ...p, kind: 'printed' })).toBe('「夹爪舵机 SC09」：种类原来是买来的件，现在是打印件');
  });
  it('换了做法：只说做法，不把另一种做法才有的字段说成改了', () => {
    const s = entries['steps.14c'];
    expect(text('steps.14c', s, { action: 'place', part: s.part, secured_by: null })).toMatch(/：做法原来是插入，现在是放入$/);
    expect(text('steps.14a', { action: 'place', part: 'link_a_l', secured_by: null }, { action: 'state', part: null, installed: ['link_a_l'] })).not.toContain('靠什么固定');
  });
  it('确认记录里键的先后不同，不算改', () => {
    const flip = (o: any) => Object.fromEntries(Object.entries(o).reverse());
    expect(text('holes.palm.A_l.guard', flip({ ...guard, diameter: flip(guard.diameter) }), { ...guard, fit: 'slip' })).toBe('「护板」孔：配合原来是紧配合，现在是滑配合');
  });
  it('拿掉的零件，用文件名叫它，说清原来固定没固定', () => {
    const c = edit('agreed', (b) => {
      const was = { ...b.report.requirements.entries['before.14c'], old_clip: 'fixed' };
      b.report.baseline.status = 'changed';
      b.report.baseline.changes = [
        { ref: 'before.14c', kind: 'modified', before: was, after: b.report.requirements.entries['before.14c'] },
        { ref: 'parts.old_clip', kind: 'removed', before: { file: '旧线夹.step', kind: 'printed' }, after: null },
      ];
    });
    const [a, b] = c.agreed.changes.map((x) => changeText(c, x));
    expect(a).toContain('零件文件「旧线夹.step」原来是固定，现在是还没装');
    expect(b).toBe('零件文件「旧线夹.step」：确认过，现在的说明里没有了');
    // 没固定的左内连杆没变，不标成不一样
    expect(copy(c, '14c.fits')).toMatch(/「左内连杆」还没固定（不要改写成已固定）\n/);
  });
  it('拿掉的动作，用它装的零件叫它', () => {
    const c = edit('agreed', (b) => {
      b.report.baseline.status = 'changed';
      b.report.baseline.changes = [
        { ref: 'steps.99', kind: 'removed', before: { action: 'place', part: 'link_a_l' }, after: null },
        { ref: 'before.99', kind: 'removed', before: { palm: 'fixed' }, after: null },
      ];
    });
    expect(c.agreed.changes.map((x) => changeText(c, x))).toEqual([
      '装「左内连杆」的一个动作：确认过，现在的说明里没有了',
      '做装「左内连杆」的那个动作之前，哪些件固定着：确认过，现在的说明里没有了',
    ]);
  });
});

describe('确认过的步骤从说明里拿掉了', () => {
  // 引擎把它补在 plan.steps 最后，记未查
  const dropped = (id: string) => edit('agreed_then_fix_slip_boss', (b) => {
    const steps = b.report.plan.steps;
    b.report.requirements.entries.plan = b.report.requirements.entries.plan.filter((x: string) => x !== id);
    b.report.plan.steps = [...steps.filter((s: any) => s.id !== id), { id, name: '', desc: '', actions: [], conclusion: '未查', reason: '基准里有，这次的说明里没有' }];
  });
  it('别的步骤编号不变，这一步还在，写明没查', () => {
    const m = dropped('9');
    expect(m.steps.map((s) => s.n)).toEqual(Array.from({ length: 28 }, (_, i) => i + 1));
    expect(m.issues.every((i) => i.step === 14)).toBe(true);
    expect(m.steps[8]).toMatchObject({ checked: false, mark: 'unchecked', name: '确认过的步骤，说明里没有了' });
    expect(m.steps[8].conclusion).toBe('未查：确认过的要求里有这一步，这次的说明里没有');
  });
});

describe('没写完整计划，拿掉的步骤又不是数字编号', () => {
  it('留下的步骤还叫原来的号', () => {
    const m = edit('agreed_then_fix_slip_boss', (b) => {
      b.report.requirements.entries.plan = null;
      b.report.plan = { known: false, steps: [b.report.plan.steps[13], ...['x', '15'].map((id) => ({ id, name: '', actions: [], conclusion: '未查', reason: '基准里有，这次的说明里没有' }))] };
    });
    expect(m.steps.map((s) => s.n)).toEqual([14, 15, 16]);
    expect(m.issues.every((i) => i.step === 14)).toBe(true);
  });
});

describe('确认记录被手工写成别的东西', () => {
  it.each(['parts.palm', 'steps.14c', 'before.14c', 'holes.palm.A_l.guard', 'limits', 'plan'])('%s 写成一个词，页面照样打得开', (ref) => {
    const m = edit('agreed', (b) => {
      b.report.baseline.status = 'changed';
      b.report.baseline.changes = [{ ref, kind: 'modified', before: 'x', after: b.report.requirements.entries[ref] }, { ref: 'tools.hex_1p5', kind: 'removed', before: 'x', after: null }];
    });
    const { container } = render(<Verdict model={m} step={14} />);
    expect(container.querySelectorAll('.verdict-changes li')).toHaveLength(2);
    for (const i of m.issues) expect(copyText(m, i)).not.toMatch(/undefined|\[object/);
  });
});

describe('复制给 AI：带上不许改的要求', () => {
  it('咬多深没写的是引擎默认的，说明那是估的；自己写的不说', () => {
    const m = design('agreed');
    expect(askedOf(m, ['limits']).join()).toContain('齿咬进去至少：1.7 个模数（引擎默认的，是估的）');
    const own = edit('agreed', (b) => { b.assembly.rules = { gear_min_depth_coef: 2 }; b.report.requirements.entries.limits.gear_min_depth_coef = 2; });
    expect(askedOf(own, ['limits']).join()).toMatch(/齿咬进去至少：2 个模数(?!（)/);
    // 确认时自己写了 2，后来删掉：2 是人定的
    const changed = { ...m, agreed: { ...m.agreed, state: 'changed', changes: [{ ref: 'limits', kind: 'modified', before: { gear_min_depth_coef: 2 }, after: { gear_min_depth_coef: 1.7 } }] } } as unknown as Model;
    expect(askedOf(changed, ['limits']).join()).toMatch(/齿咬进去至少：2 个模数（现在/);
  });
  it('确认的就是没写的，也说：不要补写', () => {
    expect(copy(design('agreed'), '14a.path')).toContain('靠什么固定：没写（不要补写）');
    expect(copy(design('original'), '14a.path')).not.toContain('没写');
  });
  it('日期和引擎的第一行一样', () => {
    const t = copy(design('agreed'));
    expect(new Set(t.match(/\d{4}-\d\d-\d\d/g))).toHaveLength(1);
  });
  it('没确认过：说清还没确认，也叫它别靠改要求过关', () => {
    const t = copy(design('original'));
    expect(t).toContain('【不许改的要求】\n装配要求（怎么配合、怎么固定、分几步）还没人确认，结果只供参考，不算通过。\n');
    expect(t).toContain('下面这些不要为了让检查通过去改');
    expect(t).toContain('「护板」孔，所在零件：「手掌 v3」，配合：紧配合');
    expect(t).toMatch(/买来的件和标准件，形状和尺寸不能改：.*「夹爪舵机 SC09」/);
  });
  it('锁定了：说清谁确认的', () => {
    const t = copy(design('agreed'));
    expect(t).toContain('装配要求已锁定：「测试」');
    expect(t).toContain('下面这些有人确认过，不要改');
    expect(t).not.toContain('和确认过的不一样');
  });
  it('变过：哪里变了也带上，就算这一条没用到', () => {
    const t = copy(design('agreed_then_fix_slip_boss'), '14b.locating');
    expect(t).toContain('不要接着往这个方向改：\n- 「护板」孔：配合原来是紧配合，现在是滑配合');
  });
  it('变过的，列确认时的那个，不把改后的当成不许改的', () => {
    const t = copy(design('agreed_then_fix_slip_boss'), '14c.fits');
    expect(t).toMatch(/「护板」孔，.*配合：紧配合.*（现在的说明和这不一样）/);
    expect(t).not.toContain('配合：滑配合，用途：左 A 销上端');
  });
  it('后来加的没人确认过，不列进不许改', () => {
    const m = edit('agreed', (b) => {
      b.report.baseline.status = 'changed';
      b.report.baseline.changes = [{ ref: 'limits', kind: 'added', before: null, after: {} }];
    });
    expect(copy(m, '14c.fits').match(/【不许改的要求】[\s\S]*?下面几处/)![0]).not.toContain('检查用的界限');
  });
  it('工具没写名字，不说成说明里没有', () => {
    const t = copy(edit('agreed', (b) => { delete b.assembly.tools.hex_1p5.label; }), '14c.entry');
    expect(t).toContain('拆卸工具：一种没写名字的工具');
    expect(t).not.toMatch(/说明里没有的|hex_/);
  });
  it('只列这一条用到的，打印件不算不能改', () => {
    const t = copy(design('original'), '14c.sight');
    const part = t.match(/【不许改的要求】[\s\S]*?\n\n/)![0];
    expect(part).not.toContain('检查用的界限');
    expect(part).not.toMatch(/不能改：.*手掌/);
  });
});

describe('对比页也看得出', () => {
  beforeEach(() => {
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ width: 1440, height: 900, top: 0, bottom: 900, left: 0, right: 1440 } as DOMRect);
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });
  const show = (l: Model, r: Model) => render(<Compare compare={stubCompare(l, r)} left={l} right={r} issueId={null} />).container;
  it('一版锁定、一版变过，各说各的', () => {
    const [l, r] = [...show(design('agreed'), design('agreed_then_fix_slip_boss')).querySelectorAll('.pane-card')].map((x) => x.textContent);
    expect(l).toContain('要求已锁定');
    expect(l).not.toContain(NOT_PASS);
    expect(r).toContain('确认的有 1 处不一样，要重新确认，' + NOT_PASS);
  });
  it('都锁定、但不是同一份，要说', () => {
    const other = edit('agreed', (b) => { b.report.fingerprints.baseline = 'x'; });
    expect(show(design('agreed'), other).querySelector('.compare-cover')!.textContent).toContain('两版各自锁定了要求，但不是同一份');
  });
});
