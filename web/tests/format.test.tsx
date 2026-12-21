// 引擎格式里容易读错的地方：编号的写法、什么算查过、两版对不对得齐。
import { cleanup, render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { comparePairs, incomparable, requirementNotice, requirementChanges } from '../src/model/compare';
import { buildModel, uncheckedSteps } from '../src/model/model';
import { headline } from '../src/model/verdict';
import { Compare } from '../src/pages/Compare';
import { conclude, design, designBundle, sampleBundle } from './fixtures';

vi.mock('../src/pages/Stage', () => ({ default: () => null }));
afterEach(cleanup);
const edit = (fn: (b: any) => void = () => {}) => { const b: any = structuredClone(sampleBundle('原样')); fn(b); return buildModel(b); };

it('前一步的销多穿一个孔，后面变通过也不算解决', () => {
  const pin = (through: string[]) => (b: any) => b.assembly.steps.splice(1, 0, { id: '13a', action: 'insert', part: 'pin_al', title: '前一根销', through });
  const l = edit(pin(['palm.A_l.guard']));
  const r = edit((b) => { pin(['palm.A_l.guard', 'link_a_l.A'])(b); b.report.items.find((i: any) => i.id === '14c.entry').status = 'pass'; });
  const pairs = comparePairs(l, r, 14);
  expect(pairs.find((p) => p.id === '14c.entry')!.group).toBe('changed');
  expect(requirementNotice(requirementChanges(l, r), pairs)).not.toContain('没有影响');
});

it('一步里条条都未查，和引擎一样不算查过，结果还看得到', () => {
  const m = edit((b) => {
    for (const i of b.report.items) i.status = 'unchecked';
    conclude(b, 14, '还不能下结论：左内连杆放入路线等 12 项没查');
    b.report.plan.steps[13].reason = '每一条都是未查';
  });
  expect(uncheckedSteps(m)).toBe(28);
  expect(headline(m, 14)).toBe('还不能下结论：左内连杆放入路线等 12 项没查');
  expect(m.issues).toHaveLength(12);
});

describe('编号', () => {
  const plan = (ids: string[], first: string, actions = ['14a', '14b', '14c']) => edit((b) => {
    b.report.plan = { known: false, steps: ids.map((id, i) => ({ id, name: `步骤 ${i}`, actions: i ? actions : [], conclusion: i ? '' : '未查', reason: i ? null : `这次只查了第 ${ids[1]} 步，没选这一步` })) };
    for (const i of b.report.items) i.plan_step = ids[1];
    b.report.verdict.first_line = first;
  });
  it.each([['从 0 编', ['0', '1']], ['用字母编', ['base', 'link']]])('%s：引擎句子里的步号和页面一致', (_n, ids) => {
    const m = plan(ids, `查了 1 步（第 ${ids[1]} 步）`);
    expect(m.firstLine).toBe('查了 1 步（第 2 步）');
    expect(headline(m, 1)).toBe('未查：这次没选这一步');
    expect(m.issues.every((i) => i.step === 2)).toBe(true);
  });
  it('步骤和动作同名：不拼成「第 动作 1 步」', () => {
    const m = plan(['13', '14a'], '查了 1 步（第 14a 步），其中第 14a 步只查了 14b', ['14a', '14b', '14c']);
    expect(m.firstLine).toBe('查了 1 步（第 2 步），其中第 2 步只查了动作 2');
  });
  it('零件没写名字，结论照抄，另外说明这是代号', () => {
    const m = edit((b) => { delete b.assembly.parts.palm.label; conclude(b, 14, '销被 palm 挡住，装不上'); });
    expect(headline(m, 14)).toBe('销被 palm 挡住，装不上');
    expect(m.codeNames).toBe(true);
    expect(edit().codeNames).toBe(false);
  });
});

describe('对比', () => {
  it('每一步都查全了，也要写还没确认', () => {
    const one = () => edit((b) => {
      b.report.plan.steps = [b.report.plan.steps[13]];
      for (const i of b.report.items) i.status = 'pass';
    });
    const { container } = render(<Compare left={one()} right={one()} issueId={null} />);
    expect(container.querySelector('.compare-cover')!.textContent).toBe('装配要求（怎么配合、怎么固定、分几步）还没人确认，结果只供参考，不算通过');
  });
  it('两份报告写的是同一个版本名，就按左右叫', () => {
    const by = () => edit((b) => { delete b.version; });
    const { container } = render(<Compare left={by()} right={by()} issueId={null} />);
    expect(container.textContent).toContain('左边那版');
    expect(container.textContent).toContain('右边那版');
  });
  it('说明的写法版本、步骤编号对不上，不能比，原因各说各的', () => {
    expect(incomparable(design('legacy_v1'), design('original'))).toContain('装配说明的写法版本不一样');
    const more = structuredClone(designBundle('original'));
    more.report.plan!.steps.splice(3, 0, { id: '3b', name: '新加的一步' });
    expect(incomparable(design('original'), buildModel(more))).toContain('两版的步骤不一样');
  });
});
