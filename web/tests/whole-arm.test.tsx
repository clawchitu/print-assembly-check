// 查了整套的报告：每步一行的总览、没查的按原因合、一组没查的在 3D 里指哪里。
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { copyText } from '../src/model/copy';
import { goneSteps, otherStep, readCompare } from '../src/model/compare';
import { type Model, buildModel, issuesOf, markOf } from '../src/model/model';
import { hasOverview, overviewOf } from '../src/model/overview';
import { buildScene, wholeScene } from '../src/model/scene';
import type { RawItem } from '../src/model/types';
import { byReason } from '../src/model/unchecked';
import { Compare } from '../src/pages/Compare';
import { StepTable } from '../src/ui/AllSteps';
import { IssueList } from '../src/ui/IssueList';
import { Verdict, WholeVerdict } from '../src/ui/Verdict';
import samples from '../public/reports/samples.json';
import { arm, item } from './arm';
import { sample, sampleBundle, sampleCompare, stubCompare } from './fixtures';

/** 两格 3D 收到的说明：画的是第几步 */
const drawn = vi.hoisted(() => ({ labels: [] as string[] }));
vi.mock('../src/pages/Stage', () => ({ default: (p: any) => (drawn.labels.push(p.label), null) }));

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
    expect(rows.map((r) => r.why)).toEqual(['孔径是估的', 'path：被手臂挡住', '能查的都没问题，只剩视线 1 条，这一版引擎不查', '装配说明里没有这一步的做法', '这一步检查全部通过']);
    expect(rows[0].share).toBe('没查的 5 条里有 2 条');
  });
  it('画出来的勾只有通过的那一步，和各行里「通过几条」的数', () => {
    const { container } = render(<StepTable model={five()} step={null} onStep={() => {}} />);
    const mark = (n: number) => container.querySelectorAll('.all-steps li')[n].querySelector('button > svg')!.getAttribute('data-mark');
    expect([0, 1, 2, 3, 4].map(mark)).toEqual(['cannot_assemble', 'unchecked', 'unchecked', 'unchecked', 'pass']);
    // 不通过的排最前，每一行还写着自己是第几步
    expect([...container.querySelectorAll('.all-steps-n')].map((e) => e.textContent)).toEqual(['2', '1', '3', '4', '5']);
    fireEvent.click(screen.getByRole('button', { name: '有问题' }));
    expect(container.querySelectorAll('.all-steps li')).toHaveLength(1);
    expect(screen.getByText(/另有 3 步没查或没查完/)).toBeTruthy();
  });
  it('只剩引擎不查的两样的那一行，写的是「未查」，不是「通过」', () => {
    const { container } = render(<StepTable model={five()} step={null} onStep={() => {}} />);
    expect([...container.querySelectorAll('.all-steps li')].map((li) => li.querySelector('.all-steps-name + span')!.textContent)).toEqual(['装不上', '没查完', '没查完', '没查', '能装']);
  });
  it('有结果的条条都过，但有动作一条结果都没有：是只查了一部分', () => {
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
      ['有问题 1', 'fail'], ['没查完 1', 'unchecked'], ['只剩视线、打印后松紧没查 1', 'unchecked'], ['没查 1', 'unchecked'], ['能装 1', 'pass'],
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
    const on = (id: string, step: string, part: string) => item(id, step, '1', 'unchecked', { reason: '尺寸没写', subject: { part } });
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
    expect(container.textContent).toContain('为什么没查：被螺丝挡住，算不了');
    expect(container.querySelector('.unchecked-each')!.textContent).toContain('被螺丝 2 挡住，算不了');
  });
  it('点一行选中这一组，点单独一条就展开它', () => {
    const m = five();
    const got: unknown[] = [];
    render(<IssueList model={m} step={1} openId={null} onOpen={(i) => got.push(i?.id)} onGroup={(g) => got.push(g?.map((i) => i.id))} />);
    fireEvent.click(screen.getByText('为什么没查：孔径是估的'));
    fireEvent.click(screen.getByText('为什么没查：看不见'));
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
    ['unchecked', 'unchecked', 'none', '没写靠什么留住'], ['maybe', 'unchecked', 'none', '引擎给了一个这个页面不认识的结果，按没查算'],
  ])('结果是 %s', (status, mark, kind, text) => {
    const m = buildModel(arm([extra(status, status === 'unchecked' ? { reason: '没写靠什么留住' } : {}), item('1b.fits', '1b', '1', 'unchecked', { reason: '孔径是估的' })]));
    const i = m.issues[0];
    expect(markOf(i)).toBe(mark);
    expect(overviewOf(m)[0].kind).toBe(kind);
    const { container } = render(<IssueList model={m} step={1} openId={i.id} onOpen={() => {}} onGroup={() => {}} />);
    if (mark === 'pass') for (const b of screen.getAllByText(/没问题的/)) fireEvent.click(b);
    expect(container.textContent).toContain('以后才有的检查');
    expect(container.textContent).toContain(text);
    expect(container.textContent).not.toMatch(/undefined|NaN|some_new|held_by/);
    const s = buildScene(m, 1, 1, i);
    expect(s.labels).toHaveLength(1);
    expect(s.frame).toContain('palm');
  });
});

describe('同一个号在两版里是两件事', () => {
  const plan = (list: string[], status = 'fail'): Model => {
    const b = arm([item('1b.path', '1b', '1', status, status === 'fail' ? { category: 'cannot_assemble' } : {}), item('2a.path', '2a', '2', status, status === 'fail' ? { category: 'cannot_assemble' } : {})]);
    b.report.plan!.steps.forEach((s, i) => (s.name = list[i]));
    return buildModel(b);
  };
  const [old, now] = [plan(['甲', '乙', '丙', '丁', '戊']), plan(['甲', '丙', '丁', '新', '己'], 'pass')];
  it('说得出原来叫什么、同名的在第几步；只改了叫法的还是同一步；新版没有的不丢', () => {
    expect([1, 2, 3, 4, 5].map((n) => otherStep(old, now, n))).toEqual([null, { from: { n: 2, name: '乙' }, at: 3 }, { from: { n: 3, name: '丙' }, at: 4 }, { from: { n: 4, name: '丁' } }, null]);
    expect(goneSteps(old, now)).toEqual([2]);
  });
  it('这一步不拿引擎按编号对出来的「解决了」给人看，写明不是同一件事', async () => {
    const { container } = render(<Compare compare={stubCompare(old, now)} left={old} right={now} issueId={null} />);
    fireEvent.click(screen.getByRole('button', { name: '第 2 步 不是同一步' }));
    expect(container.querySelector('.pairs')!.textContent).toMatch(/^两版的第 2 步不是同一件事。原来的第 2 步是「乙」。「丙」原来是第 3 步。/);
    expect(container.querySelector('.pairs [data-mark="pass"]')).toBeNull();
    expect(screen.getByRole('button', { name: '第 1 步 没查' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '原来的第 2 步 新版没有' }));
    expect(container.querySelector('.step-head h2')!.textContent).toBe('原来的第 2 步　乙');
  });
});

describe('步骤多的时候', () => {
  /** 每一项是［步骤名，结果］；步骤号就是第几个 */
  const kit = (list: [string, string][]): Model => {
    const b: any = structuredClone(arm());
    b.report.items = list.map(([, status], i) => item(`${i + 1}a.path`, `${i + 1}a`, String(i + 1), status, status === 'fail' ? { category: 'cannot_assemble' } : {}));
    b.report.plan.steps = list.map(([name], i) => ({ id: String(i + 1), name, actions: [`${i + 1}a`], conclusion: '写了' }));
    b.assembly.steps = [];
    return buildModel(b);
  };
  const ok = (names: string): [string, string][] => [...names].map((n) => [n, 'pass']);
  const show = (old: Model, now: Model, more = {}) => render(<Compare compare={stubCompare(old, now, more)} left={old} right={now} issueId={null} />).container;
  const folded = (c: HTMLElement) => [...c.querySelectorAll('.step-pick details button')].map((b) => b.textContent);
  const step = (name: string) => fireEvent.click(screen.getByRole('button', { name }));

  it('有差别的步骤露在外面，一样的收着；牵涉的件变多了也算有差别', () => {
    const now = ok('甲乙丙丁戊己庚辛壬');
    now[4] = ['戊', 'fail'];
    const c = show(kit(ok('甲乙丙丁戊己庚辛壬')), kit(now));
    expect(folded(c)).toHaveLength(8);
    expect(folded(c).join()).not.toContain('第 5 步');
    cleanup();
    const same = ok('甲乙丙丁戊己庚辛壬').map(([n], i): [string, string] => [n, i < 2 ? 'fail' : 'pass']);
    const [l, r] = [kit(same), kit(same)];
    const still = [{ id: '1a.path', marks: [], requirements: [] }, { id: '2a.path', marks: ['moved'], requirements: [] }];
    expect(folded(show(l, r, { still, stop: true })).join()).toMatch(/^第 3 步/);
  });
  it('换过号的：旧版画的是同名的那一步，不是同一个号的', async () => {
    const rect = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ width: 1440, height: 900, top: 0, bottom: 900, left: 0, right: 1440 } as DOMRect);
    show(kit(ok('甲乙丙丁')), kit(ok('甲丙乙丁')));
    await vi.waitFor(() => expect(drawn.labels.length).toBeGreaterThan(1));
    drawn.labels = [];
    step('第 2 步 不是同一步');
    expect(drawn.labels.map((t) => /第 (\d) 步/.exec(t)![1])).toEqual(['3', '2']);
    rect.mockRestore();
  });
  it('中间插了一步：最后那步的号旧版里没有，也认得出是换过号，不说「原来没有这一项」', () => {
    const [old, now] = [kit(ok('甲乙丙')), kit([['甲', 'pass'], ['新', 'pass'], ['乙', 'pass'], ['丙', 'fail']])];
    expect([1, 2, 3, 4].map((n) => otherStep(old, now, n))).toEqual([null, { from: { n: 2, name: '乙' } }, { from: { n: 3, name: '丙' }, at: 2 }, { at: 3 }]);
    const c = show(old, now);
    step('第 4 步 换过号');
    expect(c.querySelector('.pairs')!.textContent).toMatch(/^「丙」换过号。「丙」原来是第 3 步。/);
    expect(c.querySelector('.pairs')!.textContent).not.toContain('原来那版没有这一项');
    cleanup();
    // 反过来，删了一步
    const d = show(now, old);
    step('原来的第 4 步 换过号');
    expect(d.querySelector('.pairs')!.textContent).toMatch(/^「丙」换过号，现在是第 3 步。/);
  });
  const said = (c: HTMLElement) => c.querySelector('.stop')!.textContent!;
  it('重名的那一步没动过、步骤没写名称：都不说换过号，真的新问题照常列出来', () => {
    const [old, now] = [kit(ok('甲拧乙')), kit([...ok('甲拧乙'), ['拧', 'fail']])];
    expect([1, 2, 3, 4].map((n) => otherStep(old, now, n))).toEqual([null, null, null, null]);
    const c = show(old, now);
    expect(said(c)).toContain('新冒出来 1 条有问题的');
    expect(said(c)).not.toContain('换过号');
    expect(c.querySelector('[data-pair="4a.path"]')).not.toBeNull();
    // 重名的有一个改了叫法，另一个没动
    expect(otherStep(kit(ok('拧乙拧')), kit(ok('丙乙拧')), 1)).toBeNull();
    // 反过来删了一步，不说它「现在是第 2 步」
    expect(otherStep(now, old, -4)).toBeNull();
    const none = (n: number) => kit(Array.from({ length: n }, () => ['没写名称', 'pass']));
    expect(otherStep(none(2), none(3), 3)).toBeNull();
    expect(otherStep(kit([['甲', 'pass'], ['没写名称', 'pass']]), kit([...ok('甲乙'), ['没写名称', 'pass']]), 3)).toBeNull();
  });
  it('换过号、现在那一步没查的，照样说漏查了；查了的不说', () => {
    const [old, now] = [kit(ok('甲乙丙')), kit([['甲', 'pass'], ['丙', 'pass'], ['乙', 'unchecked']])];
    expect(now.steps.map((s) => s.checked)).toEqual([true, true, false]);
    // 引擎按号对：旧的第 3 步是丙，它以为少查了
    const c = show(old, now, { coverage_change: { dropped_steps: ['3'], dropped_items: [] } });
    expect(said(c)).toContain('第 3 步原来查了，这次没查');
    cleanup();
    const both = kit(ok('甲丙乙'));
    expect(said(show(old, both, { coverage_change: { dropped_steps: ['3'], dropped_items: [] }, stop: true }))).not.toContain('这次没查');
  });
  it('引擎没看出来的漏查，页面补上一句：引擎说不用停的照样打得开，引擎写的别的原因也不漏', () => {
    const [old, now] = [kit([['甲', 'pass'], ['乙', 'unchecked'], ['丙', 'pass']]), kit([['甲', 'pass'], ['丙', 'unchecked'], ['乙', 'pass']])];
    const c = show(old, now, { stop: false, stop_reasons: [] });
    expect(said(c)).toContain('第 2 步原来查了，这次没查');
    expect(said(c)).not.toContain('引擎还写了');
    cleanup();
    expect(said(show(old, now, { stop: true, stop_reasons: ['没见过的原因'] }))).toMatch(/第 2 步原来查了，这次没查.*引擎还写了别的/);
  });
  it('同一步不念两遍', () => {
    const [old, now] = [kit([['没写名称', 'pass'], ...ok('乙丙')]), kit([['乙', 'unchecked'], ['没写名称', 'pass'], ['丙', 'pass']])];
    expect(said(show(old, now, { coverage_change: { dropped_steps: ['1'], dropped_items: [] }, stop: true }))).toContain('第 1 步原来查了，这次没查');
  });
  it('只在确认过的要求里留着的步骤，不算是换号换过去的', () => {
    const [old, now] = [kit(ok('甲乙丙')), kit(ok('甲丙乙'))];
    expect(otherStep(old, now, -2)).toEqual({ to: 3 });
    const b: any = structuredClone(now.bundle);
    Object.assign(b.report, { baseline: { status: 'changed' }, requirements: { entries: { plan: ['1', '2'] } } });
    expect(otherStep(old, buildModel(b), -2)).toBeNull();
  });
  it('一步里几条说的话一样：合成一行，写明有几条', () => {
    const m = () => { const b = arm(['1a', '1b'].map((s) => item(`${s}.path`, s, '1', 'fail', { category: 'cannot_assemble', summary: '被手臂挡住' }))); return buildModel(b); };
    const c = show(m(), m(), { stop: false });
    expect(c.querySelectorAll('[data-pair]')).toHaveLength(1);
    expect(c.querySelector('.pairs')!.textContent).toContain('看动作 2');
  });
  it('旧版里同名的不止一步：说分不清，不说没有', () => {
    const c = show(kit(ok('拧甲拧')), kit(ok('甲拧乙')));
    step('第 2 步 不是同一步');
    expect(c.querySelector('.pairs')!.textContent).toContain('原来叫「拧」的步骤不止一个，分不清是哪个。');
  });
  it('顶上那一栏点过去，先挑没换过号的步骤；落在换号步骤里的条数单独说', () => {
    const [old, now] = [kit(ok('甲乙丙丁')), kit([['甲', 'pass'], ['丙', 'fail'], ['乙', 'pass'], ['丁', 'fail']])];
    const c = show(old, now);
    const said = [...c.querySelectorAll('.stop button')].find((b) => b.textContent!.includes('新冒出来'))!;
    expect(said.textContent).toContain('新冒出来 2 条有问题的，其中 1 条在换过号的步骤里，两版对不上');
    fireEvent.click(said);
    expect(c.querySelector('.step-head h2')!.textContent).toBe('第 4 步　丁');
  });
});

it('真的右臂新旧两版：换过号的那几步说得出来，画出来的对比不拿它们当改好或改坏', () => {
  const [old, now] = [sample('整臂旧版'), sample('整臂新版')];
  const nameAt = (m: Model, n: number) => m.steps.find((s) => s.n === n)!.name;
  const moved = now.steps.filter((s) => otherStep(old, now, s.n));
  expect(moved.map((s) => s.n)).toEqual([23, 24, 25, 26]);
  for (const s of moved) {
    const o = otherStep(old, now, s.n)!;
    expect(o.from!.name).toBe(nameAt(old, s.n));
    if (o.at) expect(nameAt(old, o.at)).toBe(s.name);
  }
  const { stop } = readCompare(sampleCompare('整臂旧版', '整臂新版'), old, now)!;
  expect(stop.map((r) => r.text)).toEqual([
    '34 条原来没问题，这次没查成，其中 32 条在换过号的步骤里，两版对不上',
    '3 条原来有问题，这次没查成，不算解决，其中 2 条在换过号的步骤里，两版对不上',
    '58 条原来有，新的这份报告里没有了，都在换过号的步骤里，两版对不上',
    // 旧版第 25 步「按上肩盖」现在是第 23 步，查过了，不说它「这次没查」
    '两版的要求有 151 处不一样，要人确认',
  ]);
  render(<Compare compare={sampleCompare('整臂旧版', '整臂新版')} left={old} right={now} issueId={null} />);
  for (const s of moved) expect(screen.getByRole('button', { name: `第 ${s.n} 步 不是同一步` })).toBeTruthy();
  expect(screen.getAllByRole('button', { name: /不是同一步$/ })).toHaveLength(4);
});

it('资料正在更正的样例，结论前面都写着；复制出去的也带上，别的样例没有', () => {
  const said = '样例资料正在更正，结论先别当真';
  // 现在没有正在更正的样例，照样子标两份
  const fixing = (name: string) => { const b = sampleBundle(name); return buildModel({ ...b, version: { ...b.version!, fixing: said } }); };
  const [old, now, step14] = [fixing('整臂旧版'), fixing('整臂新版'), sample('原样')];
  const text = (el: React.ReactElement) => { const { container, unmount } = render(el); const t = container.textContent!; unmount(); return t; };
  expect(text(<WholeVerdict model={now} />).startsWith(said)).toBe(true);
  expect(text(<Verdict model={now} step={3} />).startsWith(said)).toBe(true);
  expect(text(<Compare compare={sampleCompare('整臂旧版', '整臂新版')} left={old} right={now} issueId={null} />)).toContain(said);
  expect(copyText(now, now.issues[0])).toContain(said);
  expect(text(<Verdict model={step14} step={14} />)).not.toContain(said);
});

describe.each(samples.map((s) => [s.name] as const))('样例「%s」', (name) => {
  const m = sample(name);
  it('每一步都有一句原因；整套画得出来', () => {
    for (const r of overviewOf(m)) expect(r.why, String(r.step.n)).not.toBe('');
    expect(wholeScene(m).parts.length).toBeGreaterThan(0);
  });
});
