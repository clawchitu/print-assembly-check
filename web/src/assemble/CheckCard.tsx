// 一步查得怎么样：正在查、结果、哪几样是猜的、还差哪一样要问。一次只问一样；没答就是没查，不替人编。
import { type ReactNode, useEffect, useReducer, useState } from 'react';
import type { Issue } from '../model/model';
import { HELD, type Held, NOTE_MOST, type Secured, heldText } from '../model/secured';
import { IssueList } from '../ui/IssueList';
import { Menu } from '../ui/Menu';
import { StatusMark } from '../ui/StatusMark';
import { type Fit, type OutStep, type Said, actionOf, backward, canInsert, holdable, lotOf, wayOf } from './ask';
import type { Link, State } from './checker';
import { featureOf } from './features';
import { headed } from './names';
import { gapped, holeNames, outcomeOf, plainWords } from './outcome';
import { type Checked, type Hole, type Missing, keyNow } from './service';
import type { Step, Table } from './table';
import { pieceOf } from './table';
import type { Margin } from './margin';
import { mm2, mmBelow, spotShort } from './words';

type NameOf = (id: string) => string;
const FIT: Record<Fit | 'unknown', string> = { tight: '压紧不动', slip: '能转', loose: '宽松穿过', self_tap: '自攻螺丝拧进去', heat_set: '烫铜螺母', unknown: '不知道' };
const LONG = 10;

export function Busy({ size = 16 }: { size?: number }) {
  return <svg className="as-busy" viewBox="0 0 20 20" width={size} height={size} fill="none" aria-hidden="true"><circle cx="10" cy="10" r="8" stroke="var(--track)" strokeWidth="2" /><path d="M10 2a8 8 0 0 1 8 8" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" /></svg>;
}

/** 没有结果时写一句为什么。null：有结果 */
export function whyNot(link: Link, s: State | null, nameOf: NameOf = () => '一个件'): string | null {
  // 断了以后，查过的照样算数
  if (s?.at === 'done') {
    const { got } = s;
    if (outcomeOf(got).model || got.missing.some((m) => m.step === got.step)) return null;
    return got.missing.length ? '前面的步还缺东西，先把那几步答完。' : '检查程序没给出结果。';
  }
  if (link === 'off') return '没连上这台电脑上的检查程序，所以没查。';
  if (s?.at === 'unkept') return '这个摆法没有事先查过。网站上只有照着拼的那几步的结果。想随便摆都能查，要在自己电脑上装检查程序。';
  if (link === 'gone' && !keyNow()) return '事先查好的结果取不到。检查一下网络，再试一次。';
  if (link === 'gone') return '连不上这台电脑上的检查程序了。拼好的都还在。';
  if (link === 'key') return '检查程序重开过，这一页的口令过期了。从终端里新的地址再打开一次。';
  if (s?.at === 'stopped') return '你叫停了，这一步没查。';
  if (s?.at === 'failed') {
    const why = plainWords(s.why.replace(/。$/, ''), nameOf);
    return `这一步没查成${why ? `：${why}` : ''}。`;
  }
  return null;
}

export function Waiting({ s, table, nameOf, name, guess, onStop, onStopAir }: { s: State; name: string; guess: boolean; onStop?: () => void; onStopAir?: () => void } & Pick<CheckCardProps, 'table' | 'nameOf'>) {
  const [, tick] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, []);
  const secs = s.at === 'busy' ? Math.floor((Date.now() - s.since) / 1000) : 0;
  const air = s.at === 'busy' && s.trying;
  // 前面还有一步在试，这一步到位就撞已经查出来了
  if (air === 'queued') {
    return (
      <>
        <p className="as-verdict"><Busy size={20} /><b>贴死会撞，等着试留一点空</b></p>
        <p className="small muted">一次试一步。可以接着拼，不用等。{onStopAir && <button className="link" onClick={onStopAir}>不试了</button>}</p>
      </>
    );
  }
  if (air) {
    return (
      <>
        <p className="as-verdict"><Busy size={20} /><b>贴死会撞，正在试留一点空</b></p>
        <progress className="as-try" value={air.no - 1} max={air.of} aria-label="试了几种" />
        <p className="small muted">在试第 {air.no} 种，最多 {air.of} 种：留 {mm2(air.mm)} mm{table.steps[air.step - 1]?.id === air.id && `，正在查第 ${air.step} 步 ${nameOf(air.id)}`}。{secs >= LONG && `已经 ${secs} 秒。`}可以接着拼，不用等。{onStopAir && <button className="link" onClick={onStopAir}>不试了</button>}</p>
      </>
    );
  }
  if (!keyNow()) return <p className="as-verdict"><Busy size={20} /><b>正在取事先查好的结果</b></p>;
  return (
    <>
      <p className="as-verdict"><Busy size={20} /><b>{s.at === 'busy' ? `正在查 ${name}` : '排着队，等前面的查完'}</b></p>
      <p className="small muted">{s.at === 'busy' && '到位后撞不撞、一路进不进得去、旁边的空够不够。'}{secs >= LONG && `已经 ${secs} 秒，比平时久。${guess ? '方向是猜的，走不通会换着方向找路。' : ''}`}可以接着拼，查完会标在这一步上。{onStop && <button className="link" onClick={onStop}>不查了</button>}</p>
    </>
  );
}

export interface CheckCardProps {
  table: Table;
  step: Step;
  nameOf: NameOf;
  onSay: (said: Said) => void;
  onOpenStep: (n: number) => void;
  /** 点开的那一条 */
  issue: string | null;
  /** 点开的那一条要是「空隙小」：哪两处之间、现在多少、要多少 */
  margin: (Margin & { names: string[] }) | null;
  onIssue: (i: Issue | null) => void;
  /** 正在问的那个孔，3D 里圈出来 */
  onAsk: (at: { instance: string; feature: string } | null) => void;
}

/** 没法按整圆判的孔：说清答什么都没用，别让人来回改 */
export function ByEye({ got, table, nameOf }: { got: Checked } & Pick<CheckCardProps, 'table' | 'nameOf'>) {
  const all = gapped(got).filter((k) => table.pieces.some((p) => p.id === spotIn(k).instance));
  if (!all.length) return null;
  const name = namer(table, got.holes, nameOf);
  return <p className="small">检查程序没法按整圆判 {all.map(name).join('、')}。松紧、压装、找孔这几项要你自己看实物或模型，在这里怎么改都还是没查。</p>;
}
/** 每一条结果，和这一步靠什么查的 */
export function Findings({ got, mid, lead, group, setGroup, ...p }: CheckCardProps & { got: Checked; mid?: ReactNode; /** 外面已经给了按钮的那条 */ lead?: Issue[]; group: Issue[] | null; setGroup: (g: Issue[] | null) => void }) {
  const { model } = outcomeOf(got);
  if (!model) return mid;
  return (
    <IssueList model={model} step={p.step.n} openId={p.issue} group={group} mid={mid} onOpen={(i) => { setGroup(null); p.onIssue(i); }} onGroup={(g) => { setGroup(g); p.onIssue(null); }}
      footer={(i) => i.id === p.issue && p.margin && <Gap m={p.margin} own={!lead?.includes(i)} {...p} />} />
  );
}

/** 人说了不判的那几处：写明没判、量到多少，当场能改回来 */
export function Waived({ got, table, step, nameOf, onSay }: { got: Checked | null } & Pick<CheckCardProps, 'table' | 'step' | 'nameOf' | 'onSay'>) {
  const snug = (actionOf(table, step) === 'place' && step.said?.snug) || [];
  return snug.map((id) => {
    const gap = got && outcomeOf(got).waived.find((w) => w.part === id)?.gap;
    return <p key={id} className="small">和 {nameOf(id)} 之间的空没判（你说靠它定位）{typeof gap === 'number' && `，放到位时量到 ${mm2(gap)} mm`}。<button className="link" onClick={() => onSay({ snug: step.said!.snug!.filter((x) => x !== id) })}>改回要判</button></p>;
  });
}

/** 「余量小」说的是哪两处之间 */
function Gap({ m, own, nameOf, table, step, onSay }: { m: NonNullable<CheckCardProps['margin']>; /** 外面没有它的按钮：它不是最重的那条 */ own: boolean } & Pick<CheckCardProps, 'table' | 'nameOf' | 'step' | 'onSay'>) {
  const to = nameOf(m.sides[0].instance);
  return (
    <div className="as-gap">
      <p><b>{m.names[0]}</b> 和 <b>{m.names[1]}</b> 之间</p>
      <p>现在空 <b>{mmBelow(m.now, m.need)} mm</b>，要 {mm2(m.need)} mm 以上</p>
      {actionOf(table, step) === 'place' && <p className="small">{m.mated && '这两个面是你贴在一起的。'}要是你本来就想让它贴着 {to}、靠它定位，可以点「和它之间的空不判」。点了以后这两个件之间空得再小也不提醒；碰上了、放不进去照样会说。</p>}
      {own && <Snug m={m} table={table} step={step} nameOf={nameOf} onSay={onSay} />}
    </div>
  );
}
function Snug({ m, table, step, nameOf, onSay }: { m: NonNullable<CheckCardProps['margin']> } & Pick<CheckCardProps, 'table' | 'step' | 'nameOf' | 'onSay'>) {
  if (actionOf(table, step) !== 'place') return null;
  const to = m.sides[0].instance;
  return <button className="btn as-act" title="点了以后这两个件之间空得再小也不提醒；碰上了、放不进去照样会说" onClick={() => onSay({ snug: [...(step.said?.snug ?? []), to] })}>靠 {nameOf(to)} 定位，和它之间的空不判</button>;
}
/** 照办法点的按钮：空不判、换一边进。留在外面，不收进细节 */
export function Act({ got, lead, table, step, nameOf, onSay }: { got: Checked; /** 最重的那条说的是哪两处之间 */ lead: CheckCardProps['margin'] } & Pick<CheckCardProps, 'table' | 'step' | 'nameOf' | 'onSay'>) {
  if (lead && actionOf(table, step) === 'place') return <Snug m={lead} table={table} step={step} nameOf={nameOf} onSay={onSay} />;
  return <OtherWays got={got} table={table} step={step} onSay={onSay} />;
}

/** 孔叫什么：引擎说了穿过哪几个就照它的先后，没说到的只写粗细 */
const namer = (t: Table, holes: Hole[], nameOf: NameOf) => {
  const known = holeNames(holes, nameOf);
  return (k: string) => {
    const at = spotIn(k);
    const f = featureOf(pieceOf(t, at.instance).features, at.feature);
    return known.get(k) ?? `${nameOf(at.instance)} 的${f ? spotShort(f) : '一处'}`;
  };
};
/** 「件/哪一处」。件的编号里没有斜杠 */
const spotIn = (k: string) => ({ instance: k.slice(0, k.indexOf('/')), feature: k.slice(k.indexOf('/') + 1) });
/** 螺丝和铜螺母把它们的两种放前面 */
const choices = (name: string): Fit[] => (/铜螺母/.test(name) ? ['heat_set', 'tight', 'slip', 'loose', 'self_tap'] : /螺丝|螺钉|自攻/.test(name) ? ['self_tap', 'loose', 'slip', 'tight', 'heat_set'] : ['tight', 'slip', 'loose', 'self_tap', 'heat_set']);

/** 猜的方向走不通，别的方向走得通：换上再查，点了就算人选的 */
function OtherWays({ got, table, step, onSay }: { got: Checked } & Pick<CheckCardProps, 'table' | 'step' | 'onSay'>) {
  if (!got.other_ways?.length) return null;
  return (
    <ul className="as-ways">
      {got.other_ways.map((w, i) => (
        <li key={i}><span>{headed(wayOf(table, { ...step, said: { dir: w.dir } }))}，走得通</span><button className="btn" onClick={() => onSay({ dir: w.dir })}>改成从这边进</button></li>
      ))}
    </ul>
  );
}

/** 缺什么：要问的孔、还没答的，和别的缺的 */
function lacking(all: Missing[], holes: Hole[], table: Table, step: Step) {
  const need = all.filter((m) => m.step === String(step.n));
  const { fits: said = {}, holes: passes = {} } = step.said ?? {};
  const here = (at: { instance?: string | null; feature?: string | null }) => !!at.instance && !!at.feature && table.pieces.some((p) => p.id === at.instance);
  const known = (m: Missing) => (m.need === 'fit' || m.need === 'hole') && here(m);
  const key = (m: { instance?: string | null; feature?: string | null }) => `${m.instance}/${m.feature}`;
  /** 不说清就整步没法查的 */
  const must = new Set(need.filter((m) => known(m) && m.need === 'hole').map(key));
  // 认不准的：先问是不是穿过它，是的再问松紧
  const vague = new Set([...must, ...holes.filter((h) => h.named === false && here(h)).map(key)]);
  const asked = [...new Set([...need.filter(known).map(key), ...vague])];
  const open = asked.filter((k) => (vague.has(k) && !passes[k]) || ((!vague.has(k) || passes[k] === 'yes') && !said[k]));
  return { must, vague, asked, open, rest: need.filter((m) => !known(m)) };
}
/** 还有没有要人答的。答过「不知道」的不算：收进细节里，想改再改 */
export const asks = (all: Missing[], holes: Hole[], table: Table, step: Step): 'ask' | 'lack' | null => {
  const { open, rest } = lacking(all, holes, table, step);
  return open.length ? 'ask' : rest.length ? 'lack' : null;
};

/** 只问缺的，一次一样。台面一交上去就知道缺什么，不等碰撞查完 */
export function Question({ need: all, holes, table, step, nameOf, onSay, onAsk }: { need: Missing[]; holes: Hole[] } & Pick<CheckCardProps, 'table' | 'step' | 'nameOf' | 'onSay' | 'onAsk'>) {
  const { must, vague, asked, open, rest } = lacking(all, holes, table, step);
  const { fits: said = {}, holes: passes = {} } = step.said ?? {};
  const holeName = namer(table, holes, nameOf);
  const at = open[0] ?? '';
  useEffect(() => {
    onAsk(at ? spotIn(at) : null);
    return () => onAsk(null);
  }, [at]);
  if (!asked.length && !rest.length) return null;
  const name = nameOf(step.id);
  const say = (v: Fit | 'unknown') => onSay({ fits: { ...said, [at]: v } });
  const pass = (v: 'yes' | 'no' | 'unknown') => onSay({ holes: { ...passes, [at]: v } });
  /** 收回这一处说过的，重新问 */
  const redo = (k: string) => {
    const { [k]: _, ...fits } = said;
    const { [k]: __, ...more } = passes;
    onSay({ fits, holes: more });
  };
  const doubts = (k: string) => featureOf(pieceOf(table, spotIn(k).instance).features, spotIn(k).feature)?.doubts.map((d) => d.text).join('；');
  const why = (k: string) => `这个孔检查程序认不准${doubts(k) && `：${doubts(k)}`}。`;
  const later = open.length > 1 && `后面还有 ${open.length - 1} 个孔要问。`;
  return (
    <div className="as-ask-one">
      {at && (vague.has(at) && !passes[at] ? (
        <fieldset>
          <legend><b>{name}</b> 是不是要穿过 <b>{holeName(at)}</b>？图上亮着的就是它。</legend>
          <div><button className="btn" onClick={() => pass('yes')}>是，要穿过</button><button className="btn" onClick={() => pass('no')}>不穿过</button><button className="btn" onClick={() => pass('unknown')}>不知道</button></div>
          <p className="small muted">{why(at)}不答就算没查。{later}</p>
        </fieldset>
      ) : (
        <fieldset>
          <legend><b>{name}</b> 在 <b>{holeName(at)}</b> 里，要哪一种？</legend>
          <div>{choices(name).map((f) => <button key={f} className="btn" onClick={() => say(f)}>{FIT[f]}</button>)}<button className="btn" onClick={() => say('unknown')}>{FIT.unknown}</button></div>
          <p className="small muted">{featureOf(pieceOf(table, spotIn(at).instance).features, spotIn(at).feature)?.certain === false && why(at)}只有你知道要紧还是要松。不答，靠它的几项就算没查。{later}</p>
        </fieldset>
      ))}
      {asked.filter((k) => !open.includes(k)).map((k) => (
        <p key={k} className="as-row small"><StatusMark mark="unchecked" /><span>{answered(k)}</span><button className="link" onClick={() => redo(k)}>{passes[k] === 'no' ? '改' : '现在答'}</button></p>
      ))}
      {rest.map((m) => <p key={m.text} className="as-row small"><StatusMark mark="unchecked" /><span>{m.text}</span></p>)}
    </div>
  );
  function answered(k: string): string {
    if (vague.has(k) && passes[k] === 'no') return `你说不穿过 ${holeName(k)}。检查程序认不准它，这一步还是没查，得人自己看`;
    if (vague.has(k) && passes[k] === 'unknown') return `${holeName(k)}：不知道是不是穿过它，${must.has(k) ? '这一步没查' : '靠它的没查'}`;
    const v = said[k];
    return v && v !== 'unknown' ? `${holeName(k)}：你说${FIT[v]}，检查程序没把它算进去，靠它的没查` : `${holeName(k)}：不知道要紧还是松，靠它的没查`;
  }
}

/** 这一步是按什么查的：哪几样是猜的、哪几样是人定的，当场能改。正在重查时也在，改到一半不会没了 */
/** 靠什么固定：放上去的件才问。牢不牢引擎不查，选了也不会因此通过 */
function HeldBy({ said, onSay }: { said: Said['secured']; onSay: (v: Secured | null) => void }) {
  const [asking, ask] = useState(false);
  const [note, write] = useState('');
  const items = [...(Object.keys(HELD) as Held[]).map((id) => ({ id, name: id === 'other' ? '别的…' : HELD[id].name, note: HELD[id].moves && '推得动，别的件不能靠它挡住' })), ...(said ? [{ id: '', name: '不说了' }] : [])];
  const pick = (id: string) => {
    ask(id === 'other');
    write('');
    if (id !== 'other') onSay(id ? { kind: id as Held } : null);
  };
  return (
    <li className="as-held">
      <span>靠什么固定</span>
      <Menu label={said ? heldText(said) : '没说'} value={said && said.kind !== 'other' ? said.kind : ''} items={items} onPick={pick} />
      {said && !asking && <i>你定的</i>}
      {asking && (
        <form className="as-held-note" onSubmit={(e) => { e.preventDefault(); if (note.trim()) { onSay({ kind: 'other', note: note.trim() }); ask(false); } }}>
          <input autoFocus aria-label="靠什么固定" placeholder="靠什么" maxLength={NOTE_MOST} value={note} onChange={(e) => write(e.target.value)} />
          <button className="btn" disabled={!note.trim()}>好了</button>
        </form>
      )}
      <small className="muted">{said ? '牢不牢引擎不查，要自己看' : '后面有螺丝或销固定它的，不用选'}</small>
    </li>
  );
}

export function Basis({ got, out, holes, table, step, nameOf, onSay, onOpenStep }: { got: Checked | null; out: OutStep; holes: Hole[] } & Pick<CheckCardProps, 'table' | 'step' | 'nameOf' | 'onSay' | 'onOpenStep'>) {
  const [editing, edit] = useState<string | null>(null);
  const said = step.said ?? {};
  const holeName = namer(table, holes, nameOf);
  const insert = actionOf(table, step) === 'insert';
  const mine = `steps.${step.n}.`;
  const change = (k: string) => <button className="link" onClick={() => edit(k)}>改</button>;
  const rows: { key: string; guess: boolean; text: string; fix: ReactNode }[] = [
    { key: 'action', guess: !said.action, text: insert ? '压进去、拧进去' : '放上去', fix: canInsert(table, step) && <button className="link" onClick={() => onSay({ action: insert ? 'place' : 'insert' })}>改成{insert ? '放上去' : '压进去'}</button> },
    { key: 'way', guess: !said.dir, text: headed(wayOf(table, step)), fix: <button className="link" onClick={() => onSay({ dir: backward(table, step) })}>改成反方向</button> },
  ];
  if (step.air) rows.push({ key: 'air', guess: step.air.by === 'guess', text: `和 ${nameOf(step.air.at.instance)} 之间留空 ${mm2(step.air.mm)} mm`, fix: null });
  if (insert) {
    const hold = out.hold ?? [];
    const all = holdable(table, step);
    if (all.length) {
      rows.push({
        key: 'hold', guess: !said.hold, text: hold.length ? `压的时候扶着 ${hold.map(nameOf).join('、')}` : '压的时候不扶别的件',
        fix: editing === 'hold' ? <span className="as-hold">{all.map((id) => <label key={id}><input type="checkbox" checked={hold.includes(id)} onChange={(e) => onSay({ hold: e.target.checked ? [...hold, id] : hold.filter((x) => x !== id) })} />{nameOf(id)}</label>)}</span> : change('hold'),
      });
    }
    for (const [k, fit] of Object.entries(out.fits ?? {})) {
      const guess = out.from[`fits.${k}`] === 'guess';
      if (!table.pieces.some((q) => q.id === spotIn(k).instance)) continue;
      rows.push({
        key: `fits.${k}`, guess, text: `在 ${holeName(k)} 里${FIT[fit]}`,
        fix: editing === k ? <span className="as-hold">{[...choices(nameOf(step.id)), 'unknown' as const].map((f) => <button key={f} className="btn" onClick={() => { edit(null); onSay({ fits: { ...said.fits, [k]: f } }); }}>{FIT[f]}</button>)}</span> : change(k),
      });
    }
  }
  // 数以引擎说的为准：前面的步猜的也算在这一步的结果里
  const listed = got ? got.guessed.map((r) => r.replace(/\.way\.\w+$/, '.way')) : rows.filter((r) => r.guess).map((r) => mine + r.key);
  const own = rows.filter((r) => listed.includes(mine + r.key)).length;
  const before = new Map<number, number>();
  for (const ref of listed) {
    const n = Number(/^steps\.(\d+)\./.exec(ref)?.[1]);
    if (n > 0 && n < step.n) before.set(n, (before.get(n) ?? 0) + 1);
  }
  const base = listed.includes('steps.0.installed');
  const odd = listed.length - own - Number(base) - [...before.values()].reduce((a, b) => a + b, 0);
  return (
    <section className="as-guess gist-side">
      <h3>{listed.length ? `猜的 ${listed.length} 处，猜对了结果才算数` : '这一步是按什么查的'}</h3>
      <ul>
        {!insert && <HeldBy said={said.secured} onSay={(secured) => onSay({ secured })} />}
        {base && <li><span>底座是 {lotOf(table, step.n).bases.map(nameOf).join('、')}</span><i>猜的</i></li>}
        {rows.map((r) => <li key={r.key}><span>{r.text}</span><i>{listed.includes(mine + r.key) ? '猜的' : r.guess ? '' : '你定的'}</i>{r.fix}</li>)}
        {[...before].map(([n, k]) => <li key={n}><span>第 {n} 步里有 {k} 处</span><i>猜的</i><button className="link" onClick={() => onOpenStep(n)}>去看</button></li>)}
        {odd > 0 && <li><span>还有 {odd} 处，这一页说不出是哪一样</span><i>猜的</i></li>}
      </ul>
    </section>
  );
}
