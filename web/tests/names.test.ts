// 引擎不限制零件名、孔号怎么写。第 3 轮评审给的 5 种，加上难认的名字和每种固定说法的组合。
import { describe, expect, it } from 'vitest';
import { detailOf } from '../src/model/detail';
import { buildModel } from '../src/model/model';
import { sampleBundle } from './fixtures';

const rename = (to: Record<string, string>) => {
  const from: any = sampleBundle('原样');
  let s = JSON.stringify({ report: from.report, assembly: from.assembly });
  for (const [a, b] of Object.entries(to)) s = s.replaceAll(`"${a}"`, `"${b}"`);
  return { ...structuredClone(from), ...JSON.parse(s) };
};
const reason = (b: any, id: string, text: string) => {
  Object.assign(b.report.items.find((i: any) => i.id === id), { status: 'unchecked', category: null, reason: text });
  return buildModel(b).issues.find((i) => i.id === id)!.reason;
};
const summary = (b: any, id: string, text: string) => {
  b.report.items.find((i: any) => i.id === id).summary = text;
  return buildModel(b).issues.find((i) => i.id === id)!.summary;
};

it('a 孔号带空格，末尾正好是另一个孔号：不能写成另一个孔', () => {
  const b = rename({ 'link_a_l.A': 'link A', 'palm.A_l.deck': 'A' });
  expect(reason(b, '14b.locating', 'link A 在模型里没找到，算不出容许量')).toBe('左内连杆在模型里没找到，算不出容许量');
});
it('b 孔号带斜杠：不能漏出来', () => {
  const b = rename({ 'link_a_l.A': 'link_a_l/A' });
  expect(reason(b, '14b.locating', 'link_a_l/A 在模型里没找到，算不出容许量')).toBe('左内连杆在模型里没找到，算不出容许量');
});
it('c 零件名带斜杠：不能漏出来', () => {
  const b = rename({ link_a_l: 'left/link_a' });
  expect(reason(b, '14c.fits', 'left/link_a：缺文件 link_a_l.step')).toBe('左内连杆：缺文件 link_a_l.step');
});
it('d 孔的标签正好是另一个零件的内部名：说的是孔，不能写成零件', () => {
  const b = rename({ palm: 'A' });
  b.assembly.holes.find((h: any) => h.id === 'link_a_l.A').label = 'A';
  expect(summary(b, '14c.fits', '有孔没找到：A：没找到孔')).toBe('有孔没找到：A：没找到孔');
});
it('e 没写标签的零件，内部名是「销」：别的词里的「销」不能换', () => {
  const b = rename({ pin_al: '销' });
  delete b.assembly.parts['销'].label;
  expect(summary(b, '14c.holes', '3 段孔都在销轴上找到了，孔径和位置和说明一致')).toBe('3 段孔都在销轴上找到了，孔径和位置和说明一致');
});

describe('难认的名字 × 每一种会带编号的说法', () => {
  // 两个孔、两个零件：互为头尾、纯数字、带空格斜杠括号、汉字、和标签重名、正则里的特殊字符
  const NAMES = [['link A', 'A'], ['A', 'link A'], ['1', '2'], ['a/b', 'a'], ['左孔', '左'], ['顶板', '护板'], ['a(1)', 'a$&'], ['x.y', 'x'], ['a、b', 'b'], ['第 1 步', '步']];
  it.each(NAMES)('孔号「%s」「%s」', (x, y) => {
    const b = rename({ 'link_a_l.A': '孔甲', 'palm.A_l.deck': '孔乙' });
    for (const h of b.assembly.holes) h.id = ({ 孔甲: x, 孔乙: y } as any)[h.id] ?? h.id;
    const say = (t: string) => reason(structuredClone(b), '14c.fits', t);
    expect(say(`${x} 在模型里没找到，算不出容许量`)).toBe('左内连杆在模型里没找到，算不出容许量');
    expect(say(`${y} 在模型里没找到，算不出容许量`)).toBe('顶板在模型里没找到，算不出容许量');
    expect(say(`${x}、${y} 没有哪根靠这一步对位的销穿过`)).toBe('左内连杆、顶板没有哪根靠这一步对位的销穿过');
    expect(say(`左内连杆（${x}）本身就不对（孔径 2.20），销在顶板（${y}）里的那段是 1 2 3`)).toBe('左内连杆本身就不对（孔径 2.20），销在顶板里的那段是 1 2 3');
    for (const t of ['2 处紧配合，单边 1.2 mm', '左 A 销 Φ2×12 碰到顶板']) expect(say(t)).toBe(t);
  });
  it.each(NAMES)('零件名「%s」「%s」', (x, y) => {
    const b = rename({ link_a_l: '件甲', palm: '件乙' });
    for (const [from, to] of [['件甲', x], ['件乙', y]]) { b.assembly.parts[to] = b.assembly.parts[from]; delete b.assembly.parts[from]; }
    const say = (t: string) => reason(structuredClone(b), '14c.fits', t);
    for (const why of ['缺文件 x.step', '读不了 x.step：坏了', '文件版本和说明不符', '说明里没记文件指纹']) {
      expect(say(`${x}：${why}；${y}：${why}`)).toBe(`左内连杆：${why}；手掌 v3：${why}`);
    }
    for (const t of ['护板：没找到孔', '顶板：紧，压入 2.85 mm', '2 处紧配合，单边 1.2 mm', '左 A 销 Φ2×12 碰到顶板']) expect(say(t)).toBe(t);
  });
});
it('孔的标签里有「间隙」，不当成按直径算的界限', () => {
  const b: any = sampleBundle('原样');
  const c = structuredClone(b);
  c.report.items.find((i: any) => i.id === '14c.entry').limits[0].label = '间隙孔 入口容许偏';
  const m = buildModel(c);
  expect(detailOf(m, m.issues.find((i) => i.id === '14c.entry')!).evidence!.foot.join()).not.toContain('两倍');
});

// 收口前自审给的：没写标签的内部名撞上引擎的固定用字，一律不动
it.each([
  ['servo_gr', 'L', '顶不出来：1.5 L 形扳手比顶板的孔粗，伸不进去'],
  ['servo_gr', 'x1', '不能直接顶出：从入口那头顶，x1 挡住销（销只能走 3.66 mm）'],
  ['palm.A_l.deck', 'Ø2.00', '护板 Ø2.00 插入 2.76：紧配合'],
  ['link_a_l.A', 'z', '孔只到 z -8.65'],
])('%s 叫「%s」又没写标签', (from, to, text) => {
  const b = rename({ [from]: to });
  if (b.assembly.parts[to]) delete b.assembly.parts[to].label;
  for (const h of b.assembly.holes) if (h.id === to) delete h.label;
  expect(summary(b, '14c.fits', text)).toBe(text);
});
it('孔号写成 JSON 数字，页面照样打得开', () => {
  const b: any = structuredClone(sampleBundle('原样'));
  const s = JSON.stringify({ report: b.report, assembly: b.assembly }).replaceAll(/"palm\.A_l\.deck"(?!:)/g, '3');
  Object.assign(b, JSON.parse(s));
  const m = buildModel(b);
  for (const i of m.issues) expect(JSON.stringify(detailOf(m, i))).not.toMatch(/没写名字|undefined/);
  expect(reason(b, '14c.fits', '3 在模型里没找到，算不出容许量')).toBe('顶板在模型里没找到，算不出容许量');
});
