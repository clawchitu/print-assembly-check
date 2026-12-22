// 自己填的线：交给引擎的坐标、名字、差什么
import { expect, it } from 'vitest';
import type { Table } from '../src/assemble/table';
import { EMPTY, type Own } from '../src/move/own';
import { dropWire, freshWire, gapsOf, isSame, setWire, wiresFor, wiresOf } from '../src/move/wires';

const name = (id: string) => ({ a: '底座', b: '手臂' })[id] ?? id;
const wire = { id: 'own-1', points: [{ on: 'a', at: [1, 2, 3] as [number, number, number] }, { on: 'b', at: [1, 2, 3] as [number, number, number] }], length: 180, grams: null };
const own: Own = { ...EMPTY, wires: [wire] };
/** b 绕 z 转 90°，再挪到 (10, 0, 5)；a 在原处 */
const table = { pieces: [{ id: 'a', pose: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0] }, { id: 'b', pose: [0, -1, 0, 10, 1, 0, 0, 0, 0, 0, 1, 5] }] } as unknown as Table;

it('点跟着件走：交的是件现在的位置乘上件自己的坐标', () => {
  expect(wiresFor(own, table, ['a', 'b'], name)).toEqual([{ id: 'own-1', label: '底座的线', length: { value: 180, source: 'measured' }, points: [{ on: 'a', at: [1, 2, 3] }, { on: 'b', at: [8, 1, 8] }] }]);
});
it('经过的件拿走了：只交线长，引擎报没写走线点', () => {
  expect(wiresFor(own, table, ['a'], name)[0]).not.toHaveProperty('points');
  expect(gapsOf(own, ['a'], name)).toEqual(['底座的线没查：经过的件拿走了']);
});
it('没填全的有什么交什么，重量不丢；差什么要说', () => {
  const two = setWire(setWire(own, { ...wire, id: 'own-2', length: null }), { ...wire, id: 'own-3', points: wire.points.slice(1, 2) });
  expect(wiresFor(setWire(two, { id: 'own-4', points: wire.points.slice(1), length: null, grams: 100 }), table, ['a', 'b'], name).slice(1)).toEqual([
    { id: 'own-2', label: '底座的线（第 2 根）', points: expect.any(Array) },
    { id: 'own-3', label: '手臂的线', length: { value: 180, source: 'measured' } },
    { id: 'own-4', label: '手臂的线（第 2 根）', mass_g: { value: 100, source: 'measured' } },
  ]);
  expect(gapsOf(two, ['a', 'b'], name)).toEqual(['底座的线（第 2 根）没查：没填线长', '手臂的线没查：还没点到另一头']);
  expect(gapsOf(own, ['a', 'b'], name)).toEqual([]);
});
it('编号避开装配包里的；先填重量也留得住；全空了才去掉', () => {
  expect(freshWire(EMPTY, [{ id: 'OWN-1' }])).toBe('own-2');
  const blank = { id: 'own-1', points: [], length: null, grams: 5 };
  expect(wiresOf(setWire(EMPTY, blank))).toEqual([blank]);
  expect(wiresOf(setWire(own, { ...blank, grams: null }))).toEqual([]);
  expect(wiresOf(dropWire(own, 'own-1'))).toEqual([]);
});
it('同一处点两下只算一个', () => {
  expect([isSame([0, 0, 0], [0, 1, 1]), isSame([0, 0, 0], [0, 0, 3])]).toEqual([true, false]);
});
