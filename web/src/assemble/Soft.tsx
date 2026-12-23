// 零件是不是软的（TPU、橡胶）。软的能挤、能弯，引擎不拿它当挡得住的件；不说就当硬的，所以名字像软的先问一句。人点了才算。
import type { BenchPart, Parts } from './useParts';

/** 金属垫片、垫圈不问 */
export const LIKELY = /TPU|TPE|硅胶|橡胶|密封|垫(?![片圈块])/i;
/** 能在页面上点的：库里的由库说，装配包里的在包里改 */
const mine = (p: BenchPart) => !p.sample && !p.library && p.extra?.soft === undefined;
export const isSoft = (p: BenchPart) => p.extra?.soft ?? p.soft ?? false;

/** 从装配包打开的件都写着软不软。一个都没写：是以前的页面存的，那时没记 */
export const lostSoft = (parts: BenchPart[]) => parts.some((p) => !p.library) && parts.every((p) => p.extra?.soft === undefined);

/** 「软的 · 在台上」前面那两个字 */
export const SoftMark = ({ p }: { p: BenchPart }) => (isSoft(p) ? <span className="muted">软的 · </span> : null);

export function SoftAsk({ p, on, up }: { p: BenchPart; on: boolean; up: Parts }) {
  if (!mine(p)) {
    if (isSoft(p)) return on ? <p className="small muted">要改，在装配包里改</p> : null;
    return p.extra?.soft === false && LIKELY.test(p.name) ? <p className="small muted">包里没写它是软的，当硬的查</p> : null;
  }
  if (p.soft === undefined && LIKELY.test(p.name)) {
    return (
      <p className="as-soft small" role="group" aria-label={`${p.name} 是软的吗？`}>
        <span>是软的吗？</span>
        <button className="link" onClick={() => up.setSoft(p.id, true)}>是软的</button>
        <button className="link" onClick={() => up.setSoft(p.id, false)}>是硬的</button>
        <span className="muted">没答之前当硬的查</span>
      </p>
    );
  }
  if (!on) return null;
  return (
    <p className="as-soft small">
      <button className="link" onClick={() => up.setSoft(p.id, !p.soft)}>{p.soft ? '改回硬的' : '这件是软的'}</button>
      {!p.soft && <span className="muted">TPU、橡胶这类</span>}
    </p>
  );
}
