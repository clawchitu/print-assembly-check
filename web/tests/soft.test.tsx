// @vitest-environment jsdom
// 件是不是软的：装配包写的照抄、只读；人点的标明是人说的；名字像软的才问。
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import sample from '../public/parts/walle_step14.json';
import { carry } from '../src/assemble/ask';
import type { Features } from '../src/assemble/features';
import { benchOf, findPackage } from '../src/assemble/package';
import { LIKELY, lostSoft, SoftAsk, SoftMark } from '../src/assemble/Soft';
import type { BenchPart, Parts } from '../src/assemble/useParts';
import { usable } from '../src/assemble/valid';

afterEach(cleanup);
const features = sample.parts[0].features as unknown as Features;
const up = {} as Parts;
const part = (more: Partial<BenchPart>): BenchPart => ({ id: 'a', name: '小臂', kind: 'printed', features, mesh: 'm', ...more });
const packed = (soft?: boolean, label = '小臂') => (benchOf({ schema: 'pac.assembly/2', name: '臂', parts: { a: { file: 'a.step', sha256: features.sha256, label, ...(soft !== undefined && { soft }) } }, steps: [] } as unknown as Parameters<typeof benchOf>[0], null, [{ id: 'a', features, mesh: 'm' }], 0).parts as BenchPart[])[0];

it('装配包写了软的：照交，页面上只读', () => {
  expect(carry(packed(true))).toEqual({ kind: 'printed', soft: true });
  render(<><SoftMark p={packed(true)} /><SoftAsk p={packed(true)} on up={up} /></>);
  expect(document.body.textContent).toBe('软的 · 要改，在装配包里改');
  expect(screen.queryByRole('button')).toBeNull();
});
it('装配包没写：不替人交；名字像软的，说一句当硬的查', () => {
  expect(carry(packed())).toEqual({ kind: 'printed' });
  const { container } = render(<SoftAsk p={packed()} on up={up} />);
  expect(container.textContent).toBe('');
  render(<SoftAsk p={packed(undefined, '脚垫')} on={false} up={up} />);
  expect(document.body.textContent).toBe('包里没写它是软的，当硬的查');
});
it('库里的、样例的不给点', () => {
  render(<><SoftAsk p={part({ library: 'x', name: '橡胶' })} on up={up} /><SoftAsk p={part({ sample: true })} on up={up} /></>);
  expect(document.body.textContent).toBe('');
});
it.each([['TPU 指尖', true], ['左硅胶垫', true], ['密封垫圈', true], ['tpu_pad', true], ['M3 垫片', false], ['弹簧垫圈', false], ['垫块', false], ['手掌', false]])('%s：问不问 %s', (name, asks) => {
  expect(LIKELY.test(name)).toBe(asks);
});
it.each(['true', 1, null])('装配包里 soft 写成 %j：不收，不当成硬的', async (soft) => {
  const text = JSON.stringify({ schema: 'pac.assembly/2', name: '臂', parts: { pad: { file: 'a.step', sha256: 'a', soft } }, steps: [] });
  await expect(findPackage([new File([text], 'assembly.json')])).rejects.toThrow('assembly.json 里 pad 的 soft 要写 true 或 false');
});
it('存下来的台面：软不软写了两处、写坏的不收', () => {
  const saved = (more: object) => ({ schema: 'pac.bench/1', count: 1, parts: [{ id: 'a', name: '垫子', kind: 'printed', sha256: 'a', ...more }], pieces: [], steps: [], own: null });
  for (const good of [{}, { soft: true }, { soft: false }, { extra: { soft: true } }]) expect(usable(saved(good))).toBe(true);
  for (const bad of [{ extra: { soft: false }, soft: true }, { soft: 'true' }, { extra: { soft: 1 } }, { library: 'x', soft: true }, { library: 'x', extra: { soft: true } }]) expect(usable(saved(bad))).toBe(false);
});
it('以前存的台面没记软不软：看得出来，好叫人重新放一次', () => {
  expect(lostSoft([part({ extra: { model: 'exact' } }), part({ library: 'x' })])).toBe(true);
  expect(lostSoft([packed(), part({})])).toBe(false);
  expect(lostSoft([])).toBe(false);
});
