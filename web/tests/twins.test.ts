// 标签自己带括号、去掉括号就和别人重名（收口核对给的用例）。
import { expect, it } from 'vitest';
import { buildModel } from '../src/model/model';
import { headline } from '../src/model/verdict';
import { sampleBundle } from './fixtures';

/** 孔号改成 1、2、3，标签照给的写 */
const numbered = (labels: string[]) => {
  const b: any = structuredClone(sampleBundle('原样'));
  const ids = ['palm.A_l.guard', 'link_a_l.A', 'palm.A_l.deck'];
  let s = JSON.stringify({ report: b.report, assembly: b.assembly });
  ids.forEach((id, i) => { s = s.replaceAll(`"${id}"`, `"${i + 1}"`); });
  Object.assign(b, JSON.parse(s));
  b.assembly.holes.forEach((h: any) => { h.label = labels[Number(h.id) - 1]; });
  return b;
};

it('a 两个零件「内连杆」「内连杆（2）」，后一个的孔是 2 号、标签「内连杆」：不能写成前一个', () => {
  const b = numbered(['护板', '内连杆', '顶板']);
  b.assembly.parts.link_a_r.label = '内连杆';
  b.assembly.parts.link_a_l.label = '内连杆（2）';
  b.report.plan.steps.find((s: any) => s.id === '14').conclusion = '难装，装上后拆不出；内连杆（2）放入路线等 3 项没查';
  b.report.items.find((i: any) => i.id === '14a.final_clear').summary = '内连杆（2） 放到位后不和已装件重叠';
  const m = buildModel(b);
  expect.soft(headline(m, 14)).toBe('难装，装上后拆不出；内连杆（2）放入路线等 3 项没查');
  expect.soft(m.issues.find((i) => i.id === '14a.final_clear')!.summary).toContain('内连杆（2）');
});
it('b 1 号孔叫「护板」，3 号孔叫「护板（1）」：不能写成 1 号孔', () => {
  const b = numbered(['护板', '左内连杆', '护板（1）']);
  b.report.items.find((i: any) => i.id === '14c.press').summary = '2 处紧配合（护板 2.76、护板（1） 2.85 mm，共 5.61 mm），要同时压过去';
  expect(buildModel(b).issues.find((i) => i.id === '14c.press')!.summary).toContain('护板（1） 2.85');
});
it('c 两个零件「内连杆」「内连杆（左）」，后一个缺文件：不能写成前一个', () => {
  const b: any = structuredClone(sampleBundle('原样'));
  b.assembly.parts.link_a_r.label = '内连杆';
  b.assembly.parts.link_a_l.label = '内连杆（左）';
  Object.assign(b.report.items.find((i: any) => i.id === '14c.fits'), { status: 'unchecked', category: null, reason: 'link_a_l：缺文件 link_a_l.step' });
  expect(buildModel(b).issues.find((i) => i.id === '14c.fits')!.reason).toBe('内连杆（左）：缺文件 link_a_l.step');
});
it('标签写成 JSON 数字或空字符串，页面照样打得开', () => {
  const b: any = structuredClone(sampleBundle('原样'));
  b.assembly.parts.link_a_l.label = 14;
  b.assembly.holes[0].label = '';
  const m = buildModel(b);
  expect(m.bundle.assembly.parts.link_a_l.label).toBe('14');
  expect(m.bundle.assembly.holes![0].label).toBe('palm.A_l.guard');
});
it('孔号和标签撞上时照引擎原句，两个孔还分得开', () => {
  const b = numbered(['护板', '左内连杆', '护板（1）']);
  const text = '护板（1）、护板（1）（3）：销的位置或孔的位置写错了，或者销太短';
  b.report.items.find((i: any) => i.id === '14c.path').summary = text;
  expect(buildModel(b).issues.find((i) => i.id === '14c.path')!.summary).toBe(text);
});
it('标签带括号但没撞上：孔号照样去掉，标签的括号留着', () => {
  const b = numbered(['护板（上）', '左内连杆', '护板（下）']);
  b.report.items.find((i: any) => i.id === '14c.path').summary = '销没有进到护板（上）（1）、护板（下）（3）：销太短';
  expect(buildModel(b).issues.find((i) => i.id === '14c.path')!.summary).toBe('销没有进到护板（上）、护板（下）：销太短');
});
it('孔的「标签（孔号）」是零件标签的末尾，零件名不能少一截', () => {
  const b = numbered(['护板', '连杆', '顶板']);
  b.assembly.parts.link_a_r.label = '内连杆';
  b.assembly.parts.link_a_l.label = '内连杆（2）';
  b.report.items.find((i: any) => i.id === '14a.final_clear').summary = '内连杆（2） 放到位后不和已装件重叠';
  expect(buildModel(b).issues.find((i) => i.id === '14a.final_clear')!.summary).toContain('内连杆（2）');
});
