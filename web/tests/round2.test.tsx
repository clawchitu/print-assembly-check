import { cleanup, render } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { compareCoverage, comparePairs, incomparable, requirementChanges } from '../src/model/compare';
import { copyText } from '../src/model/copy';
import { buildModel } from '../src/model/model';
import { labelsOf } from '../src/model/scene';
import { Compare } from '../src/pages/Compare';
import { sampleBundle } from './fixtures';

vi.mock('../src/pages/Stage', () => ({ default: () => null }));
afterEach(cleanup);
const edit = (fn: (b: any) => void = () => {}) => { const b: any = structuredClone(sampleBundle('原样')); fn(b); return buildModel(b); };
const step = (b: any, id: string) => b.assembly.steps.find((s: any) => s.id === id);
const item = (b: any, id: string) => b.report.items.find((i: any) => i.id === id);
const group = (l: any, r: any, id: string) => comparePairs(l, r, 14).find((p) => p.id === id)!.group;
const v2 = (b: any, rules = 1) => { b.report.schema = 'pac.report/2'; delete b.report.engine; b.report.versions = { engine: '0.1.0', rules, assembly_schema: 'pac.assembly/1' }; };

// 必须修 1
const state = (installed: string[]) => (b: any) => b.assembly.steps.splice(2, 0, { id: '14s', action: 'state', title: '已固定', installed });
it.each<[string, (b: any) => void, (b: any) => void]>([
  ['多一步 state', () => {}, state(['link_a_l'])],
  ['原有 state 里多写一个件', state(['palm']), state(['palm', 'link_a_l'])],
])('零件没改，%s 说它固定了，不能算解决', (_n, l, r) => {
  expect(group(edit(l), edit((b) => { r(b); item(b, '14c.entry').status = 'pass'; }), '14c.entry')).toBe('changed');
});
it('扶的那个件在同一根销上还有一段孔没列进 for_holes，它的要求改了也要挂到定位', () => {
  const two = (range?: number[]) => (b: any) => {
    const h = structuredClone(b.assembly.holes[1]);
    Object.assign(h, { id: 'link_a_l.B', label: '左内连杆下段' });
    if (range) h.diameter.range = range;
    b.assembly.holes.push(h);
    item(b, '14b.locating').depends_on.push(`holes.${h.id}`); // 引擎会这样列
    step(b, '14c').through.splice(2, 0, h.id);
  };
  expect(group(edit(two([1.5, 2.3])), edit((b) => { two()(b); item(b, '14b.locating').status = 'pass'; }), '14b.locating')).toBe('changed');
});
// 必须修 2
it('规则版本不同，不比', () => expect(incomparable(edit((b) => v2(b, 1)), edit((b) => v2(b, 2)))).not.toBe(''));
it('引擎说还不知道的，要一起抄走', () => {
  const m = edit((b) => { v2(b); Object.assign(item(b, '14c.removal'), { summary: '不能直接顶出', suggestions: [{ kind: 'no_reprint', text: '先拆 夹爪舵机 SC09，再从入口那头往里顶', verified: true }], unknowns: ['拆 夹爪舵机 SC09 之前还要拆哪些件，本轮未查'] }); });
  expect(copyText(m, m.issues.find((i) => i.id === '14c.removal')!)).toContain('还要拆哪些件');
});
// 必须修 3
it('零件没写 label，对比页不能崩', () => {
  render(<Compare left={edit((b) => { delete b.assembly.parts.gr_screws.label; })} right={edit()} issueId={null} />);
});
it('动作没写 title，不出现 undefined', () => {
  const mk = (n: number) => edit((b) => { delete step(b, '14c').title; step(b, '14c').approach_mm = n; });
  const m = mk(20);
  expect(copyText(m, m.issues.find((i) => i.id === '14c.press')!) + requirementChanges(m, mk(3)).map((c) => c.text)).not.toContain('undefined');
});
// 必须修 4
it('孔换了所在零件，写名字，不写内部编号', () => {
  const R = edit((b) => { b.assembly.holes[1].part = 'link_a_r'; });
  expect(requirementChanges(edit(), R).map((c) => c.text).join()).not.toMatch(/link_a_[lr]/);
});
// 建议 3
it('两版都只查了一个动作，要说别的动作没查全', () => {
  const one = () => edit((b) => { b.report.items = b.report.items.filter((i: any) => i.step === '14c'); });
  expect(compareCoverage(one(), one()).text).toContain('第 14 步的动作 1、2 没查');
});
it('只有一边查了某一步，不把另一边整步没查说成动作没查', () => {
  const more = edit((b) => {
    b.version = { name: '新版' };
    b.assembly.steps.push({ id: '15a', action: 'place', part: 'link_a_r', title: '装外连杆框' });
    b.report.items.push({ id: '15a.final_clear', step: '15a', title: '放到位', status: 'pass', summary: '好' });
  });
  const old = edit((b) => b.assembly.steps.push({ id: '15a', action: 'place', part: 'link_a_r', title: '装外连杆框' }));
  expect(compareCoverage(old, more).text).toBe('原样查了第 14 步，新版查了第 14、15 步，其余 26 步未查');
});
// 老问题 1
it('新格式的顶出方向，尺寸也标在工具伸进来的那一头', () => {
  const m = edit((b) => { item(b, '14c.removal').details.direct[0].side = '从另一头往入口那头顶（销原路退出）'; });
  expect(labelsOf(m, m.issues.find((i) => i.id === '14c.removal')!)[0].at[2]).toBeCloseTo(13.2, 2);
});
