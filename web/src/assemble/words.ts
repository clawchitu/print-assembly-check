// 拼装页上的话。
import type { Feature, Features } from './features';
import type { Stop } from './mate';

/** 毫米，两位小数；不写 -0.00 */
export const mm2 = (x: number) => (Math.abs(x) < 0.005 ? 0 : x).toFixed(2);
/** 比要的小，写出来就不能一样：0.996 要 1.00 时多写一位，不写成 1.00 */
export const mmBelow = (x: number, need: number): string => (x < need && x.toFixed(2) === need.toFixed(2) ? (Math.floor(x * 1000) / 1000).toFixed(3) : mm2(x));
export const dia = (d: number) => `Ø${d.toFixed(2)}`;
/** 说「谁的哪一处」时用 */
export const spotShort = (f: Feature) => (f.kind === 'plane' ? '一个平面' : `${f.kind === 'hole' ? '孔' : '轴'} ${dia(f.drawn_diameter)}`);
export const STOP: Record<Stop['kind'], string> = { tip_at_mouth: '尖在孔口', top_flush: '尾端和孔口平齐', shoulder: '台肩抵住孔口', tip_at_bottom: '尖到底' };

/** 找到几根轴、几个孔、几个平面；认不准的另数 */
export function countText(all: Features[]) {
  const fs = all.flatMap((f) => f.features);
  const n = (k: Feature['kind']) => fs.filter((f) => f.kind === k && f.certain).length;
  const unsure = fs.filter((f) => !f.certain).length;
  return `找到 ${n('shaft')} 根轴、${n('hole')} 个孔、${n('plane')} 个平面${unsure ? `，另有 ${unsure} 处认不准` : ''}`;
}
