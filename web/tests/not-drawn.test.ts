import { expect, it } from 'vitest';
import { type Item, NEW, changed, itemOf, lackOf, nameOf, stateOf, toggle } from '../src/assemble/notDrawn';

const parts = { a: { label: '肩', sha256: '1' }, b: { label: '臂', sha256: '2' } };
const wire: Item = { kind: 'wire', label: '肩的线', at: ['a'] };
const said = (by: 'person' | 'ai', then: Record<string, string>, items: Item[] = []) => stateOf({ parts, not_drawn: { by, parts: then, items } }, null);
const same = { a: '1', b: '2' };

it('只有人说的、件一个没变，才算说过', () => {
  expect(said('person', same)).toEqual({ at: 'said', items: [] });
  expect(said('ai', same)).toMatchObject({ at: 'again', why: 'AI 填的，没人看过' });
  expect(said('person', { a: '1' })).toMatchObject({ at: 'again', why: '件变了（加了 臂）' });
  expect(said('person', { ...same, c: '3' })).toMatchObject({ at: 'again', why: '件变了（少了 c）' });
  expect(said('person', { a: '1', b: '9' }, [wire])).toMatchObject({ at: 'again', why: '件变了（换了 臂）', items: [wire] });
  expect(stateOf({ parts, not_drawn: {} }, null)).toEqual({ at: 'none' });
});
it('上次在页面上说的只当底稿；别的包、一个件都对不上的不拿来用', () => {
  const before = { parts: same, labels: { a: '肩', b: '臂' }, items: [wire] };
  expect(stateOf({ parts, not_drawn: {} }, before)).toEqual({ at: 'again', items: [wire], why: '上次说过' });
  expect(stateOf({ parts, not_drawn: {} }, { ...before, parts: { ...same, c: '3' }, labels: { ...before.labels, c: '手' } })).toMatchObject({ why: '件变了（少了 手）' });
  expect(stateOf({ parts, not_drawn: {} }, { ...before, parts: { x: '1' } })).toEqual({ at: 'none' });
  expect(changed(Object.fromEntries(['p', 'q', 'r', 's'].map((k) => [k, '']).concat(Object.entries(same))), parts)).toBe('少了 p、q、r 等 4 件');
});
it('种类、挨着谁、「别的」是什么，都要人说；名字替他起，重了往后数', () => {
  expect(lackOf(NEW)).toBe('先选是什么');
  expect(lackOf({ ...NEW, kind: 'wire' })).toBe('点它挨着的件');
  expect(lackOf({ ...NEW, kind: 'other', at: ['a'], note: ' ' })).toBe('写一下是什么');
  const now = toggle(toggle({ ...NEW, kind: 'wire' }, 'a'), 'b');
  expect([lackOf(now), nameOf(now, parts, []), nameOf(now, parts, [wire]), nameOf({ ...now, name: ' 主线 ' }, parts, [wire])]).toEqual([null, '肩的线', '肩的线（第 2 个）', '主线']);
  expect(itemOf(now, parts, [])).toEqual({ kind: 'wire', label: '肩的线', at: ['a', 'b'] });
  expect(toggle(now, 'a').at).toEqual(['b']);
});
