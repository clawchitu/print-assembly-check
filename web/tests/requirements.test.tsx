// 要求有没有人确认过。数据是真引擎出的：没确认、确认过没变、确认后改了护板的配合、确认记录坏了
import { cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { copyText } from '../src/model/copy';
import { type Model, buildModel } from '../src/model/model';
import { changeText } from '../src/model/requirements';
import type { Bundle, Change } from '../src/model/types';
import { Compare } from '../src/pages/Compare';
import { Verdict } from '../src/ui/Verdict';
import { design, designBundle } from './fixtures';

const NOT_PASS = '结果只供参考，不算通过';
const copy = (m: Model, id = '14c.press') => copyText(m, m.issues.find((i) => i.id === id)!);
const edit = (name: string, fn: (b: any) => void) => {
  const b: Bundle = structuredClone(designBundle(name));
  fn(b);
  return buildModel(b);
};

describe('页面上看得出要求确认没确认', () => {
  it.each([
    ['original', '零件尺寸和要求还没确认', true],
    ['agreed', '要求已锁定：「测试」在 ', false],
    ['agreed_then_fix_slip_boss', '要求变过：和确认过的有 1 处不同', true],
    ['agreed_record_broken', '要求的确认记录坏了或被改过', true],
  ])('%s', (name, says, warns) => {
    const { container } = render(<Verdict model={design(name)} step={14} />);
    const line = container.querySelector('.verdict-base')!.textContent!;
    expect(line).toContain(says);
    expect(line.includes(NOT_PASS)).toBe(warns);
  });
  it('锁定了也不说通过，没查的照样写', () => {
    const { container } = render(<Verdict model={design('agreed')} step={14} />);
    expect(container.textContent).toContain('其余 27 步未查');
    expect(container.querySelector('.verdict-base')!.textContent).not.toContain('通过');
  });
  it('变过的，列得出哪里变了', () => {
    const { container } = render(<Verdict model={design('agreed_then_fix_slip_boss')} step={14} />);
    expect([...container.querySelectorAll('.verdict-changes li')].map((x) => x.textContent)).toEqual(['「护板」孔：配合从紧配合改成滑配合']);
  });
});

describe('变了哪里，写成人话', () => {
  const m = design('agreed');
  const entries = m.bundle.report.requirements!.entries!;
  const text = (ref: string, patch: object, kind = 'modified') =>
    changeText(m, { ref, kind, before: kind === 'added' ? null : entries[ref], after: kind === 'removed' ? null : { ...entries[ref], ...patch } } as Change);
  it.each([
    ['holes.palm.A_l.guard', { bore: 2, reaches: [2] }, '「护板」孔：指的是哪一段孔改了'],
    ['holes.palm.A_l.guard', { part: 'link_a_l' }, '「护板」孔：所在零件从「手掌 v3」改成「左内连杆」'],
    ['steps.14c', { through: ['palm.A_l.guard'] }, '要穿过的孔从「护板」、「左内连杆」、「顶板」改成「护板」'],
    ['steps.14c', { direction: [1, 0, 0] }, '插入的方向改了'],
    ['before.14c', { link_a_l: 'fixed' }, '「左内连杆」从没固定改成固定'],
    ['limits', { slip_max_clearance: 0.6 }, '配合松紧的界限：滑配合的间隙最多从0.4 mm改成0.6 mm'],
    ['tools.hex_1p5', { reach: { value: 60, source: 'measured', range: null } }, '能伸多长从40（30～50），估的改成60，实测'],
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
    expect(changeText(m, { ref: 'plan', kind: 'modified', before: ['1', '2'], after: ['1'] })).toBe('步骤总表：原来 2 步，现在 1 步');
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

describe('复制给 AI：带上不许改的要求', () => {
  it('没确认过：说清还没确认，也叫它别靠改要求过关', () => {
    const t = copy(design('original'));
    expect(t).toContain('【不许改的要求】\n零件尺寸和要求还没确认，结果只供参考，不算通过。\n');
    expect(t).toContain('不要靠改下面这些让检查通过');
    expect(t).toContain('「护板」孔：所在零件 「手掌 v3」，配合 紧配合');
    expect(t).toMatch(/买来的件和标准件，形状和尺寸不能改：.*「夹爪舵机 SC09」/);
  });
  it('锁定了：说清谁确认的', () => {
    const t = copy(design('agreed'));
    expect(t).toContain('要求已锁定：「测试」');
    expect(t).toContain('下面这些不要改：');
    expect(t).not.toContain('和确认过的不同');
  });
  it('变过：哪里变了也带上，就算这一条没用到', () => {
    const t = copy(design('agreed_then_fix_slip_boss'), '14b.locating');
    expect(t).toContain('和确认过的不同：\n- 「护板」孔：配合从紧配合改成滑配合');
  });
  it('只列这一条用到的，打印件不算不能改', () => {
    const t = copy(design('original'), '14c.sight');
    const part = t.match(/【不许改的要求】[\s\S]*?\n\n/)![0];
    expect(part).not.toContain('配合松紧的界限');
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
  const show = (l: Model, r: Model) => render(<Compare left={l} right={r} issueId={null} />).container;
  it('一版锁定、一版变过，各说各的', () => {
    const [l, r] = [...show(design('agreed'), design('agreed_then_fix_slip_boss')).querySelectorAll('.pane-card')].map((x) => x.textContent);
    expect(l).toContain('要求已锁定');
    expect(l).not.toContain(NOT_PASS);
    expect(r).toContain('要求变过：和确认过的有 1 处不同，' + NOT_PASS);
  });
  it('都锁定、但不是同一份，要说', () => {
    const other = edit('agreed', (b) => { b.report.fingerprints.baseline = 'x'; });
    expect(show(design('agreed'), other).querySelector('.compare-cover')!.textContent).toContain('两版各自锁定了要求，但不是同一份');
  });
});
