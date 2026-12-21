import { cleanup, render } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { copyText } from '../src/model/copy';
import { buildModel } from '../src/model/model';
import { Compare } from '../src/pages/Compare';
import { sampleBundle, stubCompare } from './fixtures';

const seen: any[] = [];
vi.mock('../src/pages/Stage', () => ({ default: (p: any) => (seen.push(p), null) }));
vi.mock('../src/pages/useLayout', () => ({ useNarrow: () => false, useWide: () => true, useRect: () => ({ width: 1600, height: 900, top: 0, bottom: 900 }) }));
afterEach(cleanup);
const edit = (fn: (b: any) => void = () => {}) => { const b: any = structuredClone(sampleBundle('原样')); fn(b); return buildModel(b); };
const step = (b: any, id: string) => b.assembly.steps.find((s: any) => s.id === id);
const copy = (m: any, id: string) => copyText(m, m.issues.find((i: any) => i.id === id)!);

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
  const L = edit();
  render(<Compare compare={stubCompare(L, R)} left={L} right={R} issueId="14c.removal" />);
  await vi.waitFor(() => expect(seen.length).toBeGreaterThan(1));
  for (const p of seen.slice(-2)) expect(p.scene.parts.map((x: any) => x.name)).toContain('pin_al');
});
