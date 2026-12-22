// 成组的螺丝：说明里写一条，报告里一颗一颗。三份都是真引擎跑出来的（两块板、四颗销；four 的第 3 个孔小一圈）。
import fs from 'node:fs';
import path from 'node:path';
import { laterText } from '../src/model/words';
import { describe, expect, it } from 'vitest';
import { copyText } from '../src/model/copy';
import { buildModel, forHumans } from '../src/model/model';
import { writeOut } from '../src/model/repeat';
import { buildScene, labelsOf } from '../src/model/scene';
import type { Bundle, RawAssembly } from '../src/model/types';
import { askedOf, changeText } from '../src/model/requirements';
import { headline } from '../src/model/verdict';
import { parseRoute, reportPath } from '../src/route';

const read = (f: string) => JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'repeat', f), 'utf8'));
const load = (n: string): Bundle => ({ id: n, report: read(`${n}.json`), assembly: read(`${n}.assembly.json`), meshes: Object.fromEntries(['top', 'low', 'p#1', 'p#2', 'p#3', 'p#4'].map((p) => [p, { file: `${p}.glb` }])) });
const four = buildModel(load('four'));

describe('展开', () => {
  it('动作、零件、孔和报告里的编号一样，坐标加上偏移', () => {
    expect(four.actions.filter((a) => a.step === 2 || a.step === 24).map((a) => [a.raw.id, a.raw.part, a.raw.title, a.raw.axis!.point, a.raw.through])).toEqual(
      [[8, 0], [0, 8], [-8, 0], [0, -8]].map(([x, y], i) => [`24c#${i + 1}`, `p#${i + 1}`, `四颗销（${i + 1}/4）`, [x, y, 10], [`a#${i + 1}`, `b#${i + 1}`]]),
    );
    expect(four.bundle.assembly.holes!.find((h) => h.id === 'b#3')).toMatchObject({ part: 'low', label: '下板', from: [-8, 0, 3], to: [-8, 0, 0] });
    const known = new Set(four.actions.map((a) => a.raw.id));
    expect(four.issues.every((i) => known.has(i.raw.step))).toBe(true);
    expect(four.actions.map((a) => a.raw.id)).toEqual(Object.entries(four.bundle.report.actions!).filter(([, a]) => a.action !== 'state').map(([k]) => k));
  });
  it('每颗自己的件上的孔、扶住对准的孔：和引擎一样补上第几个；不成组的不动', () => {
    const a = load('four').assembly;
    a.parts = { top: a.parts.top, ...Object.fromEntries([1, 2, 3, 4].map((k) => [`low#${k}`, a.parts.low])) };
    a.steps.push({ id: '24b', action: 'hold', part: 'top', title: '扶住', for_holes: ['a', 'x'] });
    delete (a.holes![0] as any).label;
    const out = writeOut(a);
    expect(out.holes!.map((h) => h.part)).toEqual(['top', 'top', 'top', 'top', 'low#1', 'low#2', 'low#3', 'low#4']);
    expect(out.holes![0].label).toBe('a');
    expect(out.steps.at(-1)!.for_holes).toEqual(['a#1', 'a#2', 'a#3', 'a#4', 'x']);
    const plain: RawAssembly = { parts: {}, steps: [{ id: '1', action: 'state', title: '' }] };
    expect(writeOut(plain)).toEqual(plain);
  });
});

describe('页面上', () => {
  it('四颗各标各的：只有第 3 颗不通过，其余还有没查的，不标通过', () => {
    expect(four.actions.map((a) => [a.n, a.mark])).toEqual([[1, 'unchecked'], [2, 'unchecked'], [3, 'cannot_assemble'], [4, 'unchecked']]);
    expect(four.issues.filter((i) => i.status === 'fail').every((i) => i.action === 3)).toBe(true);
  });
  it('一颗都没查出毛病，也因为视线、松紧没查，不算通过', () => {
    const m = buildModel(load('four_ok'));
    expect(m.steps.map((s) => s.mark)).toEqual(['unchecked', 'unchecked']);
    expect(headline(m, 24)).toBe('查过的都没问题；视线、打印后松紧没查');
  });
  it('内部编号不露出来：结论、每一条、复制的正文', () => {
    expect(headline(four, 24)).toBe('Φ2 销（第 3 个）被下板挡住，装不上；另有 9 项没查');
    const shown = [...four.issues.flatMap((i) => [i.summary, i.reason]), ...four.issues.map((i) => copyText(four, i).split('【编号】')[0]), four.firstLine, ...four.steps.map((s) => s.name + s.conclusion)];
    expect(shown.filter((t) => /[\w.]#\d/.test(t))).toEqual([]);
  });
  it('一颗带一片垫片：垫片跟着自己那颗装上；引擎还不会查的写法，不露字段名', () => {
    const b = load('four');
    b.assembly.steps[1].with = ['w'];
    for (let k = 1; k < 5; k++) { b.assembly.parts[`w#${k}`] = { ...b.assembly.parts['p#1'], label: '垫片' }; b.meshes[`w#${k}`] = { file: 'w.glb' }; }
    const i = b.report.items.find((x) => x.id === '24c#2.path')!;
    Object.assign(i, { status: 'unchecked', category: null, summary: '未查：用到了本版还不会查的写法：in、with、head_diameter、head_height、将来的', reason: '用到了本版还不会查的写法：in、with、head_diameter、head_height、whatever' });
    const m = buildModel(b);
    expect(buildScene(m, 24, 2, null).parts.map((p) => p.name)).toEqual(['top', 'low', 'p#1', 'w#1', 'p#2', 'w#2']);
    expect(m.issues.find((x) => x.id === '24c#2.path')!.reason).toBe('用到了本版还不会查的写法：在哪一摊上装、跟着装上的垫片、螺丝头、垫片或插头的尺寸、一种新写法');
  });
  it('没写名称、没写完整计划：步骤不叫「24c（1/4）」', () => {
    const m = buildModel(load('four_bare'));
    expect(m.steps.map((s) => s.name)).toEqual(['没写名称', '没写名称']);
    expect(m.actions[0].raw.title).toBe('没写名称（1/4）');
  });
  it('3D 画到第 3 颗为止，标在第 3 个孔上，切面过它的轴', () => {
    const i = four.issues.find((x) => x.id === '24c#3.path')!;
    const s = buildScene(four, i.step, i.action, i);
    expect(s.parts.map((p) => p.name)).toEqual(['top', 'low', 'p#1', 'p#2', 'p#3']);
    expect(s.axis!.point).toEqual([-8, 0, 10]);
    expect(s.missing).toEqual([]);
    expect(labelsOf(four, four.issues.find((x) => x.id === '24c#2.holes')!).map((l) => l.at.slice(0, 2))).toEqual([[0, 8], [0, 8]]);
  });
  it('网址里的 # 转义过，读回来还是同一条', () => {
    const url = new URL(reportPath('r-0123456789abcdef', '24c#3.path'), 'https://x.test');
    expect(url.hash).toBe('#24c%233.path');
    expect(parseRoute(url.pathname, url.hash)).toMatchObject({ issue: '24c#3.path' });
  });
  it('标签一模一样的几个：不管成不成组，都说第几个，不露零件名', () => {
    const say = (labels: Record<string, string>, text: string) => {
      const b = load('four');
      const old = b.assembly.parts['p#1'];
      b.assembly.parts = { top: b.assembly.parts.top, low: b.assembly.parts.low, ...Object.fromEntries(Object.entries(labels).map(([k, label]) => [k, { ...old, label }])) };
      return forHumans(b, text);
    };
    expect(say({ screw_a: 'M3 螺丝', screw_b: 'M3 螺丝' }, 'M3 螺丝 screw_b 被上板挡住')).toBe('M3 螺丝（第 2 个）被上板挡住');
    expect(say({ nut: '螺丝', 'M3#7': '螺丝' }, '螺丝 M3#7 被上板挡住')).toBe('螺丝（第 2 个）被上板挡住');
    expect(say({ 'p#1': 'Φ2  销', 'p#2': 'Φ2  销' }, 'Φ2 销 p#1 被上板挡住')).toBe('Φ2 销（第 1 个）被上板挡住'.replace('Φ2 ', 'Φ2  '));
    const ten = Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`p#${i + 1}`, 'Pin']));
    expect(say(ten, 'Pin p#1 被 Pin p#10 挡住')).toBe('Pin（第 1 个）被 Pin（第 10 个）挡住');
  });
  it('没有动作作上下文的几处，也说得清是哪一颗', () => {
    const b: any = load('four');
    b.report.inputs['p#3'].problem = '缺文件';
    const m = buildModel(b);
    expect(m.problems.map((p) => p.text)).toEqual(['Φ2 销（第 3 个）：缺文件']);
    expect(changeText(m, { ref: 'holes.a#3', kind: 'changed', before: { fit: 'slip' }, after: { fit: 'tight' } })).toMatch(/^「上板（第 3 个）」孔：/);
    expect(changeText(m, { ref: 'parts.p#3', kind: 'removed', before: {}, after: null })).toMatch(/^「Φ2 销（第 3 个）」：/);
  });
  it('没固定的件说法一样时写成一行', () => {
    const b: any = load('four');
    b.report.requirements.entries['before.24c#4'] = { top: 'fixed', low: 'wobbly', 'p#1': 'wobbly', 'p#2': 'loose' };
    const m = buildModel(b);
    const said = askedOf(m, ['before.24c#4']);
    expect(said).toEqual(['- 做「四颗销（4/4）」之前，「下板」、「Φ2 销（第 1 个）」只被销或螺丝带着（不要改写成已固定）', '- 做「四颗销（4/4）」之前，「Φ2 销（第 2 个）」还没固定（不要改写成已固定）']);
  });
  it('人写的步骤名不改；孔的标签写成空的，用说明里的写法', () => {
    const b: any = load('four');
    b.report.plan.steps[1].name = '压销（1/2）';
    b.assembly.holes[1].label = '';
    const m = buildModel(b);
    expect(m.steps[1].name).toBe('压销（1/2）');
    expect(m.bundle.assembly.holes![6].label).toBe('b');
  });
});

it('只因为模型不准没查的，直接说是怎么回事；还有别的写法就照列', () => {
  expect(laterText('未查：用到了本版还不会查的写法：model')).toBe('未查：这一步用到的件，有的没照真的量过，画的只是大概样子，装不装得上说不准');
  // 靠别的件对位的销，写法是那个件带进来的：不能说成是销没量过
  expect(laterText('用到了本版还不会查的写法：model')).not.toContain('这个件');
  expect(laterText('用到了本版还不会查的写法：model、in')).toBe('用到了本版还不会查的写法：零件模型和实物像不像、在哪一摊上装');
});
