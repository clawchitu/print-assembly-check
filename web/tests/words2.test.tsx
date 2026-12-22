// 说的是谁就叫谁；新的一类「留不住」；不认识的类别照引擎的叫法。
import { render } from '@testing-library/react';
import { expect, it } from 'vitest';
import { detailOf } from '../src/model/detail';
import { callIt, fastenerOf } from '../src/model/fastener';
import { type Mark, buildModel, failText, severity } from '../src/model/model';
import { overviewOf, worstFirst } from '../src/model/overview';
import { labelsOf } from '../src/model/scene';
import { tally } from '../src/model/verdict';
import { StepTable } from '../src/ui/AllSteps';
import { IssueBody } from '../src/ui/IssueCard';
import { StatusMark } from '../src/ui/StatusMark';
import { sample } from './fixtures';

const arm = sample('整臂新版');
const a = arm.bundle.assembly;
const KNURL = '销不是整根圆的，外皮缺 27%、最差的 1 mm 缺 45%（削扁、开了槽），按圆销算不准；销在铜螺母孔里的那段是 3.60，不是 4.20';

it('真报告里：铜螺母、螺丝的动作不说「销」，真销的动作照说', () => {
  const kindOf = (i: (typeof arm.issues)[number]) => fastenerOf(a, arm.actions.find((x) => x.raw.id === i.raw.step)?.raw);
  const seen = { 螺丝: 0, 铜螺母: 0, 销: 0 };
  const pins = Object.values(a.parts).map((p) => p.label!).filter((l) => l.includes('销'));
  for (const i of arm.issues) {
    const own = pins.reduce((t, l) => t.replaceAll(l, ''), `${i.title}${i.reason}${i.summary}`);
    const kind = kindOf(i);
    if (kind) expect(own).not.toContain('销');
    if (arm.actions.find((x) => x.raw.id === i.raw.step)?.raw.action === 'insert') seen[kind ?? '销'] += 1;
  }
  expect(Math.min(...Object.values(seen))).toBeGreaterThan(20);
  expect(overviewOf(arm)[0].why).toMatch(/^铜螺母外面有花纹，不是整圆（外皮缺 27%、最差的 1 mm 缺 45%），按圆的算不准；铜螺母在铜螺母孔里的那段是 3\.60，不是 4\.20/);
  expect(arm.issues.find((i) => i.title.startsWith('销的模型'))).toBeTruthy();
  // 结论里也是；名字里已经有的不说两遍
  const said = (n: number) => arm.steps.find((s) => s.n === n)!.conclusion;
  expect(said(1)).toMatch(/支架铜螺母 1 的尺寸/);
  expect(said(12)).toMatch(/夹爪舵盘中心螺丝的尺寸/);
  expect(said(19)).toMatch(/底板 M2×8 自攻 1 ?(螺丝)?的尺寸/);
});
// 整臂新版里一颗螺丝的「整段直插」，改成被一根真销挡住
const blocked = (label: string) => {
  const b: any = structuredClone(sample('整臂新版').bundle);
  const it0 = arm.issues.find((i) => i.check === 'path' && fastenerOf(a, arm.actions.find((x) => x.raw.id === i.raw.step)?.raw) === '螺丝')!;
  b.assembly.parts.pin_al.label = label;
  Object.assign(b.report.items.find((i: any) => i.id === it0.id), { status: 'fail', category: 'cannot_assemble', category_zh: '装不上', reason: null, summary: `直插受阻：销尖到这里时碰到 ${label}`, details: { first_contact: { part: 'pin_al', remaining_mm: 3 }, final_position_clear: false }, anchors: [{ at: [0, 0, 0], text: `在这里碰到 ${label}，离装到位还差 3.00 mm`, part: 'pin_al', measurement: 'remaining' }] });
  const m = buildModel(b);
  const i = m.issues.find((x) => x.id === it0.id)!;
  return { board: labelsOf(m, i)[0].lines.join('，').replaceAll('\u00a0', ' '), summary: i.summary, table: detailOf(m, i).evidence!.rows[0][0].text };
};
it.each([
  ['定位销（钢）', '直插受阻：螺丝尖到这里时碰到定位销（钢）', '定位销'],
  ['左侧 定位销', '直插受阻：螺丝尖到这里时碰到左侧定位销', '左侧 定位销'],
  ['左 A 销 Φ2×12', '直插受阻：螺丝尖到这里时碰到左 A 销 Φ2×12', '左 A 销 Φ2×12'],
  // 有件就叫「销」：分不清说的是谁，照引擎原话
  ['销', '直插受阻：销尖到这里时碰到销', '销'],
])('挡路的真销叫「%s」，名字不改', (label, summary, table) => {
  const got = blocked(label);
  expect(got).toMatchObject({ summary, table });
  // 牌子上汉字之间的空格会收掉，比名字时不算空格
  expect(got.board.replaceAll(' ', '')).toContain(label.replace('（钢）', '').replaceAll(' ', ''));
});
it.each(['定位销 Φ2×12 mm', '2 mm 定位销', '销，定位用'])('3D 牌子上挡路的真销「%s」不改名', (label) => expect(blocked(label).board).toContain(label));
it('3D 牌子和正文叫法一样；扶件的动作，靠它对位的都是螺丝时也叫螺丝', () => {
  const b: any = structuredClone(sample('整臂新版').bundle);
  const entry = arm.issues.find((i) => i.check === 'entry' && i.raw.details?.layers?.length && fastenerOf(a, arm.actions.find((x) => x.raw.id === i.raw.step)?.raw) === '螺丝')!;
  const raw = b.report.items.find((i: any) => i.id === entry.id);
  Object.assign(raw, { status: 'fail', category: 'cannot_assemble', category_zh: '装不上', anchors: [] });
  Object.assign(raw.details.layers[0], { kind: 'hand', status: 'fail', source: '第一层 没对齐', expected_offset_mm: null });
  const m = buildModel(b);
  expect(JSON.stringify(labelsOf(m, m.issues.find((i) => i.id === entry.id)!))).toContain('这个孔和螺丝没对齐');
  const steps = [{ id: '1', action: 'hold', part: 'p' }, { id: '2', action: 'insert', part: 's', aligned_by: '1' }] as any[];
  const tiny = (label: string) => ({ parts: { p: { label: '板' }, s: { label } }, steps }) as any;
  expect(fastenerOf(tiny('M3 螺丝'), steps[0])).toBe('螺丝');
  expect(fastenerOf(tiny('定位销'), steps[0])).toBeNull();
  expect(callIt(tiny('M3 螺丝'), '螺丝', '几根销都靠这一步')).toBe('几颗螺丝都靠这一步');
  expect(callIt(tiny('M3 螺丝'), '螺丝', '只是被销或螺丝带着')).toBe('只是被销或螺丝带着');
});
it('零件自己的名字里带「销」的不改；销被削扁的原话不改', () => {
  const pin = Object.values(a.parts).find((p) => p.label?.includes('A 销'))!.label!;
  expect(callIt(a, '螺丝', `${pin}挡住销，一根销只能走 3 mm`)).toBe(`${pin}挡住螺丝，一颗螺丝只能走 3 mm`);
  expect(callIt(a, null, KNURL)).toBe(KNURL);
  expect(callIt(a, '螺丝', KNURL)).toMatch(/^螺丝不是整根圆的，外皮缺 27%.*（削扁、开了槽），按圆的算不准；螺丝在铜螺母孔/);
});
it('总览里装不上的在最前，再是资料对不上的、别的不通过；一样的按先后', () => {
  const rows = worstFirst(overviewOf(arm));
  expect(rows.map((r) => r.step.n).sort((a, b) => a - b)).toEqual(arm.steps.map((s) => s.n));
  const fails = (n: number, only?: string) => arm.issues.some((i) => i.step === n && i.status === 'fail' && (!only || i.raw.category === only));
  const rank = rows.map((r) => ['cannot_assemble', 'data_mismatch'].findIndex((c) => fails(r.step.n, c))).map((k, i) => (k >= 0 ? k : fails(rows[i].step.n) ? 2 : 3));
  expect(rank).toEqual([...rank].sort());
  expect(new Set(rank).size).toBe(4);
  for (const [i, r] of rows.entries()) if (i && rank[i] < 2 && rank[i] === rank[i - 1]) expect(r.step.n).toBeGreaterThan(rows[i - 1].step.n);
});
it('「资料对不上」排在装不上后面、固定不住前面；标签写「核对」不写「改模型」；「见 5b.fits」换成那一条的名字', () => {
  const b = structuredClone(sample('原样').bundle);
  const bad = b.report.items.find((i) => i.status === 'fail')!;
  Object.assign(bad, { category: 'data_mismatch', category_zh: '资料对不上', title: '每层配合（按设计值）', suggestions: [{ kind: 'change_model', text: '核对说明和模型，看哪个是对的', verified: false }] });
  const [one, two] = b.report.items.filter((i) => i.status === 'unchecked');
  Object.assign(one, { reason: `说明和模型对不上（见 ${bad.id}），对齐以后再查` });
  Object.assign(two, { reason: '没查清（见 没有的.fits）' });
  const m = buildModel(b);
  const at = (id: string) => m.issues.find((i) => i.id === id)!;
  expect([at(bad.id).category, failText(at(bad.id)), at(one.id).reason, at(two.id).reason]).toEqual(['mismatch', '资料对不上', '说明和模型对不上（见动作 2 的「每层配合」），对齐以后再查', '没查清']);
  const order = (['cannot_assemble', 'mismatch', 'loose'] as Mark[]).map(severity);
  expect(order).toEqual([...order].sort((x, y) => x - y));
  const { container } = render(<><StatusMark mark="mismatch" /><IssueBody model={m} issue={at(bad.id)} /></>);
  expect(container.querySelector('[data-mark="mismatch"]')!.innerHTML).toContain('var(--bad)');
  expect(container.textContent).toContain('核对');
  expect(container.textContent).not.toMatch(/改模型|没给/);
});
it('「留不住」排在装不上后面、难装前面；不认识的类别照引擎的叫法，记号按不通过画', () => {
  const b = structuredClone(sample('原样').bundle);
  const fails = b.report.items.filter((i) => i.status === 'fail').slice(0, 2);
  Object.assign(fails[0], { category: 'comes_loose', category_zh: '留不住' });
  Object.assign(fails[1], { category: 'melts', category_zh: '会化掉' });
  const m = buildModel(b);
  const got = fails.map((f) => m.issues.find((i) => i.id === f.id)!);
  expect(got.map((i) => [i.category, failText(i)])).toEqual([['loose', '固定不住'], ['other', '会化掉']]);
  expect((['cannot_assemble', 'loose', 'hard'] as Mark[]).map(severity)).toEqual([...(['cannot_assemble', 'loose', 'hard'] as Mark[]).map(severity)].sort((x, y) => x - y));
  expect(tally(m, 14).find((t) => t.mark === 'other')).toMatchObject({ n: 1, label: '会化掉' });
  const { container } = render(<><StatusMark mark="loose" /><StepTable model={m} step={14} onStep={() => {}} /></>);
  expect(container.querySelector('[data-mark="loose"]')!.innerHTML).toContain('var(--bad)');
  expect(container.textContent).toContain('会化掉');
});

it('「见」的那一条在别的步，写明第几步：第 5 步自己也有动作 5，那颗是好的', () => {
  for (const name of ['整臂新版', '整臂旧版']) expect(sample(name).issues.find((i) => i.id === '5a.held')!.reason).toContain('（见第 1 步动作 5 的「每层配合」）');
});
it('「见」写的第几步是页面上的号：说明里的编号不从 1 数，也不换两次', () => {
  const b: any = structuredClone(sample('整臂新版').bundle);
  b.report.plan.steps.unshift({ ...b.report.plan.steps[0], id: 'prep', name: '准备', actions: [] });
  const m = buildModel(b);
  const at = (x: string) => m.issues.find((i) => i.id === x)!;
  expect([at('1d#1.fits').step, at('5a.held').step]).toEqual([2, 6]);
  expect(at('5a.held').reason).toContain('（见第 2 步动作 5 的「每层配合」）');
});
