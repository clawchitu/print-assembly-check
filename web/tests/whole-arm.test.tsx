// 查了整套的报告：每步一行的总览、没查的按原因合、一组没查的在 3D 里指哪里。
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { buildModel, issuesOf, markOf } from '../src/model/model';
import { hasOverview, overviewOf } from '../src/model/overview';
import { buildScene, wholeScene } from '../src/model/scene';
import type { RawItem } from '../src/model/types';
import { byReason } from '../src/model/unchecked';
import { StepTable } from '../src/ui/AllSteps';
import { IssueList } from '../src/ui/IssueList';
import { WholeVerdict } from '../src/ui/Verdict';
import samples from '../public/reports/samples.json';
import { arm, item } from './arm';
import { sample } from './fixtures';

afterEach(cleanup);

const names = (s: { parts: { name: string }[] }) => s.parts.map((p) => p.name);
const five = () => buildModel(arm([
  item('1b.pin', '1b', '1', 'unchecked', { reason: '孔径是估的' }), item('1b.fits', '1b', '1', 'unchecked', { reason: '孔径是估的' }), item('1b.entry', '1b', '1', 'unchecked', { reason: '看不见' }),
  item('1b.sight', '1b', '1', 'unchecked', { reason: '视线本轮不做（第二轮做）' }), item('1b.print_fit', '1b', '1', 'unchecked', { reason: '没有同机同料的试片数据，只报了设计值' }), item('1a.final_clear', '1a', '1', 'pass'),
  item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', summary: '被手臂挡住' }), item('2a.final_clear', '2a', '2', 'pass'),
  item('3a.plug', '3a', '3', 'pass'), item('3a.sight', '3a', '3', 'unchecked', { reason: '视线本轮不做（第二轮做）' }),
  item('5a.path', '5a', '5', 'pass'),
]));

describe('总览', () => {
  it('五种分得开；只剩引擎不查的两样时说清楚，仍是未查', () => {
    const rows = overviewOf(five());
    expect(rows.map((r) => r.kind)).toEqual(['gap', 'fail', 'rest', 'none', 'pass']);
    expect(rows[2].step.mark).toBe('unchecked');
    expect(rows.map((r) => r.why)).toEqual(['孔径是估的', 'path：被手臂挡住', '能查的都通过，只剩视线 1 条，这一版引擎不查', '装配说明里没有这一步的做法', '这一步检查全部通过']);
    expect(rows[0].share).toBe('没查的 5 条里有 2 条');
  });
  it('画出来的勾只有通过的那一步，和各行里「通过几条」的数', () => {
    const { container } = render(<StepTable model={five()} step={null} onStep={() => {}} />);
    const mark = (n: number) => container.querySelectorAll('.all-steps li')[n].querySelector('button > svg')!.getAttribute('data-mark');
    expect([0, 1, 2, 3, 4].map(mark)).toEqual(['unchecked', 'cannot_assemble', 'unchecked', 'unchecked', 'pass']);
    fireEvent.click(screen.getByRole('button', { name: '不通过' }));
    expect(container.querySelectorAll('.all-steps li')).toHaveLength(1);
    expect(screen.getByText(/另有 3 步没查或没查全/)).toBeTruthy();
  });
  it('只剩引擎不查的两样的那一行，写的是「未查」，不是「通过」', () => {
    const { container } = render(<StepTable model={five()} step={null} onStep={() => {}} />);
    expect([...container.querySelectorAll('.all-steps li')].map((li) => li.querySelector('.all-steps-name + span')!.textContent)).toEqual(['没查全', '装不上', '未查', '没查', '通过']);
  });
  it('有结果的条条都过，但有动作一条结果都没有：是没查全', () => {
    const passed = item('1b.path', '1b', '1', 'pass');
    const sight = item('1b.sight', '1b', '1', 'unchecked', { reason: '视线本轮不做（第二轮做）' });
    for (const list of [[passed], [passed, sight]]) {
      const [row] = overviewOf(buildModel(arm(list)));
      expect([row.kind, row.step.mark]).toEqual(['gap', 'unchecked']);
    }
  });
  it('不通过的那句说得出是哪里：只有类别、只说「被挡住」、只查了一个动作的，都接上最重那条', () => {
    const why = (conclusion: string) => {
      const b = arm([item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', summary: '还差 7 mm' })]);
      b.report.plan!.steps[1].conclusion = conclusion;
      return overviewOf(buildModel(b))[1].why;
    };
    expect(['装不上', '被挡住，装不上；另有 3 项没查', '难装，装上后拆不出', ''].map(why)).toEqual(Array(4).fill('path：还差 7 mm'));
    expect(why('装不上（只查了动作 2a）')).toBe('path：还差 7 mm（只查了动作 1）');
    expect(why('手掌被手臂挡住，装不上；另有 3 项没查')).toBe('手掌被手臂挡住，装不上');
  });
  it('整套的结论：每种几步，记号和总览里一样，没查的不画勾', () => {
    const { container } = render(<WholeVerdict model={five()} />);
    expect([...container.querySelectorAll('.verdict-whole .tally')].map((t) => [t.textContent!.trim(), t.querySelector('svg')!.getAttribute('data-mark')])).toEqual([
      ['不通过 1', 'fail'], ['没查全 1', 'unchecked'], ['只剩视线、打印后松紧没查 1', 'unchecked'], ['没查 1', 'unchecked'], ['通过 1', 'pass'],
    ]);
  });
  it('件名里有换行：总览照样打得开，那句话还在', () => {
    const b = arm([item('1a.path', '1a', '1', 'pass'), item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', summary: '碰到支架' })]);
    b.report.plan!.steps[1].conclusion = 'USB-C\n线的插头被支架挡住，装不上；另有 37 项没查';
    const row = overviewOf(buildModel(b))[1];
    expect(row).toMatchObject({ kind: 'fail', why: 'USB-C\n线的插头被支架挡住，装不上' });
  });
  it('引擎会查视线了、因为缺东西才没查的：照实写原因，不说成「引擎不查」', () => {
    const row = overviewOf(buildModel(arm([item('3a.plug', '3a', '3', 'pass'), item('3a.sight', '3a', '3', 'unchecked', { reason: '缺了镜子的模型' }), item('5a.path', '5a', '5', 'pass')])))[2];
    expect(row).toMatchObject({ kind: 'gap', why: '缺了镜子的模型', share: '' });
  });
  it('只查了一步的不进总览', () => {
    expect(hasOverview(five())).toBe(true);
    expect(hasOverview(sample('原样'))).toBe(false);
  });
});

describe('没查的按原因合', () => {
  it('同一句原因合成一行，条数多的在前，引擎不查的两样放最后', () => {
    const m = five();
    expect(byReason(m, issuesOf(m, 1)).map((r) => [r.text, r.issues.length, r.never])).toEqual([['孔径是估的', 2, false], ['看不见', 1, false], ['视线、打印后松紧，这一版引擎不查', 2, true]]);
  });
  it('只差在是第几个的算同一句，数不一样的不算', () => {
    const say = (reason: string, k: number) => item(`1b.x${k}`, '1b', '1', 'unchecked', { reason });
    const b = arm([say('螺丝 1 的头是估的', 1), say('螺丝 2 的头是估的', 2), say('还差 1 mm', 3), say('还差 2 mm', 4)]);
    for (const k of [1, 2]) b.assembly.parts[`s#${k}`] = { label: `螺丝 ${k}`, kind: 'standard' };
    const m = buildModel(b);
    expect(byReason(m, m.issues).map((r) => [r.text, r.issues.length])).toEqual([['螺丝的头是估的', 2], ['还差 1 mm', 1], ['还差 2 mm', 1]]);
  });
  it('一组的牌子：每个件指一次，写明没查，多的只报个数；说到的件在别的一摊上也画出来', () => {
    const on = (id: string, step: string, part: string) => item(id, step, '1', 'unchecked', { reason: '销不是整根圆的', subject: { part } });
    const b = arm([on('1b.a', '1b', 'screw'), on('1b.b', '1b', 'screw'), on('1c.a', '1c', 'board')]);
    b.assembly.steps.splice(3, 0, { id: '1c', action: 'hold', title: '扶板', part: 'board' } as never);
    const g = (m = buildModel(b)) => ({ m, list: byReason(m, m.issues)[0].issues });
    const { m, list } = g();
    const s = buildScene(m, 1, Math.max(...list.map((i) => i.action)), list);
    expect(s.labels.map((l) => l.lines)).toEqual([['螺丝', '没查'], ['转接板', '没查']]);
    expect(names(s)).toEqual(expect.arrayContaining(['screw', 'board']));
    b.report.items.push(on('1a.a', '1a', 'palm'), on('1a.b', '1a', 'washer'));
    const four = g();
    expect(buildScene(four.m, 1, 2, four.list).labels.map((l) => l.lines[1])).toEqual(['没查', '没查', '没查，还有 1 个件一样']);
  });
  it('原话不完全一样才合的，展开后各写各的', () => {
    const b = arm([1, 2].map((k) => item(`1b.x${k}`, '1b', '1', 'unchecked', { reason: `被螺丝 ${k} 挡住，算不了`, subject: { part: 'screw' } })));
    for (const k of [1, 2]) b.assembly.parts[`s#${k}`] = { label: `螺丝 ${k}`, kind: 'standard' };
    const m = buildModel(b);
    const { container } = render(<IssueList model={m} step={1} openId="1b.x2" group={m.issues} onOpen={() => {}} onGroup={() => {}} />);
    expect(container.textContent).toContain('没查的原因：被螺丝挡住，算不了');
    expect(container.querySelector('.unchecked-each')!.textContent).toContain('被螺丝 2 挡住，算不了');
  });
  it('点一行选中这一组，点单独一条就展开它', () => {
    const m = five();
    const got: unknown[] = [];
    render(<IssueList model={m} step={1} openId={null} onOpen={(i) => got.push(i?.id)} onGroup={(g) => got.push(g?.map((i) => i.id))} />);
    fireEvent.click(screen.getByText('没查的原因：孔径是估的'));
    fireEvent.click(screen.getByText('没查的原因：看不见'));
    expect(got).toEqual([['1b.pin', '1b.fits'], '1b.entry']);
  });
});

describe('以后新加的检查，页面不认识也照样显示', () => {
  // 编号写法、说的数、判的界限都是现在没有的
  const extra = (status: string, more: Partial<RawItem> = {}) =>
    item('1a.held_by_new', '1a', '1', status, {
      title: '以后才有的检查：靠什么留住', summary: '手掌只靠一处摩擦', details: { ways: [{ part: 'arm', how: 'x' }], odd: null }, subject: { part: 'palm' },
      measurements: [{ key: 'some_new_key', label: '卡住多深', value: 0.4, unit: 'mm', source: 'some_new_source' }],
      limits: [{ key: 'some_new_limit', label: '至少要', op: '>=', value: 0.5, unit: 'mm' }], ...more,
    } as Partial<RawItem>);
  it.each([
    ['fail', 'other', 'fail', '手掌只靠一处摩擦'], ['pass', 'pass', 'gap', '手掌只靠一处摩擦'],
    ['unchecked', 'unchecked', 'none', '没写靠什么留住'], ['maybe', 'unchecked', 'none', '引擎给了一个这个页面不认识的结果，按未查算'],
  ])('结果是 %s', (status, mark, kind, text) => {
    const m = buildModel(arm([extra(status, status === 'unchecked' ? { reason: '没写靠什么留住' } : {}), item('1b.fits', '1b', '1', 'unchecked', { reason: '孔径是估的' })]));
    const i = m.issues[0];
    expect(markOf(i)).toBe(mark);
    expect(overviewOf(m)[0].kind).toBe(kind);
    const { container } = render(<IssueList model={m} step={1} openId={i.id} onOpen={() => {}} onGroup={() => {}} />);
    if (mark === 'pass') for (const b of screen.getAllByText(/通过/)) fireEvent.click(b);
    expect(container.textContent).toContain('以后才有的检查');
    expect(container.textContent).toContain(text);
    expect(container.textContent).not.toMatch(/undefined|NaN|some_new|held_by/);
    const s = buildScene(m, 1, 1, i);
    expect(s.labels).toHaveLength(1);
    expect(s.frame).toContain('palm');
  });
});

describe.each(samples.map((s) => [s.name] as const))('样例「%s」', (name) => {
  const m = sample(name);
  it('每一步都有一句原因；整套画得出来', () => {
    for (const r of overviewOf(m)) expect(r.why, String(r.step.n)).not.toBe('');
    expect(wholeScene(m).parts.length).toBeGreaterThan(0);
  });
});
