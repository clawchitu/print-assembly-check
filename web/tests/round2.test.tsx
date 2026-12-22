import { cleanup, render } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { compareCoverage } from '../src/model/compare';
import { copyText } from '../src/model/copy';
import { buildModel } from '../src/model/model';
import { labelsOf } from '../src/model/scene';
import { Compare } from '../src/pages/Compare';
import { sampleBundle, stubCompare } from './fixtures';

vi.mock('../src/pages/Stage', () => ({ default: () => null }));
afterEach(cleanup);
const edit = (fn: (b: any) => void = () => {}) => { const b: any = structuredClone(sampleBundle('原样')); fn(b); return buildModel(b); };
const step = (b: any, id: string) => b.assembly.steps.find((s: any) => s.id === id);
const item = (b: any, id: string) => b.report.items.find((i: any) => i.id === id);
const v2 = (b: any, rules = 1) => { b.report.schema = 'pac.report/2'; delete b.report.engine; b.report.versions = { engine: '0.1.0', rules, assembly_schema: 'pac.assembly/1' }; };

// 必须修 2
it('引擎说还不知道的，要一起抄走', () => {
  const m = edit((b) => { v2(b); Object.assign(item(b, '14c.removal'), { summary: '不能直接顶出', suggestions: [{ kind: 'no_reprint', text: '先拆 夹爪舵机 SC09，再从入口那头往里顶', verified: true }], unknowns: ['拆 夹爪舵机 SC09 之前还要拆哪些件，本轮未查'] }); });
  expect(copyText(m, m.issues.find((i) => i.id === '14c.removal')!)).toContain('还要拆哪些件');
});
// 必须修 3
it('零件没写 label，对比页不能崩', () => {
  const [l, r] = [edit((b) => { delete b.assembly.parts.gr_screws.label; }), edit()];
  render(<Compare compare={stubCompare(l, r)} left={l} right={r} issueId={null} />);
});
it('动作没写 title，不出现 undefined', () => {
  const m = edit((b) => { delete step(b, '14c').title; });
  expect(copyText(m, m.issues.find((i) => i.id === '14c.press')!)).not.toContain('undefined');
});
// 建议 3
it('两版都只查了一个动作，要说别的动作没查全', () => {
  const one = () => edit((b) => { b.report.items = b.report.items.filter((i: any) => i.step === '14c'); });
  expect(compareCoverage(one(), one())).toContain('第 14 步的动作 1、2 没查');
});
it('只有一边查了某一步，不把另一边整步没查说成动作没查', () => {
  const more = edit((b) => {
    b.version = { name: '新版' };
    b.assembly.steps.push({ id: '15a', action: 'place', part: 'link_a_r', title: '装外连杆框' });
    b.report.items.push({ id: '15a.final_clear', step: '15a', title: '放到位', status: 'pass', summary: '好' });
  });
  const old = edit((b) => b.assembly.steps.push({ id: '15a', action: 'place', part: 'link_a_r', title: '装外连杆框' }));
  expect(compareCoverage(old, more)).toBe('原样查了第 14 步，新版查了第 14、15 步，其余 26 步没查');
});
// 老问题 1
it('新格式的顶出方向，尺寸也标在工具伸进来的那一头', () => {
  const m = edit((b) => { item(b, '14c.removal').details.direct[0].side = '从另一头往入口那头顶（销原路退出）'; });
  expect(labelsOf(m, m.issues.find((i) => i.id === '14c.removal')!)[0].at[2]).toBeCloseTo(13.2, 2);
});
