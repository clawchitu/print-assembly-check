// 靠什么固定：说明里的 secured_by。种类和引擎认的一样（src/pac/fixing.py），牢不牢引擎都不查。
export type Held = 'glue' | 'press_fit' | 'snap' | 'thread' | 'magnet' | 'gravity' | 'friction' | 'tie' | 'other';
export interface Secured { kind: Held; note?: string }

/** 后四样推得动，别的件不能靠它挡住 */
export const HELD: Record<Held, { name: string; moves?: true }> = {
  glue: { name: '胶' }, press_fit: { name: '压进窝里' }, snap: { name: '卡扣' }, thread: { name: '打印的螺纹' },
  magnet: { name: '磁铁', moves: true }, gravity: { name: '自重', moves: true }, friction: { name: '摩擦', moves: true }, tie: { name: '扎带', moves: true },
  other: { name: '别的' },
};
export const NOTE_MOST = 200;

/** 怎么说：旧的一句话照念；不认识的种类照写出来 */
export function heldText(v: unknown): string {
  if (typeof v !== 'object' || v === null) return v ? String(v) : '没写';
  const { kind, note } = v as { kind?: unknown; note?: unknown };
  const name = Object.hasOwn(HELD, String(kind)) ? HELD[kind as Held].name : String(kind ?? '没写');
  return !note ? name : kind === 'other' ? String(note) : `${name}（${String(note)}）`;
}
