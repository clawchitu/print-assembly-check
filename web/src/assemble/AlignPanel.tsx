import { useEffect, useRef } from 'react';
import { Icon } from '../ui/icons';
import type { Align, Row, Spot } from './align';

const FEW = 9;
const mm2 = (a: number) => `${a < 10 ? a.toFixed(1) : Math.round(a)} mm²`;

/** 不用拖的办法：选「它的哪一处」对「谁的哪一处」，在清单里或者 3D 里点都行。选完就是吸上了的样子，后面一样 */
export function AlignPanel({ a, id, more, point, nameOf, onPoint, onPick, onBack, onWide, onClose }: {
  a: Align;
  id: string;
  more: boolean;
  /** 正指着的那一处，也可能是在 3D 里指的 */
  point: Spot | null;
  nameOf: (id: string) => string;
  onPoint: (p: Spot | null) => void;
  onPick: (s: Spot) => void;
  onBack: () => void;
  /** 这个件小一点的面也列出来 */
  onWide: (id: string) => void;
  onClose: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => box.current?.querySelector<HTMLElement>('.as-list button')?.focus(), [a.mineName]);
  // 在 3D 里指着的那一行可能滚到外面去了
  useEffect(() => { if (point) box.current?.querySelector('.as-list button.on')?.scrollIntoView?.({ block: 'nearest' }); }, [point]);
  const row = (instance: string, { f, name }: Row) => {
    const s = { instance, feature: f.id };
    return (
      <li key={f.id}>
        <button
          className={point?.instance === instance && point.feature === f.id ? 'on' : undefined} data-spot={`${instance}|${f.id}`}
          onPointerEnter={() => onPoint(s)} onPointerLeave={() => onPoint(null)} onFocus={() => onPoint(s)} onBlur={() => onPoint(null)} onClick={() => onPick(s)}
        >
          {name}
          {f.kind === 'plane' && <span className="small muted">　{mm2(f.area)}</span>}
          {!f.certain && <span className="small muted">　认不准：{f.doubts.map((d) => d.text).join('；')}</span>}
        </button>
      </li>
    );
  };
  const rest = (instance: string, n: number) => n > 0 && <li><button className="link small" onClick={() => onWide(instance)}>还有 {n} 个小一点的面</button></li>;
  return (
    <div className="as-body as-align" ref={box} onKeyDown={(e) => { if (e.key === 'Enter' && e.repeat) e.preventDefault(); if (e.key === 'Escape') { e.preventDefault(); onClose(); } }}>
      <header>
        <h2>{more ? '再对上一处' : '对位'}：{nameOf(id)}</h2>
        <button className="icon-btn" aria-label="不对了，关掉" onClick={onClose}><Icon name="close" size={20} /></button>
      </header>
      {a.mineName === null ? (
        <>
          <p className="small muted">先选它自己的哪一处，在 3D 里点也行</p>
          {a.left.length || a.leftMore ? <ul className="as-list">{a.left.map((r) => row(id, r))}{rest(id, a.leftMore)}</ul> : <p>别的件上没有它对得上的地方。</p>}
        </>
      ) : (
        <>
          <p>用它的 <b>{a.mineName}</b>　<button className="link" onClick={onBack}>换一处</button></p>
          <p className="small muted">再选对谁的哪一处，在 3D 里点也行</p>
          <div className="as-list">
            {a.right.map((o) => (
              // 件多了先收着，只看件名；在 3D 里指到哪个件，哪个就打开
              <details key={o.id} open={a.right.length <= FEW || point?.instance === o.id || undefined}>
                <summary className="small"><h3>{nameOf(o.id)}</h3>{a.right.length > FEW && <span className="muted">　{o.rows.length + o.more} 处</span>}</summary>
                <ul>{o.rows.map((r) => row(o.id, r))}{rest(o.id, o.more)}</ul>
              </details>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
