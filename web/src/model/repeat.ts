// 成组的螺丝：说明里只写一条，加 `repeat`；报告里是一颗一颗的（见 docs/assembly-format.md「成组的螺丝」）。
// 展开的编号、名称和坐标要和引擎 `pac/package.py` 的 `_expand` 一样，不然报告里的编号对不上动作和孔。
import type { RawAssembly, Vec3 } from './types';

const moved = (p: Vec3, by: Vec3) => p.map((v, i) => Number((v + by[i]).toFixed(9))) as Vec3;

export function writeOut(a: RawAssembly): RawAssembly {
  const group = (name?: string) => (name === undefined ? undefined : a.patterns?.[name]);
  const copies = new Map((a.holes ?? []).map((h) => [h.id, group(h.repeat)?.length ?? 0]));
  const holes = a.holes?.flatMap(({ repeat, ...h }) =>
    group(repeat)?.map((by, i) => ({
      ...h,
      id: `${h.id}#${i + 1}`,
      label: h.label || h.id,
      // 每颗自己的件上的孔（比如每颗一个螺母），说明里写的是不带 # 的名字
      part: Object.hasOwn(a.parts, h.part) ? h.part : `${h.part}#${i + 1}`,
      from: moved(h.from, by),
      to: moved(h.to, by),
    })) ?? [h]);
  const steps = a.steps.flatMap(({ repeat, ...s }) => {
    const all = group(repeat);
    if (all) {
      return all.map((by, i) => ({
        ...s,
        id: `${s.id}#${i + 1}`,
        title: `${s.title ?? '没写名称'}（${i + 1}/${all.length}）`,
        part: `${s.part}#${i + 1}`,
        through: s.through?.map((h) => `${h}#${i + 1}`),
        ...(s.with && { with: s.with.map((p) => `${p}#${i + 1}`) }),
        axis: s.axis && { ...s.axis, point: moved(s.axis.point, by) },
      }));
    }
    // 扶住对准时写一个成组的孔，就是每一个都算
    if (s.action !== 'hold' || !s.for_holes) return [s];
    return [{ ...s, for_holes: s.for_holes.flatMap((h) => (copies.get(h) ? Array.from({ length: copies.get(h)! }, (_, i) => `${h}#${i + 1}`) : [h])) }];
  });
  return { ...a, holes, steps };
}
