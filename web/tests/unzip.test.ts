// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { folderOf, unzip } from '../src/assemble/unzip';
import { zip } from './zip';

const file = (b: Uint8Array<ArrayBuffer>) => new File([b], 'x.zip');
describe('打开 zip', () => {
  it.each([true, false])('压过的、没压的都读得出来，只留文件名', async (squeeze) => {
    const got = await unzip(file(zip({ 'bench.json': '{"名":1}', 'parts/a.step': 'ISO '.repeat(500), 'empty/': '' }, { squeeze })));
    expect(got.map((f) => f.name)).toEqual(['bench.json', 'a.step']);
    expect(await got[0].text()).toBe('{"名":1}');
    expect(await got[1].text()).toBe('ISO '.repeat(500));
  });
  it('不是 zip、断了的、大小写得不对的都不收', async () => {
    const good = zip({ 'a.step': 'x'.repeat(3000) });
    for (const bad of [new Uint8Array(0), new TextEncoder().encode('hello'), good.slice(0, -30), good.slice(20), zip({ 'a.step': 'x'.repeat(3000) }, { lie: -10 }), zip({ 'a.step': 'x' }, { lie: 5 })]) await expect(unzip(file(bad))).rejects.toThrow('这个 zip 读不了');
    await expect(unzip(file(zip({ 'a.step': 'x' }, { lie: 600 * 1024 * 1024 })))).rejects.toThrow('太大了');
    // 苹果电脑压的多带的那份不是零件
    expect((await unzip(file(zip({ 'a.step': 'x', '__MACOSX/._a.step': 'y' })))).map((f) => f.name)).toEqual(['a.step']);
    expect(folderOf((await unzip(new File([zip({ '里/a.step': 'x' })], '甲.zip')))[0])).toBe('甲.zip/里');
  });
});
