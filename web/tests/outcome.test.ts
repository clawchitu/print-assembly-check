// 引擎的一步结果，页面上写什么。
import { describe, expect, it } from 'vitest';
import { headed } from '../src/assemble/names';
import { outcomeOf, plainWords } from '../src/assemble/outcome';
import type { Checked } from '../src/assemble/service';
import real from './check/real.json';

describe('引擎真的回的结果（tests/check/real.json，拿样例零件在本机查出来的）', () => {
  const R = real as unknown as Record<string, Checked>;
  it.each([['way', 'unchecked', '查了一部分'], ['unanswered', 'unchecked', '查了一部分'], ['small', 'low_margin', '余量小'], ['pin', 'hard', '难装']])('%s：%s', (k, mark, text) => {
    expect(outcomeOf(R[k])).toMatchObject({ mark, text, guessed: R[k].guessed.length });
  });
  it.each(Object.keys(R))('%s：页面上的话里没有件号、孔号、字段名和坐标', (k) => {
    const { model } = outcomeOf(R[k]);
    const words = model!.issues.flatMap((i) => [i.title, i.summary, i.reason, ...i.unknowns, ...(i.suggestions ?? []).map((s) => s.text), ...(i.raw.anchors ?? []).map((a) => a.text)]);
    expect(words.length).toBeGreaterThan(3);
    for (const w of [...words, ...model!.notes]) expect(w).not.toMatch(/\bi\d+\b|\b[hs]\d+\b|steps\.|located_by|-?\d\.\d\d, /);
  });
  it('别的方向走得通，带着方向', () => {
    expect(R.way.other_ways!.length).toBeGreaterThan(0);
    expect(headed(R.way.other_ways![0].dir)).toMatch(/从.往./);
  });
});

it('备注里不带括号的件号、写成正负号的方向，也换成人话', () => {
  const pin = structuredClone(real.pin) as unknown as Checked;
  const [id, part] = Object.entries(pin.assembly!.parts)[0];
  pin.report!.notes = [`第 2 步没填全（没说这个孔要多紧），只当 ${id} 放在那里`, '从 −Z 方向可以'];
  const notes = outcomeOf(pin).model!.notes.join();
  expect(notes).toContain(`只当 ${part.label} 放在那里`);
  expect(notes).toContain('从 另一个方向可以');
});

it('没查成的原话：件号换成名字，换完还有字段名的就不写', () => {
  const name = () => '左连杆';
  expect(plainWords('件 i8 不是刚体', name)).toBe('件 左连杆 不是刚体');
  // 名字是人起的，带什么词都照说
  expect(plainWords('件 own-3 不是刚体', () => 'motor shaft step2')).toBe('件 motor shaft step2 不是刚体');
  expect(plainWords('超过 120 秒', name)).toBe('超过 120 秒');
  expect(plainWords('第 1 步：i9 的轴 s1 没有穿过任何孔。不穿孔的件用 place', name)).toBe('');
});

// 真引擎回的：销穿过一个好孔、一个开了槽的孔，后一个没点名
it('认不准、没点名的孔：真的结果是未查；就算别的条目全过，也不写通过', () => {
  const got = (real as any).vague;
  expect(got.holes.map((h: any) => h.named)).toEqual([true, false]);
  const three = got.report.items.filter((i: any) => /\.(holes|press|entry)$/.test(i.id));
  expect(three.map((i: any) => i.status)).toEqual(['unchecked', 'unchecked', 'unchecked']);
  expect(outcomeOf(got).mark).toBe('unchecked');
  const all = { ...got, report: { ...got.report, items: got.report.items.map((i: any) => ({ ...i, status: 'pass', reason: null })) } };
  expect(outcomeOf(all).mark).toBe('unchecked');
  expect(outcomeOf({ ...all, holes: all.holes.map((h: any) => ({ ...h, named: true })) }).mark).toBe('pass');
});

it('余量小的建议：引擎叫人写明靠谁定位，页面上说的是点哪个按钮', () => {
  const got = structuredClone((real as any).small);
  const low = got.report.items.find((i: any) => i.category === 'low_margin');
  low.suggestions[0].text = '这里要是有意留小、靠它定位的，写明靠 i1 定位；是两个齿轮的齿咬在一起的，写明它们是一对';
  const text = JSON.stringify(outcomeOf(got).model!.issues ?? outcomeOf(got).model);
  expect(text).toContain('靠它定位的，点下面「和它之间的空不判」；两个齿轮咬在一起的也这样点');
  expect(text).not.toContain('写明');
});
