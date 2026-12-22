// @vitest-environment jsdom
// 「余量小」说的是哪两个面。引擎的结果是真的（tests/check/real.json），件摆在查它时的位置。
import { fireEvent, render } from '@testing-library/react';
import { StepCard } from '../src/assemble/StepCard';
import { mmBelow } from '../src/assemble/words';
import fs from 'node:fs';
import path from 'node:path';
import { beforeAll, expect, it } from 'vitest';
import sample from '../public/parts/walle_step14.json';
import { Sent, askFor } from '../src/assemble/ask';
import type { Features, Round } from '../src/assemble/features';
import { marginOf } from '../src/assemble/margin';
import { brief, fullText, outcomeOf, stateText } from '../src/assemble/outcome';
import { align, onTable } from '../src/assemble/mate';
import { HERE, moved, spun } from '../src/assemble/pose';
import type { Checked } from '../src/assemble/service';
import { type Step, pieceOf, record, say, setPose, snap, tableOf } from '../src/assemble/table';
import { type PartGeometry, parsePart } from '../src/three/loader';
import real from './check/real.json';

const parts = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, kind: p.kind, mesh: p.mesh, features: p.features as unknown as Features }));
const got = real.small as unknown as Checked;
const pose = got.assembly && moved(HERE, [0, 0, -0.2]);
const step: Step = { n: 1, id: 'i8', mates: [{ kind: 'flush', mine: 'p1', to: { instance: 'i1', feature: 'p9' }, flip: false }], open: [], far: false, picked: false, off: 0 };
const table = { ...setPose(tableOf(parts.map((p) => ({ id: p.id, features: p.features, pose: HERE }))), 'i8', pose!), steps: [step] };
const issue = outcomeOf(got).model!.issues.find((i) => i.category === 'low_margin')!;
const geo = new Map<string, PartGeometry>();
beforeAll(async () => {
  for (const id of ['i1', 'i2', 'i3', 'i4', 'i7', 'i8', 'i9']) geo.set(id, await parsePart(new Uint8Array(fs.readFileSync(path.join(import.meta.dirname, '../public/meshes', parts.find((p) => p.id === id)!.mesh))).buffer));
});

it('认出两边各是哪个面、现在多少、要多少，还知道是人贴在一起的', () => {
  expect(marginOf(table, step, HERE, issue, (id) => geo.get(id))).toEqual({
    sides: [{ instance: 'i1', feature: 'p9' }, { instance: 'i8', feature: 'p1' }], now: 0.004, need: 1, mated: true,
  });
});
it('整摊转过、挪过，认到的还是那两个面', () => {
  const by = (p: typeof HERE) => moved(spun(p, [3, 4, 5], [0.6, 0, 0.8], 0.7), [10, -3, 2]);
  const t = { ...table, pieces: table.pieces.map((p) => ({ ...p, pose: by(p.pose) })) };
  expect(marginOf(t, step, by(HERE), issue, (id) => geo.get(id))!.sides.map((s) => s.feature)).toEqual(['p9', 'p1']);
});
it('不是人贴的就不说是人贴的；没有量到数、别的类别，不瞎说', () => {
  const g = (id: string) => geo.get(id);
  expect(marginOf(table, { ...step, mates: [] }, HERE, issue, g)!.mated).toBe(false);
  expect(marginOf(table, step, HERE, { ...issue, category: 'hard' }, g)).toBeNull();
  expect(marginOf(table, step, HERE, { ...issue, raw: { ...issue.raw, measurements: [] } }, g)).toBeNull();
});
it('人说了靠它定位才交，写明是人说的', () => {
  const of = (t: typeof table) => askFor(t, 1, parts, new Sent()).table.steps[1];
  expect(of(table).located_by).toBeUndefined();
  expect(of(say(table, 1, { snug: ['i1'] }))).toMatchObject({ located_by: ['i1'], from: { located_by: 'person' } });
});
it('没判的那一处不写成查过：结论、清单、顶上都带着「不判」', () => {
  const free = structuredClone(got);
  const item = free.report!.items.find((i) => i.id.endsWith('.passage'))!;
  Object.assign(item, { status: 'pass', category: null, reason: null, details: { located_by: [{ part: 'i1', gap_mm: 0.003 }] } });
  const now = brief({ at: 'done', got: free });
  expect(now).toMatchObject({ mark: 'pass', waived: [{ part: 'i1', gap: 0.003 }] });
  expect(fullText(now)).toMatch(/^能装，1 处不判/);
  expect(stateText([now])).toBe('拼了 1 步，都能装');
  expect(JSON.stringify(outcomeOf(free).model!.issues.map((i) => i.title))).toContain('之间的空不判');
});

// 下面几条的点、方向、空多少，都是引擎对这个摆法真给的。点常落在孔口、轴端的棱边上，那里还有平面
it.each([
  { name: '舵盘套上舵机轴', me: 'i3', mine: 'h6', to: 'i2', feature: 's1', depth: 3.2, at: [4.306, 21.184, 13.35], direction: [0.9659, -0.2588, 0], now: 0.051, want: ['s1', 'h6'] },
  { name: '左内连杆套上销', me: 'i8', mine: 'h1', to: 'i9', feature: 's1', depth: 4.4, at: [-5.096, 22.578, 17.6], direction: [-0.9228, -0.3853, 0], now: 0.1, want: ['s1', 'h1'] },
  { name: '轴端是倒角的认不出，就只说认得出的那一边', me: 'i3', mine: 'h5', to: 'i4', feature: 's2', depth: 1, at: [6.59, 22.2, 13.483], direction: [-0.9659, -0.2588, 0], now: 0.499, want: [null, 'h5'] },
])('棱边上的点不认成旁边的平面：$name', ({ me, mine, to, feature, depth, at, direction, now, want }) => {
  const t0 = tableOf(parts.map((p) => ({ id: p.id, features: p.features, pose: HERE })));
  const of = (id: string, f: string) => pieceOf(t0, id).features.features.find((x) => x.id === f) as Round;
  const t = record(setPose(snap(t0, me, { kind: 'coaxial', mine, to: { instance: to, feature }, flip: false }, false, false), me, align(HERE, of(me, mine), onTable(HERE, of(to, feature)), false, depth)));
  const low = (left: number, point: number[]) => ({ ...issue, raw: {
    ...issue.raw, subject: { part: me }, anchors: [{ at: point, text: '', part: to, measurement: 'side_gap' }],
    measurements: [{ ...issue.raw.measurements![0], value: now }], details: { direction, beside: [{ part: to, of: me, gap_mm: now, remaining_mm: left, kind: 'gap' }] },
  } }) as unknown as typeof issue;
  const said = (i: typeof issue) => marginOf(t, t.steps[0], HERE, i, (id) => geo.get(id))!.sides.map((s) => s.feature);
  expect(said(low(0, at))).toEqual(want);
  // 离到位还差 2 mm 时量的：点在舵盘那时的位置上，要先退回到位的位置再认
  if (me === 'i3' && to === 'i2') expect(said(low(2, [at[0], at[1], 16.4]))).toEqual(want);
  expect(said({ ...low(0, at), raw: { ...low(0, at).raw, details: {} } })).toEqual([null, null]);
});

it('差一点点的写得出差多少：不会写成「空 1.00，要 1.00」', () => {
  expect([mmBelow(0.991, 1), mmBelow(0.996, 1), mmBelow(0.9999, 1), mmBelow(1.2, 1)]).toEqual(['0.99', '0.996', '0.999', '1.20']);
});
it('外面没给「空不判」按钮的，点开那条，按钮就在它下面；外面给了的不再给一遍', () => {
  const m = { ...marginOf(table, step, HERE, issue, (id) => geo.get(id))!, names: ['手掌', '舵盘'] } as any;
  const card = (t: typeof table, p: object) => render(<StepCard table={t} step={t.steps[0]} nameOf={(x) => x} link="on" state={{ at: 'done', got } as any} out={null} margin={m} issue={issue.id} onAgain={() => {}} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} {...p} />);
  const a = card(table, { leadMargin: m });
  const buttons = () => a.getAllByRole('button', { name: /和它之间的空不判/ });
  expect(buttons()).toHaveLength(1);
  fireEvent.click(a.getByRole('button', { name: '点开看细节' }));
  expect(buttons()).toHaveLength(1);
  // 没交给引擎的写在外面，不用点开
  a.unmount();
  const s = render(<StepCard table={table} step={table.steps[0]} nameOf={(x) => x} link="on" state={{ at: 'done', got: { ...got, skipped: ['甲 和 乙 的齿没查'] } } as any} out={null} margin={null} issue={null} onAgain={() => {}} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} />);
  expect(s.getByText('甲 和 乙 的齿没查')).toBeTruthy();
  s.unmount();
  const b = card(table, {});
  expect(b.queryByRole('button', { name: /和它之间的空不判/ })).toBeNull();
  fireEvent.click(b.getByRole('button', { name: '点开看细节' }));
  expect(b.getAllByRole('button', { name: /和它之间的空不判/ })).toHaveLength(1);
  b.unmount();
  // 插进去的一步没有这个按钮，就不能叫人点
  const c = card({ ...table, steps: [{ ...step, said: { action: 'insert' } }] }, { leadMargin: m });
  expect(c.container.textContent).toContain('怎么办');
  expect(c.container.textContent).not.toContain('点下面这个');
  expect(c.queryByRole('button', { name: /和它之间的空不判/ })).toBeNull();
});
