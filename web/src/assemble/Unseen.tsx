// 「整套查一遍」那张卡里的一行：有没有没画进来的东西。没说也能查，只是整套不算通过。
import { useState } from 'react';
import type { Own } from '../move/own';
import { wireName, wiresOf } from '../move/wires';
import { StatusMark } from '../ui/StatusMark';
import { keptNow, useKept } from '../ui/useKept';
import { type Draft, DRAFT, type Item, KIND, type Kind, NEW, type Now, beforeOf, goneIn, itemOf, lackOf, letPoint, nameOf, remember, stateOf, toggle } from './notDrawn';
import { ServiceError, sayNotDrawn } from './service';
import type { History } from './table';
import type { About, Pack } from './whole';

/** 在「动起来」里填过的线，点是人亲手点的，不叫人再说一遍 */
const ownWires = (parts: About['parts']): Item[] => {
  const own = keptNow<History<Own>>('own')?.now;
  return own ? wiresOf(own).flatMap((w): Item[] => {
    const at = [...new Set(w.points.map((p) => p.on))].filter((id) => Object.hasOwn(parts, id));
    return at.length ? [{ kind: 'wire', label: wireName(own, w.id, (id) => parts[id]?.label ?? id), at }] : [];
  }) : [];
};

/** cables：查完以后引擎点名的，插头、舵机的线没说在哪。onSaid：记进装配包了，是另一份了 */
export function NotDrawn({ about, pack, cables, onSaid }: { about: About; pack: Pack; cables: string[]; onSaid: (key: string) => void }) {
  const { parts } = about;
  const [draft, setDraft] = useKept<Draft | null>(DRAFT, null);
  const [busy, setBusy] = useState(false);
  const [bad, setBad] = useState('');
  if (!about.not_drawn) return <p className="nd small muted">没画进来的东西：这个包是旧格式（pac.assembly/1），没有地方写，整套不会算通过。</p>;
  const state = stateOf(about, beforeOf(pack.name));
  const names = (i: Item) => i.at.map((id) => parts[id]?.label ?? id).join('、');
  const edit = (items: Item[], now: Now | null) => { letPoint(parts); setBad(''); setDraft({ key: about.key, items, now }); };
  const had = state.at === 'none' ? [] : state.items;
  /** 动起来里填过的，第一次列的时候带上。列过又去掉了的，不再塞回来 */
  const list = () => {
    const more = (state.at === 'none' || cables.length ? ownWires(parts) : []).filter((w) => !had.some((i) => i.kind === 'wire' && i.label === w.label));
    const items = [...had, ...more];
    edit(items, items.length && !cables.length ? null : NEW);
  };
  const say = async (items: Item[]) => {
    setBusy(true);
    setBad('');
    try {
      const { key } = await sayNotDrawn(about.key, items);
      remember(pack.name, parts, items);
      setDraft(null);
      onSaid(key);
    } catch (e) {
      setBad(e instanceof ServiceError && e.kind === 'refused' ? `没记下：${e.message || '检查程序不收'}` : '没记下：连不上这台电脑上的检查程序');
      setBusy(false);
    }
  };
  const alert = bad && <p className="small bad-text" role="alert">{bad}</p>;
  if (draft?.key === about.key) return <div className="nd nd-list"><Listing {...{ parts, draft, busy }} onEdit={edit} onDone={() => void say(draft.items)} onClose={() => setDraft(null)} />{alert}</div>;
  const count = had.length ? `${had.length} 样` : '没有';
  const gone = had.filter((i) => goneIn(i, parts).length);
  return (
    <div className="nd">
      {state.at === 'said' ? (had.length ? (
        <details>
          <summary>没画进来的东西　{count}</summary>
          <ul className="small">{had.map((i) => <li key={i.label}>{i.label}<span className="muted">　挨着 {names(i)}</span></li>)}</ul>
          <button className="link" onClick={list}>改</button>
        </details>
      ) : <p>没画进来的东西　没有　<button className="link" onClick={list}>改</button></p>) : (
        <p><StatusMark mark="unchecked" size={14} /> 没画进来的东西　{state.at === 'none' ? '没说' : '要再看一眼'}</p>
      )}
      {state.at === 'none' && <>
        <p className="small">有没有没画进来的东西？线、扎带、密封圈、胶、弹簧</p>
        <p className="as-row"><button className="btn" disabled={busy} onClick={() => void say([])}>没有</button><button className="btn" disabled={busy} onClick={list}>有，列出来</button></p>
      </>}
      {state.at === 'again' && <>
        <p className="small">{state.why}。{had.length ? `没画进来的还是这 ${had.length} 样吗？` : '还是没有吗？'}</p>
        {had.length > 0 && <ul className="small">{had.map((i) => <li key={i.label}>{i.label}<span className="muted">　挨着 {names(i)}</span></li>)}</ul>}
        {gone.map((i) => <p key={i.label} className="small bad-text">「{i.label}」挨着的件不在了，要改</p>)}
        <p className="as-row">{!gone.length && <button className="btn" disabled={busy} onClick={() => void say(had)}>还是</button>}<button className="btn" disabled={busy} onClick={list}>去改</button></p>
      </>}
      {state.at === 'said' && cables.length > 0 && <>
        <p className="small"><StatusMark mark="unchecked" size={14} /> 没说线在哪：{cables.slice(0, 4).join('、')}{cables.length > 4 && ` 等 ${cables.length} 处`}</p>
        <p className="as-row"><button className="btn" disabled={busy} onClick={list}>有线，列出来</button></p>
      </>}
      {alert}
    </div>
  );
}

function Listing({ parts, draft: { items, now }, busy, onEdit, onDone, onClose }: { parts: About['parts']; draft: Draft; busy: boolean; onEdit: (items: Item[], now: Now | null) => void; onDone: () => void; onClose: () => void }) {
  const [find, setFind] = useState('');
  const set = (more: Partial<Now>) => onEdit(items, { ...now!, ...more });
  const lack = now && lackOf(now);
  const shown = Object.entries(parts).filter(([id, p]) => !find.trim() || now?.at.includes(id) || p.label.includes(find.trim()));
  const bad = items.some((i) => goneIn(i, parts).length);
  return <>
    <p>没画进来的东西</p>
    {items.length > 0 && <ul className="small">{items.map((i, n) => (
      <li key={i.label}>{i.label}<span className="muted">　挨着 {i.at.map((id) => parts[id]?.label ?? `${id}（不在了）`).join('、')}</span>　<button className="link" aria-label={`去掉：${i.label}`} onClick={() => onEdit(items.filter((_, k) => k !== n), now)}>去掉</button></li>
    ))}</ul>}
    {now ? <>
      <p className="nd-kinds" role="group" aria-label="哪一类">{(Object.keys(KIND) as Kind[]).map((k) => <button key={k} className="btn" aria-pressed={now.kind === k} onClick={() => set({ kind: k })}>{KIND[k].name}</button>)}</p>
      {now.kind && KIND[now.kind].hint && <p className="small muted">{KIND[now.kind].hint}</p>}
      {now.kind === 'other' && <label className="nd-say small">是什么<input type="text" maxLength={100} value={now.note} onChange={(e) => set({ note: e.target.value })} /></label>}
      {now.kind && <>
        <p><b>点它挨着的件</b></p>
        <p className="small muted">3D 里点，或者在这里选。能选几个。</p>
        {Object.keys(parts).length > 12 && <input type="search" aria-label="找件" placeholder="找件" value={find} onChange={(e) => setFind(e.target.value)} />}
        <ul className="nd-parts small">{shown.map(([id, p]) => <li key={id}><button aria-pressed={now.at.includes(id)} onClick={() => onEdit(items, toggle(now, id))}>{p.label}</button></li>)}</ul>
      </>}
      {!lack && now.kind !== 'other' && <label className="nd-say small">叫它<input type="text" maxLength={100} value={now.name} placeholder={nameOf(now, parts, items)} onChange={(e) => set({ name: e.target.value })} /></label>}
      <p className="as-row"><button className="btn" disabled={!!lack} title={lack ?? undefined} onClick={() => { setFind(''); onEdit([...items, itemOf(now, parts, items)], null); }}>好了</button>{items.length > 0 ? <button className="link" onClick={() => onEdit(items, null)}>不加了</button> : <button className="link" onClick={onClose}>算了</button>}</p>
    </> : (
      <p className="as-row"><button className="btn" onClick={() => onEdit(items, NEW)}>再加一样</button><button className="btn solid" disabled={busy || bad} onClick={onDone}>{items.length ? '就这些' : '一样都没有'}</button><button className="link" onClick={onClose}>算了</button></p>
    )}
  </>;
}
