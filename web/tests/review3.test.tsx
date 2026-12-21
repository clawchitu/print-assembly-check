// 收口：两类问题各写一条不变量，不再一个例子一个例子地补
import { cleanup, render, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../src/App';
import { detailOf } from '../src/model/detail';
import { buildModel, issuesOf } from '../src/model/model';
import { tallySteps } from '../src/model/verdict';
// @ts-expect-error 纯 JS
import { sanitize } from '../tools/report-id.mjs';
import { DESIGN, designBundle, sampleBundle, samples } from './fixtures';

afterEach(cleanup);
const copy = (): any => structuredClone(designBundle('original'));
const show = async (b: any) => {
  vi.stubGlobal('fetch', async (u: string) =>
    Response.json(u.includes('assembly') ? b.assembly : u.includes('meshes') ? {} : u.includes('samples') ? [] : b.report));
  history.replaceState(null, '', `/r/${b.id}`);
  const { container } = render(<App />);
  await waitFor(() => expect(container.querySelector('main')).toBeTruthy());
  return container.textContent!;
};

describe('报告里的每一条都在页面的某一步里', () => {
  const renumber = (to: (id: string) => string) => {
    const b = copy();
    for (const i of b.report.items) i.step = to(i.step);
    for (const s of b.assembly.steps) s.id = to(s.id);
    return b;
  };
  const cases: [string, any][] = [
    ...DESIGN.map((n): [string, any] => [n, designBundle(n)]),
    ...samples.map((s): [string, any] => [s.name, sampleBundle(s.name)]),
    ['总表外的步骤', renumber((id) => id.replace('14', '29'))],
    ['不是数字开头的步骤', renumber((id) => `L${id}`)],
    ['没有总表', (() => { const b = renumber((id) => id.replace('14', '3')); b.report.package.name = '别的'; return b; })()],
  ];
  it.each(cases)('%s', (_name, b) => {
    const m = buildModel(b);
    expect(m.steps.flatMap((s) => issuesOf(m, s.n))).toHaveLength(b.report.items.length);
    expect(tallySteps(m).reduce((n, t) => n + t.n, 0)).toBe(m.steps.length);
  });
  it('总表外的步骤不通过，页面上看得到', async () => {
    const b = copy();
    b.id = 'abcde1';
    b.report.items = [
      { id: '14c.path', step: '14c', title: '甲', status: 'pass', summary: '好' },
      { id: '29.path', step: '29', title: '乙', status: 'fail', summary: '被挡住' },
    ];
    expect(await show(b)).toMatch(/第 29 步\s*装不上/);
  });
  it('一条结果都没有时说出来', async () => {
    const b = copy();
    b.id = 'abcde2';
    b.report.items = [];
    expect(await show(b)).toContain('没有检查结果');
  });
});

describe('会偏多少，只抄引擎对这一段孔说的原话', () => {
  const body = (b: any) => {
    const m = buildModel(b);
    return detailOf(m, m.issues.find((i) => i.id === '14c.entry')!).body[0].text;
  };
  const entry = (b: any) => b.report.items.find((i: any) => i.id === '14c.entry');
  it('定位那条说的是另一根销，有上限', () => {
    const b = copy();
    Object.assign(b.report.items.find((i: any) => i.id === '14b.locating').details.play, { max_free_mm: 0.713, unbounded: false });
    expect(body(b)).toContain('2.0 mm 以上');
  });
  it.each([['没写名字，引擎用编号', undefined], ['名字里有标点', '左侧：A；上']])('%s，也认得出原话', (_n, label) => {
    const b = copy();
    const e = entry(b);
    for (const h of b.assembly.holes) {
      if (h.id !== 'link_a_l.A') continue;
      e.summary = e.summary.replaceAll(`${h.label} 是活动件`, `${label ?? h.id} 是活动件`);
      h.label = label;
    }
    expect(body(b)).toContain('2.0 mm 以上');
  });
  it('定位那条说的是另一根销，没有上限', () => {
    const b = copy();
    const e = entry(b);
    e.summary = e.summary.replace('≥2.0', '0.71');
    e.details.layers.find((l: any) => l.source.startsWith('活动件')).expected_offset_mm = 0.713;
    expect(body(b)).toContain('不扶能偏 0.71 mm，');
  });
});

it.each([
  'https://example.com,/Users/me/a.step', 'https://a.com/x、/Users/me/a.step', 'https://a.com/x;/home/me/a',
  '[源](https://a.com/x)/Users/me/a', 'https://a.com:/Users/me/a',
])('网址后面紧跟的本机路径：%s', (p) => {
  expect(() => sanitize({ notes: [p] })).toThrow('本机路径');
});
