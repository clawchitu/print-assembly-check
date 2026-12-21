// 说明里的字段和尺寸，页面上怎么叫；两处写的一不一样
const sorted = (v: any): any =>
  Array.isArray(v) ? v.map(sorted) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, sorted(v[k])])) : v;
/** 键的先后不算 */
export const same = (a: unknown, b: unknown) => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b));
const SOURCE: Record<string, string> = { measured: '实测', drawing: '图纸', model: '模型', estimated: '估的' };
export const sourceName = (s: unknown): string => (typeof s === 'string' ? (SOURCE[s] ?? '没写清来源') : '没写来源');
export const showSize = (v: any): string =>
  v === undefined || v === null ? '没写'
  : typeof v === 'object' && 'value' in v ? `${v.value} mm（${v.range ? `${v.range[0]}～${v.range[1]}，` : ''}${sourceName(v.source)}）`
  : String(v);
export const SIZE_KEY: Record<string, string> = { diameter: '直径', length: '长度', reach: '能伸多长', tip_chamfer: '倒角' };
export const STEP_KEY: Record<string, string> = {
  action: '做法', part: '零件', through: '要穿过的孔', for_holes: '要对准的孔', axis: '插入的方向和位置', approach_mm: '从多高开始插',
  aligned_by: '靠哪一步对位', removal_tool: '拆卸工具', secured_by: '靠什么固定',
};
