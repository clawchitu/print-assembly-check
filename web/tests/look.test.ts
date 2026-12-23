// 真浏览器的走查分成几份并着跑：每一页每个大小都有人看，只看一次，慢的不挤在一起。
import { expect, it } from 'vitest';
// @ts-expect-error 工具是 js，没有类型
import { deal } from '../tools/look-deal.mjs';

const PLACES = [{ name: '一般' }, { name: '另一页' }, { name: '再一页' }, { name: '只有字', cost: 0.3 }, { name: '最重', cost: 3 }];

const work = [{ deep: true }, {}, {}, { deep: true }, {}].flatMap((size, w) => PLACES.map((place: { name: string; cost?: number }) => ({ size, place, w })));
const weigh = (jobs: typeof work) => jobs.reduce((n, { size, place }) => n + (place.cost ?? 1) * (size.deep ? 5 : 1), 0);

it.each([1, 2, 4, 7])('分 %i 份：不漏、不重、轻重差不多', (of) => {
  const parts: (typeof work)[] = Array.from({ length: of }, (_, i) => deal(work, { n: i + 1, of }));
  expect(new Set(parts.flat())).toEqual(new Set(work));
  expect(parts.flat()).toHaveLength(work.length);
  expect(Math.max(...parts.map(weigh)) - Math.min(...parts.map(weigh))).toBeLessThanOrEqual(15);
  expect(deal(work, undefined)).toHaveLength(work.length);
});
