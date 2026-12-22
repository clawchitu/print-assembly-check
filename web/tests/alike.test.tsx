// 成组的几颗结果一样，合成一行；不一样的、拿不准的不合。
import fs from 'node:fs';
import path from 'node:path';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { alike, whichText } from '../src/model/alike';
import { copyText } from '../src/model/copy';
import { buildModel, issuesOf } from '../src/model/model';
import { IssueList } from '../src/ui/IssueList';
import { sample } from './fixtures';

const read = (f: string) => JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'repeat', f), 'utf8'));
const load = (n: string): any => ({ id: n, report: read(`${n}.json`), assembly: read(`${n}.assembly.json`), meshes: {} });
const four = buildModel(load('four'));
const rows = (m = four, check: string) => alike(m, issuesOf(m, 24).filter((i) => i.check === check)).map((r) => r.map((i) => i.id.slice(0, 5)));
afterEach(cleanup);

describe('合不合', () => {
  it('全一样的合成一行「4 颗」；有一颗不一样，它单独一行，另外几颗写明是哪几个', () => {
    expect(rows(four, 'sight')).toEqual([['24c#1', '24c#2', '24c#3', '24c#4']]);
    const fits = alike(four, issuesOf(four, 24).filter((i) => i.check === 'fits'));
    expect(fits.map((r) => whichText(four, r))).toEqual(['动作 3', '动作 1、2、4']);
    expect(whichText(four, alike(four, issuesOf(four, 24).filter((i) => i.check === 'sight'))[0])).toBe('4 颗');
  });
  it('通过、未查、不通过绝不合在一起，一条都不丢', () => {
    const all = issuesOf(four, 24);
    const got = alike(four, all);
    expect(got.every((r) => new Set(r.map((i) => i.status + i.category + i.check)).size === 1)).toBe(true);
    expect(got.flat().map((i) => i.id).sort()).toEqual(all.map((i) => i.id).sort());
  });
  it('没查的原因不同就分开；差在两位小数以后的算一样', () => {
    const b = load('four_ok');
    const at = (id: string) => b.report.items.find((i: any) => i.id === id);
    at('24c#2.sight').reason = '缺文件';
    at('24c#2.fits').summary = at('24c#2.fits').summary.replace('+0.100', '+0.101');
    at('24c#3.fits').summary = at('24c#3.fits').summary.replace('+0.100', '+0.120');
    const m = buildModel(b);
    expect(rows(m, 'sight')).toEqual([['24c#1', '24c#3', '24c#4'], ['24c#2']]);
    expect(rows(m, 'fits')).toEqual([['24c#1', '24c#2', '24c#4'], ['24c#3']]);
  });
  it('同名但不是同一个件挡住的分开；每颗自己的螺母算一样', () => {
    const b = load('four_ok');
    const row = b.assembly.parts.low;
    for (const k of ['rib_l', 'rib_r', 'nut#1', 'nut#2', 'nut#3', 'nut#4']) b.assembly.parts[k] = { ...row, label: k.startsWith('rib') ? '加强筋' : '螺母' };
    const set = (check: string, by: string[]) => by.forEach((p, i) => { b.report.items.find((x: any) => x.id === `24c#${i + 1}.${check}`).where = { parts: [p] }; });
    set('path', ['rib_l', 'rib_l', 'rib_r', 'rib_r']);
    set('press', ['nut#1', 'nut#2', 'nut#3', 'nut#4']);
    const m = buildModel(b);
    expect(rows(m, 'path')).toEqual([['24c#1', '24c#2'], ['24c#3', '24c#4']]);
    expect(rows(m, 'press')).toHaveLength(1);
  });
  it('两层孔同一个标签：坏在不同层的不合，坏在自己同一层的合', () => {
    const b = load('four');
    for (const h of b.assembly.holes) h.label = '支架';
    const at = (k: number) => b.report.items.find((i: any) => i.id === `24c#${k}.holes`);
    const bad = at(3);
    const put = (k: number, hole: string) => Object.assign(at(k), { ...bad, id: `24c#${k}.holes`, step: `24c#${k}`, anchors: [], summary: `支架（${hole}#${k}）孔径：说明写 2.2，模型是 1.800`, where: { parts: [], holes: [`${hole}#${k}`] } });
    put(1, 'a'); put(4, 'b'); put(3, 'b');
    expect(rows(buildModel(b), 'holes').filter((r) => !r.includes('24c#2'))).toEqual([['24c#1'], ['24c#3', '24c#4']]);
  });
  it.each([
    ['path', (k: number, h: string, i: any) => { i.summary += `；装好以后销不在 支架（${h}#${k}） 里，只是路过`; }],
    ['pin', (k: number, h: string, i: any) => { const why = `销在支架（${h}#${k}）里的那段是 1.90，不是 2.00`; Object.assign(i, { status: 'unchecked', summary: `未查：${why}`, reason: why, where: null, details: { reason: why } }); }],
  ])('两层孔同一个标签，孔号只在句子里（%s）：不同层不合', (check, put) => {
    const b = load('four_ok');
    for (const h of b.assembly.holes) h.label = '支架';
    ([[1, 'a'], [2, 'a'], [3, 'b'], [4, 'b']] as const).forEach(([k, h]) => put(k, h, b.report.items.find((x: any) => x.id === `24c#${k}.${check}`)));
    expect(rows(buildModel(b), check)).toEqual([['24c#1', '24c#2'], ['24c#3', '24c#4']]);
  });
  it('原句一样、证据里的数不一样：不合', () => {
    const b = load('four_ok');
    const layer = b.report.items.find((x: any) => x.id === '24c#4.entry').details.layers.at(-1);
    layer.expected_offset_mm = 0.08;
    expect(rows(buildModel(b), 'entry')).toEqual([['24c#1', '24c#2', '24c#3'], ['24c#4']]);
  });
  it('正好卡在 5 上的数，进位和引擎不一样，不合', () => {
    const b = load('four_ok');
    for (const [k, v] of [[2, '+0.125'], [3, '+0.130']]) { const i = b.report.items.find((x: any) => x.id === `24c#${k}.fits`); i.summary = i.summary.replace('+0.100', v); }
    expect(rows(buildModel(b), 'fits')).toEqual([['24c#1', '24c#4'], ['24c#2'], ['24c#3']]);
  });
  it('不成组的步骤一条都不合', () => {
    const m = sample('原样');
    expect(alike(m, m.issues).every((r) => r.length === 1)).toBe(true);
  });
});

describe('页面', () => {
  it('未查的条数还是 8；引擎这一版不查的两样合成一行，写明 8 条；内部编号不露', () => {
    const m = buildModel(load('four_ok'));
    const { container } = render(<IssueList model={m} step={24} openId={null} onOpen={() => {}} onGroup={() => {}} />);
    expect(screen.getByText('没查的 8 项')).toBeTruthy();
    expect([...container.querySelectorAll('.unchecked-row')].map((r) => r.textContent)).toEqual([expect.stringMatching(/^视线.*打印.*这一版引擎不查8 条$/)]);
    expect(container.textContent).not.toMatch(/#\d/);
  });
  it('链接指着第 2 颗，展开的就是第 2 颗，还能换到另一颗', () => {
    const m = buildModel(load('four_ok'));
    const onOpen = vi.fn();
    const { container } = render(<IssueList model={m} step={24} openId="24c#2.path" onOpen={onOpen} onGroup={() => {}} />);
    expect(container.querySelector('[data-issue="24c#2.path"]')!.textContent).toContain('现在看的是动作 2');
    fireEvent.click(screen.getByText('看动作 4'));
    expect(onOpen.mock.calls[0][0].id).toBe('24c#4.path');
  });
  it('复制给 AI：写明另外哪几颗一样；只有自己的不写', () => {
    const of = (id: string) => copyText(four, four.issues.find((i) => i.id === id)!);
    expect(of('24c#2.fits')).toContain('成组的另外几颗，这一项结果一样：动作 1、4');
    expect(of('24c#3.fits')).not.toContain('结果一样');
  });
});
