import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon } from '../ui/icons';
import { type Feature, isRound } from './features';
import { find, fits, onTable } from './mate';
import { depthNow, snapTo } from './near';
import { dot, unit } from './pose';
import { type Table, pieceOf, snapMore } from './table';
import { spotName } from './words';

const FACES = 12;
/** 孔和轴在前，平面只留最大的几个，认不准的排最后 */
function listOf(all: Feature[]) {
  const faces = all.filter((f) => f.kind === 'plane' && f.certain).slice(0, FACES);
  const rounds = all.filter(isRound);
  return [...rounds.filter((f) => f.certain), ...faces, ...all.filter((f) => !f.certain)];
}

/** 不用拖的办法：选「它的哪一处」对「谁的哪一处」。选完就是吸上了的样子，后面一样 */
export function AlignPanel({ table, id, nameOf, onPoint, onDone, onClose }: {
  table: Table;
  id: string;
  nameOf: (id: string) => string;
  onPoint: (p: { instance: string; feature: string } | null) => void;
  onDone: (t: Table) => void;
  onClose: () => void;
}) {
  const me = pieceOf(table, id);
  const more = table.held?.id === id;
  const [mine, setMine] = useState<Feature | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => box.current?.querySelector<HTMLElement>('.as-list button')?.focus(), [mine]);

  /** 对上以后轴整根离开了孔、或者扎过了底的，不算 */
  const within = (t: Table | null) => {
    if (!t) return null;
    const d = depthNow(t);
    // 刚插到孔口的，后对的那根尖也正好在孔口，还能一起往里推
    if (d) return d.now < -1e-6 || d.now > d.max + 1e-6 ? null : t;
    // 先贴面、后对的孔：没有「插多深」，不能再往里推了，看轴和孔沿轴线碰不碰得上
    const { mine, to } = t.held!.mates.at(-1)!;
    const [a, b] = [find(t.pieces, { instance: id, feature: mine })!, find(t.pieces, to)!];
    if (!isRound(a) || !isRound(b) || a.kind === b.kind) return t;
    const [[p, q], [u, v]] = [a, b].map((f) => f.ends.map((e) => dot(e.mouth, unit(b.axis.dir))).sort((x, y) => x - y));
    return q < u + 1e-6 || v < p + 1e-6 ? null : t;
  };
  const result = (a: Feature, instance: string, f: Feature): Table | null =>
    more ? within(snapMore(table, a.id, { instance, feature: f.id }, !f.certain || !a.certain)) : fits(a, f) ? snapTo(table, id, a, { instance, feature: f, side: f.kind === 'shaft' ? 1 : 0 }, !f.certain || !a.certain) : null;
  const others = useMemo(() => table.pieces.filter((p) => p.id !== id).map((p) => ({ id: p.id, spots: listOf(p.features.features).map((f) => onTable(p.pose, f)) })), [table, id]);
  const left = useMemo(() => {
    const all = listOf(me.features.features);
    // 对不上任何一处的不列
    return all.filter((a) => others.some((o) => o.spots.some((f) => (more ? result(a, o.id, f) : fits(a, f)))));
  }, [table, id]);
  const right = mine ? others.map((o) => ({ ...o, spots: o.spots.filter((f) => result(mine, o.id, f)) })).filter((o) => o.spots.length) : [];

  const row = (instance: string, f: Feature, act: () => void) => (
    <li key={f.id}>
      <button
        onPointerEnter={() => onPoint({ instance, feature: f.id })} onPointerLeave={() => onPoint(null)}
        onFocus={() => onPoint({ instance, feature: f.id })} onBlur={() => onPoint(null)} onClick={act}
      >
        {spotName(f)}
        {!f.certain && <span className="small muted">　认不准：{f.doubts.map((d) => d.text).join('；')}</span>}
      </button>
    </li>
  );
  return (
    <div className="as-body as-align" ref={box} onKeyDown={(e) => { if (e.key === 'Enter' && e.repeat) e.preventDefault(); if (e.key === 'Escape') { e.preventDefault(); onClose(); } }}>
      <header>
        <h2>{more ? '再对上一处' : '对位'}：{nameOf(id)}</h2>
        <button className="icon-btn" aria-label="不对了，关掉" onClick={onClose}><Icon name="close" size={20} /></button>
      </header>
      {!mine ? (
        <>
          <p className="small muted">先选它自己的哪一处</p>
          {left.length ? <ul className="as-list">{left.map((f) => row(id, f, () => setMine(f)))}</ul> : <p>别的件上没有它对得上的地方。</p>}
        </>
      ) : (
        <>
          <p>用它的 <b>{spotName(mine)}</b>　<button className="link" onClick={() => setMine(null)}>换一处</button></p>
          <p className="small muted">再选对谁的哪一处</p>
          <div className="as-list">
            {right.map((o) => (
              <section key={o.id}>
                <h3 className="small">{nameOf(o.id)}</h3>
                <ul>{o.spots.map((f) => row(o.id, f, () => onDone(result(mine, o.id, f)!)))}</ul>
              </section>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
