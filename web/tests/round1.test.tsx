import { cleanup, render } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { comparePairs } from '../src/model/compare';
import { copyText } from '../src/model/copy';
import { buildModel } from '../src/model/model';
import { Compare } from '../src/pages/Compare';
import { sampleBundle } from './fixtures';

const seen: any[] = [];
vi.mock('../src/pages/Stage', () => ({ default: (p: any) => (seen.push(p), null) }));
vi.mock('../src/pages/useLayout', () => ({ useNarrow: () => false, useWide: () => true, useRect: () => ({ width: 1600, height: 900, top: 0, bottom: 900 }) }));
afterEach(cleanup);
const edit = (fn: (b: any) => void = () => {}) => { const b: any = structuredClone(sampleBundle('原样')); fn(b); return buildModel(b); };
const step = (b: any, id: string) => b.assembly.steps.find((s: any) => s.id === id);
const item = (b: any, id: string) => b.report.items.find((i: any) => i.id === id);
const copy = (m: any, id: string) => copyText(m, m.issues.find((i: any) => i.id === id)!);

// 必须修 1
it.each<[string, string, (b: any) => void]>([
  ['secured_by', '14c.entry', (b) => { step(b, '14a').secured_by = '卡扣'; }],
  ['aligned_by', '14c.entry', (b) => { delete step(b, '14c').aligned_by; }],
  ['approach_mm', '14c.path', (b) => { step(b, '14c').approach_mm = 3; }],
  ['removal_tool', '14c.removal', (b) => { b.assembly.tools.long = { label: '长杆', diameter: 1.5, reach: 80 }; step(b, '14c').removal_tool = 'long'; }],
  ['孔径的数', '14c.holes', (b) => { b.assembly.holes[0].diameter.value = 2.1; }],
  ['孔径的范围', '14c.holes', (b) => { b.assembly.holes[0].diameter.range = [1.9, 2.3]; }],
  ['tip_chamfer', '14b.locating', (b) => { b.assembly.standard_parts.pin_d2x12.tip_chamfer.value = 1; }],
  ['配合影响压入路线', '14c.path', (b) => { b.assembly.holes[1].fit = 'tight'; }],
])('只改了 %s，不能算解决', (_n, id, fn) => {
  const L = edit((b) => { item(b, id).status = 'fail'; });
  const R = edit((b) => { fn(b); item(b, id).status = 'pass'; });
  expect(comparePairs(L, R, 14).find((p) => p.id === id)!.group).toBe('changed');
});
it('挡件换过了，不能说「零件没改」', () => {
  const R = edit((b) => { b.assembly.tools.hex_1p5.reach.value = 41; b.assembly.parts.servo_gr.sha256 = 'f'.repeat(64); item(b, '14c.removal').status = 'pass'; });
  expect(comparePairs(edit(), R, 14).find((p) => p.id === '14c.removal')!.note).not.toContain('零件没改');
});
// 必须修 2
it('别的步骤里没查的也要抄', () => {
  const m = edit((b) => {
    b.assembly.steps.push({ id: '15a', action: 'place', part: 'link_a_r', title: '装外连杆框' });
    b.report.items.push({ id: '15a.path', step: '15a', title: '放得进去吗', status: 'unchecked', summary: '未查：没查路线' }, { id: '15a.final_clear', step: '15a', title: '放到位', status: 'pass', summary: '好' });
  });
  expect(copy(m, '14c.removal').split('【还没查的】')[1]).toContain('第 15 步有 1 项没查');
});
// 必须修 3
it('尺寸只写一个数、孔没写 label', () => {
  const m = edit((b) => { b.assembly.holes[0].diameter = 2; delete b.assembly.holes[1].label; });
  expect(copy(m, '14c.press')).not.toContain('undefined');
});
// 必须修 4
it('两版动作数不同，左边也停在同一个动作', async () => {
  const R = edit((b) => {
    b.assembly.steps = b.assembly.steps.filter((s: any) => s.id !== '14b');
    delete step(b, '14c').aligned_by;
    b.report.items = b.report.items.filter((i: any) => i.step !== '14b');
  });
  render(<Compare left={edit()} right={R} issueId="14c.removal" />);
  await vi.waitFor(() => expect(seen.length).toBeGreaterThan(1));
  for (const p of seen.slice(-2)) expect(p.scene.parts.map((x: any) => x.name)).toContain('pin_al');
});

it.each<[string, (b: any) => void, (b: any) => void]>([
  ['开始时多装了一件', (b) => b.assembly.steps.find((s: any) => s.action === 'state').installed.pop(), () => {}],
  ['说明里多了一个动作', () => {}, (b) => b.assembly.steps.push({ id: '14d', action: 'hold', part: 'link_a_l', title: '再扶一次', for_holes: [] })],
])('%s，不能算解决', (_n, left, right) => {
  const L = edit((b) => { left(b); item(b, '14c.removal').status = 'fail'; });
  const R = edit((b) => { right(b); item(b, '14c.removal').status = 'pass'; });
  expect(comparePairs(L, R, 14).find((p) => p.id === '14c.removal')!.group).toBe('changed');
});
