// 自己填的线：沿着走线点了哪几处、多长。两点之间按直线算，所以只查得出不够长；够不够长证明不了：引擎照直线算出来的「够」也当没查（result.ts 的 told）。
import { placed } from '../assemble/pose';
import type { Table } from '../assemble/table';
import type { Vec3 } from '../model/types';
import type { Own } from './own';

/** at 是那个件自己的坐标：件挪到哪，点跟到哪 */
export interface OwnWire { id: string; points: { on: string; at: Vec3 }[]; /** 拉直了量的，毫米；null：还没填 */ length: number | null; /** 克；null：没称 */ grams: number | null }
/** 和装配包里写的分得开 */
export const MINE = 'own-';

export const wiresOf = (own: Own): OwnWire[] => own.wires ?? [];
export const wireOf = (own: Own, id: string): OwnWire => wiresOf(own).find((w) => w.id === id) ?? { id, points: [], length: null, grams: null };
/** 填全了：两头都点了，线长也有 */
export const isWhole = (w: OwnWire) => w.points.length > 1 && w.length !== null;
/** 装配包里的线也可能叫这个：重名引擎整段都不收 */
export function freshWire(own: Own, packed: { id: string }[] = []): string {
  const taken = new Set([...wiresOf(own), ...packed].map((w) => w.id.toLowerCase()));
  for (let n = 1; ; n++) if (!taken.has(MINE + n)) return MINE + n;
}
/** 还差什么 */
export const lackOf = (w: OwnWire, here: string[]) => (w.points.length < 2 ? '还没点到另一头' : w.length === null ? '没填线长' : w.points.some((p) => !here.includes(p.on)) ? '经过的件拿走了' : null);
/** 没填全、没交给引擎的：一根一句，不说的话人会以为都查了 */
export const gapsOf = (own: Own, here: string[], nameOf: (part: string) => string) => wiresOf(own).filter((w) => !isWhole(w)).map((w) => `${wireName(own, w.id, nameOf)}没查：${lackOf(w, here)}`);
/** 同一处点了两下（双击）不算两个点。毫米；都是台上的坐标 */
export const isSame = (a: Vec3, b: Vec3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < 2;
/** 改一根，没有就加上；一个点都不剩、别的也没填的，去掉 */
export function setWire(own: Own, w: OwnWire): Own {
  const all = wiresOf(own);
  const next = !w.points.length && w.length === null && w.grams === null ? all.filter((x) => x.id !== w.id) : all.some((x) => x.id === w.id) ? all.map((x) => (x.id === w.id ? w : x)) : [...all, w];
  return { ...own, wires: next };
}
export const dropWire = (own: Own, id: string): Own => ({ ...own, wires: wiresOf(own).filter((w) => w.id !== id) });
/** 叫起点那个件的线；同一个件上的往后数 */
export function wireName(own: Own, id: string, nameOf: (part: string) => string): string {
  const all = wiresOf(own);
  const on = wireOf(own, id).points[0]?.on;
  if (on === undefined) return '新的线';
  const same = all.filter((w) => w.points[0]?.on === on);
  const n = same.findIndex((w) => w.id === id);
  return `${nameOf(on)}的线${n > 0 ? `（第 ${n + 1} 根）` : ''}`;
}
/** 交给引擎的写法（docs/motion-format.md「线够不够长」）。没填全的不交；点过的件拿走了，只交线长，它报没写走线点 */
export function wiresFor(own: Own, t: Table, ids: string[], nameOf: (part: string) => string) {
  return wiresOf(own).filter(isWhole).map((w) => {
    const there = w.points.every((p) => ids.includes(p.on));
    return {
      id: w.id, label: wireName(own, w.id, nameOf), length: { value: w.length!, source: 'measured' }, ...(w.grams !== null && { mass_g: { value: w.grams, source: 'measured' } }),
      ...(there && { points: w.points.map((p) => ({ on: p.on, at: placed(t.pieces.find((x) => x.id === p.on)!.pose, p.at) })) }),
    };
  });
}
