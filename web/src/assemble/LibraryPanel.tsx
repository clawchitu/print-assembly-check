// 标准件：搜、挑一个、看数从哪来，点按钮或者把图拖到台上。
import { useEffect, useMemo, useRef, useState } from 'react';
import type { ScenePart } from '../model/scene';
import { StatusMark } from '../ui/StatusMark';
import { Icon } from '../ui/icons';
import { FAMILY, type Family, type Group, type Item, LIBRARY, caution, loadLibrary, rangeText, search, sizeText, sourceText, unsure } from './library';
import { drawThumbs } from './thumbs';
import { loadMesh } from './useParts';

/** 按住以后挪了这么多像素才算拖 */
const FAR = 4;
const pictures = new Map<string, string>();
/** 那个件的小图，画好以前是空的 */
function usePicture(item: Item | null): string | undefined {
  const [, drawn] = useState(0);
  useEffect(() => {
    if (!item || pictures.has(item.id)) return;
    let on = true;
    const part: ScenePart = { name: item.id, label: item.label, mesh: LIBRARY + item.mesh, closed: true, finish: item.kind === 'standard' ? 'steel' : 'bought', role: 'plain', about: false, offset: [0, 0, 0], from: null, isNew: false, explode: [0, 0, 0] };
    loadMesh(LIBRARY + item.mesh).then((g) => drawThumbs([{ part, g }])).then((all) => {
      if (all[item.id]) pictures.set(item.id, all[item.id]);
      if (on) drawn((n) => n + 1);
    }, () => {});
    return () => {
      on = false;
    };
  }, [item]);
  return item ? pictures.get(item.id) : undefined;
}

export function LibraryPanel({ has, onPlace, onClose }: { /** 台上有几个 */ has: (id: string) => number; onPlace: (i: Item, at?: { x: number; y: number }) => void; onClose: () => void }) {
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [failed, setFailed] = useState(0);
  const [words, setWords] = useState('');
  const [only, setOnly] = useState<Family | null>(null);
  const [chosen, choose] = useState<string | null>(null);
  useEffect(() => {
    let on = true;
    loadLibrary().then((g) => on && setGroups(g), () => on && setFailed((n) => n + 1));
    return () => {
      on = false;
    };
  }, []);
  const found = useMemo(() => search(groups ?? [], words).filter((g) => !only || g.family === only), [groups, words, only]);
  const group = groups?.find((g) => g.items.some((i) => i.id === chosen)) ?? null;
  const item = group?.items.find((i) => i.id === chosen) ?? null;
  const picture = usePicture(item);

  /** 拖着的图 */
  const [ghost, setGhost] = useState<{ x: number; y: number } | null>(null);
  const press = useRef<{ x: number; y: number; pointer: number } | null>(null);
  const over = (e: React.PointerEvent) => !!document.elementFromPoint?.(e.clientX, e.clientY)?.closest('.as-stage');
  const hold = {
    onPointerDown: (e: React.PointerEvent) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.currentTarget.setPointerCapture?.(e.pointerId);
      press.current = { x: e.clientX, y: e.clientY, pointer: e.pointerId };
    },
    onPointerMove: (e: React.PointerEvent) => {
      const p = press.current;
      if (p?.pointer === e.pointerId && (ghost || Math.hypot(e.clientX - p.x, e.clientY - p.y) > FAR)) setGhost({ x: e.clientX, y: e.clientY });
    },
    onPointerUp: (e: React.PointerEvent) => {
      if (press.current?.pointer !== e.pointerId) return;
      press.current = null;
      setGhost(null);
      if (ghost && item && over(e)) onPlace(item, { x: e.clientX, y: e.clientY });
    },
    onPointerCancel: () => {
      press.current = null;
      setGhost(null);
    },
  };
  const warn = group && item && caution(group, item);
  return (
    <aside className="card as-library" aria-label="标准件">
      <header>
        <h2>标准件</h2>
        <button className="icon-btn" aria-label="关上标准件" onClick={onClose}><Icon name="close" size={18} /></button>
      </header>
      <input type="search" value={words} autoFocus aria-label="搜标准件" placeholder="搜：m3 8、轴承、SC09" onChange={(e) => setWords(e.target.value)} />
      <p className="as-kinds small">
        {(Object.keys(FAMILY) as Family[]).map((f) => <button key={f} className={only === f ? 'chip on' : 'chip'} aria-pressed={only === f} onClick={() => setOnly(only === f ? null : f)}>{FAMILY[f]}</button>)}
      </p>
      {failed > 0 && <p className="as-body" role="alert">标准件取不到，关上再开一次试试。</p>}
      {!groups && !failed && <p className="as-body muted" role="status">正在取标准件…</p>}
      {groups && (
        <ul>
          {found.map((g) => (
            <li key={g.id}>
              {g.items[0].length === undefined ? (
                <button className={chosen === g.id ? 'as-one on' : 'as-one'} aria-label={[g.name, caution(g, g.items[0])?.tag].filter(Boolean).join('，')} aria-pressed={chosen === g.id} onClick={() => choose(g.id)}>{g.name}{caution(g, g.items[0]) && <span className="muted small"> {caution(g, g.items[0])!.tag}</span>}</button>
              ) : (
                <>
                  <p>{g.name}</p>
                  <p className="as-lengths" role="group" aria-label={`${g.name}，长多少毫米`}>
                    {g.items.map((i) => <button key={i.id} className={`chip${chosen === i.id ? ' on' : ''}${caution(g, i) ? ' rough' : ''}`} title={caution(g, i)?.tag} aria-label={i.label} aria-pressed={chosen === i.id} onClick={() => choose(i.id)}>{i.length}</button>)}
                  </p>
                </>
              )}
            </li>
          ))}
          {!found.length && <li className="muted">没有这个。库里有螺丝、销、螺母、铜螺母、轴承和两种舵机，别的件要自己放模型。</li>}
        </ul>
      )}
      {group && item && (
        <section className="as-item" aria-label={item.label}>
          <div className="as-item-head">
            <div className="as-pic" {...hold} title="拖到台上">{picture ? <img src={picture} width="72" height="72" alt="" draggable={false} /> : <span className="no-pic" />}</div>
            <div>
              <h3>{item.label}</h3>
              <button className="btn solid" onClick={() => onPlace(item)}>放到台上</button>
              <p className="small muted" role="status">{has(item.id) ? `已放到台上 ${has(item.id)} 个` : '也可以把图拖过去'}</p>
            </div>
          </div>
          {warn && <p className="as-care small"><StatusMark mark="unchecked" size={14} /><span>{warn.text}</span></p>}
          <table className="small">
            <tbody>
              {item.sizes.map((s) => (
                <tr key={s.name}>
                  <th scope="row">{s.name}</th>
                  <td>{unsure(s) ? <span className="muted">{sizeText(s)}</span> : <b>{sizeText(s)}</b>}{s.range && <span className="muted">{rangeText(s)}</span>}</td>
                  <td className={unsure(s) ? 'as-unsure' : 'muted'}>{sourceText(s, group.family)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <details className="small">
            <summary>这些数从哪来</summary>
            <p>{group.note}</p>
            <dl>{item.sizes.map((s) => <div key={s.name}><dt>{s.name}</dt><dd>{s.note}</dd></div>)}</dl>
          </details>
        </section>
      )}
      {ghost && item && <div className="as-ghost" style={{ transform: `translate(${ghost.x}px, ${ghost.y}px)` }} aria-hidden="true">{picture ? <img src={picture} width="72" height="72" alt="" /> : item.label}</div>}
    </aside>
  );
}
