// 成组的螺丝：说明里写一条，报告里一颗一颗。三份都是真引擎跑出来的（两块板、四颗销；four 的第 3 个孔小一圈）。
import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { copyText } from '../src/model/copy';
import { buildModel, forHumans } from '../src/model/model';
import { writeOut } from '../src/model/repeat';
import { buildScene, labelsOf } from '../src/model/scene';
import type { Bundle, RawAssembly } from '../src/model/types';
import { changeText } from '../src/model/requirements';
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
    expect(headline(m, 24)).toBe('已查的都通过；视线、打印后松紧没查');
  });
  it('内部编号不露出来：结论、每一条、复制的正文', () => {
    expect(headline(four, 24)).toBe('Φ2 销（第 3 个）被下板挡住，装不上；另有 9 项没查');
    const shown = [...four.issues.flatMap((i) => [i.summary, i.reason]), ...four.issues.map((i) => copyText(four, i).split('【编号】')[0]), four.firstLine, ...four.steps.map((s) => s.name + s.conclusion)];
    expect(shown.filter((t) => /[\w.]#\d/.test(t))).toEqual([]);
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
  it('人写的步骤名不改；孔的标签写成空的，用说明里的写法', () => {
    const b: any = load('four');
    b.report.plan.steps[1].name = '压销（1/2）';
    b.assembly.holes[1].label = '';
    const m = buildModel(b);
    expect(m.steps[1].name).toBe('压销（1/2）');
    expect(m.bundle.assembly.holes![6].label).toBe('b');
  });
});
