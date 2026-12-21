// 引擎会写出来、但样例里没有的情况。每条都对应一个真出现过的错法。
import { expect, it } from 'vitest';
import { detailOf } from '../src/model/detail';
import { buildModel } from '../src/model/model';
import { labelsOf } from '../src/model/scene';
import { headline } from '../src/model/verdict';
import { designBundle } from './fixtures';

const setup = (edit: (at: (id: string) => any, items: any[]) => void) => {
  const b = structuredClone(designBundle('original'));
  edit((id) => b.report.items.find((i) => i.id === id)!, b.report.items);
  const m = buildModel(b);
  return { m, get: (id: string) => m.issues.find((i) => i.id === id)! };
};
const row = (e: ReturnType<typeof detailOf>, i: number) => e.evidence!.rows[i].map((c) => c.text);

it('压不进：归「装不上」，不说「能装上」', () => {
  const { m, get } = setup((at) => {
    Object.assign(at('14c.press'), { status: 'fail', summary: '顶板 过盈太大，压不进' });
    at('14c.fits').status = 'fail';
    at('14c.fits').details.layers[2].fit = 'clash';
  });
  expect(headline(m, 14)).toBe('装不上；另有 2 项没查');
  expect(get('14c.press').category).toBe('cannot_assemble');
});

it.each(['14c.press', '14c.fits', '14c.path', '14c.holes', '14a.final_clear'])('%s 没查：不说「能装上」', (id) => {
  const { m } = setup((at) => { at(id).status = 'unchecked'; });
  expect(headline(m, 14)).toMatch(/^难装，装上后拆不出；.+等 3 项没查$/);
});

it('算不出偏差的盲孔不写「看得见」，照登原因', () => {
  const why = '会动的件，没有写怎么对位，或算不出它能跑多远';
  const { m, get } = setup((at) => Object.assign(at('14c.entry').details.layers[1], { expected_offset_mm: null, status: 'unchecked', source: why }));
  const r = row(detailOf(m, get('14c.entry')), 1);
  expect(r).not.toContain('看得见');
  expect(r[1]).toBe(`算不出：${why}`);
  expect(labelsOf(m, get('14c.entry'))[1].lines[1]).toBe(why);
});

it('孔没找到：整句照登，不拼出「偏 没写」或 NaN', () => {
  const { m, get } = setup((at) => {
    at('14c.entry').details.layers[2] = { hole: 'palm.A_l.deck', status: 'fail', why: '没找到孔' };
  });
  const i = get('14c.entry');
  expect(detailOf(m, i).body[0].text).toBe(i.summary);
  expect(JSON.stringify([detailOf(m, i).evidence, labelsOf(m, i)])).not.toMatch(/NaN|偏 没写/);
});

it('孔径不对：标注写哪里不对，不写「偏 0.00 mm」', () => {
  const { m, get } = setup((at) => {
    at('14c.holes').status = 'fail';
    at('14c.holes').details.holes[2].problems = ['孔径 2.20，说明写 2.00'];
  });
  expect(labelsOf(m, get('14c.holes'))[2].lines[0]).toBe('顶板孔：孔径 2.20，说明写 2.00');
});

it.each([['clash', '过盈太大，压不进'], ['loose', '松，间隙大'], ['self_tap', '自攻'], ['新的', '不认识的配合']])('配合 %s 写成「%s」，不写「没写」', (fit, text) => {
  const { m, get } = setup((at) => { at('14c.fits').details.layers[2].fit = fit; });
  expect(row(detailOf(m, get('14c.fits')), 2)[3]).toBe(text);
  expect(labelsOf(m, get('14c.fits'))[2].lines[0]).toContain(text);
});

it('两处定位，各用各的数', () => {
  const { m, get } = setup((at, items) => {
    const c = structuredClone(at('14b.locating'));
    Object.assign(c, { id: '13b.locating', step: '13b' });
    Object.assign(c.details.play, { max_free_mm: 0.3, unbounded: false });
    items.unshift(c);
  });
  expect(detailOf(m, get('14c.entry')).body[0].text).toContain('2.0 mm 以上');
  expect(JSON.stringify(labelsOf(m, get('14c.entry')))).not.toContain('0.30');
});

it('两种拆法都行：不替引擎挑，整句照登', () => {
  const { m, get } = setup((at) => { at('14c.removal').details.after_removing[0].ok = true; });
  const d = detailOf(m, get('14c.removal'));
  expect(d.remedies).toEqual([]);
  expect(d.body[0].text).toBe(get('14c.removal').summary);
});

it('只因为工具太短而不行的那一侧，表里写得出来', () => {
  const { m, get } = setup((at) => { at('14c.removal').details.direct[0].blocked_by = []; });
  expect(row(detailOf(m, get('14c.removal')), 0)[2]).toContain('最短只有 30 mm');
});

it('axis.point 写在轴上别的地方，尺寸线还是从销底量起', () => {
  const b = structuredClone(designBundle('original'));
  b.assembly.steps.at(-1)!.axis!.point = [-6, 22.2, 60];
  const m = buildModel(b);
  expect(labelsOf(m, m.issues.find((i) => i.check === 'removal')!)[0].at[2]).toBeCloseTo(13.2, 2);
});
