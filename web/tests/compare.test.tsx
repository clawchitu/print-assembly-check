import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { comparePairs, compareCoverage, incomparable, pairText, requirementChanges, requirementNotice } from '../src/model/compare';
import { buildModel } from '../src/model/model';
import { Compare } from '../src/pages/Compare';
import { idFrom } from '../src/pages/Home';
import { sample, sampleBundle } from './fixtures';

afterEach(cleanup);
const edit = (name: string, fn: (b: any) => void) => {
  const b: any = structuredClone(sampleBundle(name));
  fn(b);
  return buildModel(b);
};
const A = sample('原样');
const B = sample('试改 B');

describe('要求变了', () => {
  it('原样对试改 B：只列护板孔那一处，不盖过全页', () => {
    const c = requirementChanges(A, B);
    expect(c.map((x) => x.text)).toEqual(['护板孔：紧配合 → 滑配合（Ø2.0 → Ø2.2），零件模型也跟着改了']);
    expect(requirementNotice(c, comparePairs(A, B, 14))).toContain('其余对比不受影响');
  });

  it('零件没改、只改要求就过了的，不放进「解决了」', () => {
    const now = edit('原样', (b) => {
      b.assembly.holes[0].fit = 'slip';
      const p = b.report.items.find((i: any) => i.id === '14c.press');
      p.status = 'pass';
    });
    const p = comparePairs(A, now, 14).find((x) => x.id === '14c.press')!;
    expect(p.group).toBe('changed');
    expect(p.note).toContain('不算解决：零件没改');
  });

  it('零件和要求都改了，也不算解决', () => {
    const p = comparePairs(A, sample('试改 A'), 14).find((x) => x.id === '14c.press')!;
    expect(p.group).toBe('changed');
    expect(p.note).toContain('护板孔从紧配合改成滑配合');
    expect(p.note).toContain('把原来那版也查一遍');
    const { container } = render(<Compare left={A} right={sample('试改 A')} issueId={null} />);
    // 记号不能是勾
    expect(container.querySelector('[data-pair="14c.press"] svg')!.outerHTML).toContain('stroke-dasharray');
    expect(container.querySelector('.pair-solved')!.textContent).not.toContain('压不压得动');
  });

  it('要求改了才多出来的问题，注明来源', () => {
    const now = edit('原样', (b) => {
      b.assembly.holes[2].fit = 'slip';
      b.report.items.find((i: any) => i.id === '14c.fits').status = 'fail';
    });
    const p = comparePairs(A, now, 14).find((x) => x.id === '14c.fits')!;
    expect(p.group).toBe('appeared');
    expect(p.note).toContain('要求改了以后才有');
  });

  it('按报告写的「用到了什么」标：工具改了只标要用工具的，界限改了只标用到界限的', () => {
    const marked = (fn: (b: any) => void) => {
      const now = edit('原样', fn);
      return comparePairs(A, now, 14).filter((p) => p.affected).map((p) => p.id).sort();
    };
    expect(marked((b) => { b.assembly.tools.hex_1p5.reach.value = 60; })).toEqual(['14b.locating', '14c.entry', '14c.removal']);
    expect(marked((b) => { b.assembly.fit_rules.slip_max_clearance = 0.5; })).toEqual(['14c.entry', '14c.fits', '14c.path', '14c.press', '14c.removal']);
  });
  it('要查的动作改了，定位不到具体几条：整页只供参考', () => {
    const less = edit('原样', (b) => { b.assembly.steps = b.assembly.steps.filter((s: any) => s.id !== '14b'); });
    expect(requirementNotice(requirementChanges(A, less), comparePairs(A, less, 14))).toContain('下面的对比只供参考');
  });
  it('同一版和自己比，这组是空的', () => expect(requirementChanges(A, A)).toEqual([]));
});

describe('对比的规矩', () => {
  it('引擎版本不同、不是同一套零件，都不比', () => {
    expect(incomparable(A, B)).toBe('');
    expect(incomparable(A, edit('原样', (b) => { b.report.versions.engine = '9.9.9'; }))).toContain('不同版本的引擎');
    expect(incomparable(A, edit('原样', (b) => { b.report.package.name = '别的'; }))).toContain('不是同一套');
  });
  it('一边没查的，写清哪边没查、另一边怎么样', () => {
    const p = comparePairs(A, B, 14).find((x) => x.id === '14c.press')!;
    expect(pairText(p, A, B)).toMatch(/^原样不通过；试改 B 没查：/);
  });
  it('查的步骤说得清', () => expect(compareCoverage(A, B).text).toBe('两版都只查了第 14 步，其余 27 步未查'));

  it('页面：新冒出来的排前面，未查那组里不通过的一边露出类别，没有内部编号', () => {
    const { container } = render(<Compare left={A} right={B} issueId={null} />);
    const t = container.textContent!;
    expect(t.indexOf('新冒出来 1')).toBeLessThan(t.indexOf('还在 1'));
    expect(container.querySelector('[data-pair="14c.press"]')!.textContent).toContain('原样难装');
    expect(t).not.toMatch(/link_a|palm|servo_gr|pin_al|14[abc]|undefined|NaN/);
    expect(container.querySelector('.pair-unchecked [style*="--good"], .pair-unchecked .pass')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /一直通过 4/ }));
    expect(container.querySelectorAll('.pair-always_pass .pair')).toHaveLength(4);
  });
});

describe('按编号打开', () => {
  const [X, Y] = ['r-8b5564ae09d1f80c', 'r-0f9e57ba3fcf8205'];
  it('编号、整条链接、对比链接都认，别的不认', () => {
    expect(idFrom(` ${X} `)).toBe(`/r/${X}`);
    expect(idFrom(X.slice(2).toUpperCase())).toBe(`/r/${X}`);
    expect(idFrom(`https://x.com/r/${X}#14c.path`)).toBe(`/r/${X}`);
    expect(idFrom(`https://x.com/r/${X}..${Y}`)).toBe(`/r/${X}..${Y}`);
    for (const bad of ['', '你好', 'a/b', '../../etc', 'https://x.com/', 'de8b8d139e55', `${X}0`]) expect(idFrom(bad)).toBeNull();
  });
  it('只写前 8 位以上：只在知道的里找，正好一份才打开', () => {
    expect(idFrom('8b5564ae', [X, Y, X])).toBe(`/r/${X}`);
    expect(idFrom('r-8b5564ae0', [X, Y])).toBe(`/r/${X}`);
    expect(idFrom('8b5564a', [X, Y])).toBeNull();
    expect(idFrom('8b5564ae', [Y])).toBeNull();
    expect(idFrom('8b5564ae', [X, 'r-8b5564ae00000000'])).toBeNull();
  });
});
