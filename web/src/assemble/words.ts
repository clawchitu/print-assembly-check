// 拼装页上的话。
import type { Feature, Features } from './features';
import type { Stop } from './mate';

/** 毫米，两位小数；不写 -0.00 */
export const mm2 = (x: number) => (Math.abs(x) < 0.005 ? 0 : x).toFixed(2);
export const dia = (d: number) => `Ø${d.toFixed(2)}`;
/** 一处叫什么：孔 2　Ø2.00 */
export const spotName = (f: Feature) =>
  f.kind === 'plane' ? `平面 ${f.id.slice(1)}　${f.area < 10 ? f.area.toFixed(1) : Math.round(f.area)} mm²` : `${f.kind === 'hole' ? '孔' : '轴'} ${f.id.slice(1)}　${dia(f.drawn_diameter)}　长 ${f.length.toFixed(1)}`;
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
