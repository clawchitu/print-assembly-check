import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../src/App';
import { detailOf, fitText } from '../src/model/detail';
import { buildModel } from '../src/model/model';
import { labelsOf } from '../src/model/scene';
import { headline } from '../src/model/verdict';
// @ts-expect-error 纯 JS
import { sanitize } from '../tools/report-id.mjs';
import { designBundle } from './fixtures';

type B = ReturnType<typeof designBundle>;
const copy = (name = 'original'): B => structuredClone(designBundle(name));
const at = (b: B, id: string): any => b.report.items.find((i) => i.id === id)!;
const entryText = (b: B) => {
  const m = buildModel(b);
  return detailOf(m, m.issues.find((i) => i.id === '14c.entry')!).body[0].text;
};
afterEach(() => {
  cleanup();
  vi.stubGlobal('fetch', undefined);
});

describe('报告里不止一步', () => {
  it('别的步骤不通过，页面上看得到，也不说没查', async () => {
    const b = copy();
    b.report.package.name = '别的装配';
    b.report.items = [
      { id: '1.final_clear', step: '1', title: '甲', status: 'pass', summary: '好' },
      { id: '2.path', step: '2', title: '乙', status: 'fail', summary: '被挡住' },
    ];
    vi.stubGlobal('fetch', async (u: string) =>
      Response.json(u.includes('assembly') ? b.assembly : u.includes('meshes') ? {} : u.includes('samples') ? [] : b.report));
    history.replaceState(null, '', '/r/abcdef');
    const { container } = render(<App />);
    await waitFor(() => expect(container.querySelector('.verdict')).toBeTruthy());
    expect(container.textContent).toMatch(/装不上/);
    expect(container.textContent).toContain('第 2 步 装不上');
    expect(container.textContent).not.toContain('这里没列的都没查');
  });

  it('样例表取不到要说一声，不能是空白', async () => {
    vi.stubGlobal('fetch', async () => { throw new TypeError('断网'); });
    history.replaceState(null, '', '/');
    // 样例表读过一次会记住，这里要一份没读过的
    vi.resetModules();
    const { App: Fresh } = await import('../src/App');
    render(<Fresh />);
    expect(await screen.findByText(/取不到/)).toBeTruthy();
  });
});

describe('没被挡住的偏差要写「以上」', () => {
  it('只查 14c，没有定位那一条', () => {
    const b = copy();
    b.report.items = b.report.items.filter((i) => i.step === '14c');
    expect(entryText(b)).toContain('2.0 mm 以上');
  });
  it('又加了一点孔偏，两个数不相等', () => {
    const b = copy();
    const e = at(b, '14c.entry');
    for (const l of e.details.layers) if (String(l.source).startsWith('活动件')) l.expected_offset_mm = 2.03;
    expect(entryText(b)).toContain('2.0 mm 以上');
  });
  it('两头都看不出来，就说可能不止', () => {
    const b = copy();
    b.report.items = b.report.items.filter((i) => i.step === '14c');
    at(b, '14c.entry').summary = '找孔风险';
    expect(entryText(b)).toContain('2.00 mm（可能不止）');
  });
});

describe('松紧定不下来', () => {
  const unsure = () => {
    const b = copy();
    at(b, '14c.fits').status = 'unchecked';
    for (const n of [0, 2]) Object.assign(at(b, '14c.fits').details.layers[n], { fit: 'clash', fit_at_loosest: 'tight' });
    return b;
  };
  it('不说装不上，两头都写出来', () => {
    const m = buildModel(unsure());
    expect(headline(m, 14)).not.toContain('装不上');
    const rows = detailOf(m, m.issues.find((i) => i.id === '14c.fits')!).evidence!.rows;
    expect(rows[0][3]).toEqual({ text: '过盈太大，压不进到紧配合之间', tone: undefined });
  });
  it('两头都压不进才是装不上', () => {
    const b = unsure();
    for (const n of [0, 2]) at(b, '14c.fits').details.layers[n].fit_at_loosest = 'clash';
    expect(headline(buildModel(b), 14)).toContain('装不上');
  });
  it('没找到孔不写成没写', () => expect(fitText({ fit: null })).toBe('没找到孔'));
});

it('孔径不对、又有一点点偏时，标注说孔径', () => {
  const b = copy('deck_offset');
  const h = at(b, '14c.holes').details.holes.find((x: any) => x.problems.length);
  Object.assign(h, { offset_mm: 0.02, problems: ['孔径：说明写 3，模型是 3.400'] });
  const m = buildModel(b);
  const text = labelsOf(m, m.issues.find((i) => i.id === '14c.holes')!).flatMap((l) => l.lines).join('');
  expect(text).toContain('孔径：说明写 3，模型是 3.400');
});

it.each(['file:///Users/me/a.step', '模型:/Users/me/a.step', '见 https://a.com/x 和 /home/me/a'])('%s 要拦下', (p) => {
  expect(() => sanitize({ notes: [p] })).toThrow('本机路径');
});
it('网址和相对路径照常放行', () => {
  expect(() => sanitize({ notes: ['https://a.com/docs/home/x', 'parts/tmp/a.step'] })).not.toThrow();
});
