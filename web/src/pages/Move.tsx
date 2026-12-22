// 动起来：拖关节、记下姿势排成动作、播放，看哪一刻碰上。结果都是引擎查的，这里只放。
import { useEffect, useMemo, useRef, useState } from 'react';
import { HERE } from '../assemble/pose';
import { MoveStage } from '../move/MoveStage';
import { Timeline } from '../move/Timeline';
import { type Angles, type Motion, angleAt, anglesOf, driven, legsOf, linksOf, nameOf, posesOf, secondsOf } from '../move/motion';
import { type Bundle, checkedFor, deg, itemMark, sec, tell, turnsText } from '../move/result';
import { severity } from '../model/model';
import type { Role } from '../model/scene';
import { back, setupPath } from '../route';
import type { Insets } from '../three/viewer';
import { CopyButton } from '../ui/CopyForAi';
import { GistCard } from '../ui/GistCard';
import { Icon } from '../ui/icons';
import { Menu } from '../ui/Menu';
import { type Stop, Sheet } from '../ui/Sheet';
import { StatusMark } from '../ui/StatusMark';
import { Notice } from './Notice';
import { getJson } from './source';
import { useNarrow, useRect } from './useLayout';
import './assemble.css';
import './move.css';

const INSETS: Insets = { top: 24, right: 420, bottom: 124, left: 288 };
const SPEEDS = ['0.25', '0.5', '1', '2'];
/** 记下的一行先给这么多秒 */
const SECONDS = 2;

export function Move() {
  const [data, setData] = useState<Bundle | null>(null);
  const [lost, setLost] = useState(false);
  useEffect(() => {
    document.title = '动起来｜装配台';
    getJson<Bundle>('moves/walle_arm.json').then(setData, () => setLost(true));
    return () => {
      document.title = '装配台';
    };
  }, []);
  if (lost) return <Notice title="零件取不到"><p>检查一下网络，再刷新这一页。</p></Notice>;
  if (!data) return <p className="pad muted" role="status">正在打开…</p>;
  return <Table data={data} />;
}

function Table({ data: given }: { data: Bundle }) {
  const [data, setData] = useState(given);
  const { joints } = data;
  const own = useMemo(() => driven(joints), [joints]);
  const [motion, setMotion] = useState<Motion>(given.motions[0].motion);
  /** 照查过的改了，改之前是哪一段 */
  const [undo, setUndo] = useState<{ from: Motion; to: Motion } | null>(null);
  /** 自己动手改之前的那一段样例 */
  const [base, setBase] = useState(motion);
  const [t, setT] = useState(0);
  /** 拖着滑块摆的样子，不在动作里 */
  const [free, setFree] = useState<Angles | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState('1');
  const [picked, pick] = useState<string | null>(null);
  const [fresh, setFresh] = useState<number | null>(null);
  const [taken, setTaken] = useState('');
  const [opened, setOpened] = useState(false);
  const [more, setMore] = useState(false);

  const legs = useMemo(() => legsOf(joints, data.poses, motion), [joints, data.poses, motion]);
  const total = secondsOf(legs);
  const told = useMemo(() => tell(motion, legs, data, checkedFor(motion, data.poses, given)), [motion, legs, data, given]);
  const { hit } = told;
  /** 一行都没有的，停在开始的姿势 */
  const start = useMemo(() => legsOf(joints, data.poses, { start: motion.start, rows: [{ to: {} }] })[0].to, [joints, data.poses, motion.start]);
  const pose = free ?? (legs.length ? angleAt(legs, t) : start);
  const angles = useMemo(() => anglesOf(joints, pose), [joints, JSON.stringify(pose)]);
  /** 停在碰上的那一刻；已经放过去了的，两个件一直红着 */
  const onHit = !free && !!hit && Math.abs(t - hit.t) < 0.005;
  const past = !free && !!hit && t >= hit.t - 0.005;

  const last = useRef(t);
  last.current = t;
  useEffect(() => {
    if (!playing) return;
    let was = 0;
    let raf = requestAnimationFrame(function step(now) {
      const next = last.current + (was ? Math.min(0.1, (now - was) / 1000) * Number(speed) : 0);
      was = now;
      // 播到碰上的那一刻自己停；从那一刻再按播放，接着往后放
      const wall = hit && last.current < hit.t && next >= hit.t ? hit.t : next >= total ? total : null;
      last.current = wall ?? next;
      setT(last.current);
      if (wall !== null) return setPlaying(false);
      raf = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, hit, total]);
  const seek = (x: number) => { setPlaying(false); setFree(null); setT(x); };
  const play = () => {
    setFree(null);
    if (t >= total - 0.005) setT(0);
    setPlaying(!playing);
  };

  const load = (m: Motion) => { change(m); setBase(m); setT(0); setFree(null); setFresh(null); };
  const change = (m: Motion) => { setMotion(m); setPlaying(false); };
  const setRow = (i: number, by: Partial<Motion['rows'][number]>) => change({ ...motion, rows: motion.rows.map((r, k) => (k === i ? { ...r, ...by } : r)) });
  /** 改了几秒，手臂留在这一行到的地方 */
  const retime = (i: number, by: Partial<Motion['rows'][number]>) => {
    const next = { ...motion, rows: motion.rows.map((r, k) => (k === i ? { ...r, ...by } : r)) };
    change(next);
    setFree(null);
    setT(legsOf(joints, data.poses, next)[i].t1);
  };
  const turn = (id: string, v: number) => { setPlaying(false); pick(id); setFree({ ...pose, [id]: v }); };
  /** 停着的地方和最后一行到的不一样，才有东西可记 */
  const end = legs.at(-1)?.to ?? start;
  const fresher = own.some((j) => Math.abs(pose[j.id] - end[j.id]) > 1e-9);
  const record = () => {
    const from = end;
    const to = Object.fromEntries(own.filter((j) => Math.abs(pose[j.id] - from[j.id]) > 1e-9).map((j) => [j.id, pose[j.id]]));
    if (!Object.keys(to).length) return;
    const next = { ...motion, rows: [...motion.rows, { to, seconds: SECONDS }] };
    change(next);
    setFresh(next.rows.length - 1);
    setTaken('');
    setFree(null);
    setT(secondsOf(legsOf(joints, data.poses, next)));
  };
  /** 起了名字的就是一个姿势，以后别的行也能用 */
  const naming = (i: number, typed: string) => {
    const name = typed.trim();
    if (!name) return setFresh(null);
    // 用过的名字不能盖掉：别的行也在用它，盖了那几行就悄悄变了
    if (Object.hasOwn(data.poses, name)) return setTaken(name);
    setFresh(null);
    setTaken('');
    setData((d) => ({ ...d, poses: { ...d.poses, [name]: legs[i].to } }));
    setRow(i, { to: name });
  };
  const rowName = (i: number) => {
    const { to } = motion.rows[i];
    return typeof to === 'string' ? to : turnsText(joints, legs[i]) || '停着';
  };

  const at = useMemo(() => {
    const placed = posesOf(joints, angles);
    return (part: string) => (onHit && hit?.poses.get(part)) || placed(part);
  }, [joints, angles, onHit, hit]);
  const links = useMemo(() => linksOf(joints, angles), [joints, angles]);
  const role = (part: string): Role => {
    if (past && hit!.parts.includes(part)) return 'fail';
    return onHit ? 'dim' : 'plain';
  };
  const holding = (id: string) => joints.find((j) => j.moves.includes(id));
  const active = !onHit && !playing && picked ? joints.find((j) => j.id === picked) : undefined;
  const [labels, look] = useMemo(() => [
    onHit ? [{ at: hit!.point, lines: [hit!.names.join(' 碰 '), hit!.at], tone: 'bad' as const }] : [],
    onHit ? { key: `hit${hit!.t}`, parts: [...hit!.parts], at: hit!.point } : { key: 'all', parts: [], poses: [...legs.flatMap((l) => [l.from, l.to]), ...Object.values(data.poses)].map((a) => posesOf(joints, anglesOf(joints, a))) },
  ], [onHit, hit, legs, data.poses, joints]);

  const narrow = useNarrow();
  const head = useRef<HTMLElement>(null);
  const root = useRef<HTMLElement>(null);
  const h = useRect(head);
  const box = useRect(root);
  const [stop, setStop] = useState<Stop>('half');
  const stops = useMemo(() => ({ low: 88, half: Math.max(88, Math.round(box.height * 0.42)), full: Math.max(88, Math.round(box.height - 56)) }), [box.height]);
  const low = stop === 'low' ? stops.low : stops.half;
  const insets = useMemo(() => (narrow ? { top: h.height + 16, right: 8, bottom: low, left: 8 } : INSETS), [narrow, h.height, low]);
  const clock = `${onHit ? sec(t, true) : t.toFixed(1)} / ${total.toFixed(1)} 秒`;
  const bad = onHit ? hit!.joints : [];
  const hand = joints.filter((j) => j.follows);
  const stage = (
    <MoveStage
      data={data} at={at} role={role} labels={labels} look={look} insets={insets}
      joint={active && !narrow ? { j: active, base: links.get(holding(active.base)?.id ?? '') ?? HERE, now: angles[active.id], limits: active.limits ?? [null, null] } : null}
      onTurn={(v) => turn(active!.id, v)}
      onPick={(part) => {
        const j = part ? holding(part) : undefined;
        pick(j ? j.follows?.joint ?? j.id : null);
      }}
    />
  );
  const header = (
    <header className="card as-head mv-head" ref={head}>
      <div>
        <button className="icon-btn" aria-label="回去" onClick={back}><Icon name="back" size={20} /></button>
        <p className="muted small">{narrow ? /（([^，）]+)/.exec(data.name)?.[1] ?? data.name : data.name} · {motion.name}{told.items.length > 0 && (narrow ? ' · 样例，事先查好的' : ' · 样例，结果是事先查好的')}</p>
      </div>
      <h1 className="as-state"><StatusMark mark={told.mark} size={22} />{told.head}</h1>
      <p className="sr-only" role="status">{told.head}{onHit && `，停在第 ${sec(t, true)} 秒`}</p>
    </header>
  );
  const choose = <Menu label={motion.name} value={motion.name} items={[...new Set(data.motions.map((m) => m.motion.name))].map((n) => ({ id: n, name: n }))} onPick={(n) => load(data.motions.find((m) => m.motion.name === n)!.motion)} />;
  const card = (
    <GistCard
      mark={told.mark} word={told.word} why={told.why} how={told.how ? { text: told.how, tried: '' } : null} more="" open={[free && told.items.length ? '现在摆的样子没查' : '', told.open].filter(Boolean).join('；')} opened={opened} onOpen={setOpened} plain={!told.items.length}
      act={told.better ? <button className="btn" onClick={() => { setUndo({ from: motion, to: told.better! }); load(told.better!); }}>改成这样</button> : undo?.to === motion ? <button className="btn" onClick={() => load(undo.from)}>改回去</button> : !told.items.length && <p className="mv-acts"><a className="btn" href={setupPath()} target="_blank" rel="noreferrer">怎么装</a><button className="btn" onClick={() => load(base)}>改回去</button></p>}
      foot={told.items.length > 0 && !opened && <CopyButton text={() => copyText(data, motion, told)} />}
    >
      <ul className="mv-items">
        {[...told.items].sort((a, b) => severity(itemMark(a)) - severity(itemMark(b))).map((i) => <li key={i.id}><StatusMark mark={itemMark(i)} /><p><b>{i.title}</b><span className="small muted">{i.summary.replace(/^未查：/, '')}</span></p></li>)}
        <li className="small muted">线、受力、起步急停，引擎还不会查</li>
      </ul>
    </GistCard>
  );
  const player = (
    <>
      <button className="mv-play" aria-label={playing ? '暂停' : '播放'} disabled={!total} onClick={play}><Icon name={playing ? 'pause' : 'play'} size={22} /></button>
      {!narrow && <span className="mv-clock">{clock}</span>}
      <Timeline legs={legs} names={motion.rows.map((_, i) => rowName(i))} told={told} t={t} onSeek={seek} />
      {narrow && <span className="mv-clock small">{clock}</span>}
    </>
  );

  if (narrow) {
    return (
      <main className="mv mv-narrow" ref={root}>
        {stage}
        {header}
        <Sheet label="查出来怎么样" stop={stop} onStop={setStop} stops={stops} head={<div className="mv-tools">{player}</div>}>
          <section className="mv-told" aria-label="查出来怎么样">{card}</section>
          <div className="mv-last">{choose}<p className="small muted">{data.name}<br />改动作请用电脑</p></div>
        </Sheet>
      </main>
    );
  }
  return (
    <main className="assemble mv">
      {stage}
      {header}

      <aside className="card as-parts mv-joints" aria-label="关节">
        <h2>关节</h2>
        <ul>
          {own.map((j) => {
            const [lo, hi] = j.limits ?? [-180, 180];
            const v = angles[j.id];
            return (
              <li key={j.id} className={bad.includes(j.id) ? 'slide bad' : picked === j.id ? 'slide on' : 'slide'}>
                <p><span>{nameOf(j)}</span><b>{deg(v)}</b></p>
                <input type="range" min={lo} max={hi} step="any" value={v} aria-label={nameOf(j)} aria-valuetext={deg(v)} onChange={(e) => turn(j.id, Math.max(lo, Math.min(hi, Math.round(Number(e.target.value)))))} />
                <p className="small muted"><span>{deg(lo)}</span><span>{deg(hi)}</span></p>
              </li>
            );
          })}
        </ul>
        {hand.length > 0 && (
          <div className="mv-foot small muted">
            <button aria-expanded={more} onClick={() => setMore(!more)}>跟着{nameOf(joints.find((j) => j.id === hand[0].follows!.joint)!)}转的 {hand.length} 个 {more ? '︿' : '›'}</button>
            {more && hand.map((j) => <p key={j.id}><span>{nameOf(j)}</span><span>{deg(angles[j.id])}</span></p>)}
          </div>
        )}
      </aside>

      <div className="mv-side">
        <section className="card mv-told" aria-label="查出来怎么样">{card}</section>
        <section className="card mv-table" aria-label="动作">
          <header>
            {choose}
            <span className="small muted">一共 {sec(total)} 秒</span>
          </header>
          <table>
            <thead className="small muted"><tr><th colSpan={2}>到哪</th><th>用几秒</th><th>停几秒</th><th /></tr></thead>
            <tbody>
              <tr><td className="muted">开始</td><td><button onClick={() => seek(0)}>{typeof motion.start === 'string' ? motion.start : '画的样子'}</button></td><td /><td /><td /></tr>
              {motion.rows.map((r, i) => (
                <tr key={i} className={[told.rows[i] === 'fail' && 'bad', fresh === i && 'fresh'].filter(Boolean).join(' ')}>
                  <td className="muted">{told.items.length > 0 && told.rows[i] !== 'pass' ? <StatusMark mark={told.rows[i]} /> : i + 1}</td>
                  <td>{fresh === i ? <input className="mv-row" autoFocus placeholder={rowName(i)} aria-label={`第 ${i + 1} 行的名字`} aria-invalid={!!taken} onChange={() => setTaken('')} onBlur={(e) => e.target.value.trim() && naming(i, e.target.value)} onKeyDown={(e) => e.key === 'Enter' && naming(i, e.currentTarget.value)} /> : <button onClick={() => seek(legs[i].t1)}>{rowName(i)}</button>}</td>
                  {(['seconds', 'hold'] as const).map((k) => <td key={k}><Seconds label={`第 ${i + 1} 行${k === 'hold' ? '停' : '用'}几秒`} value={k === 'hold' ? r.hold ?? 0 : r.seconds ?? Math.round((legs[i].t1 - legs[i].t0) * 10) / 10} zero={k === 'hold'} onChange={(v) => retime(i, k === 'hold' ? { hold: v } : { seconds: v, speed: undefined })} /></td>)}
                  <td><button className="icon-btn" aria-label={`去掉第 ${i + 1} 行`} onClick={() => { change({ ...motion, rows: motion.rows.filter((_, x) => x !== i) }); setFresh(null); setT((x) => Math.min(x, legs[i].t0)); }}><Icon name="close" /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {taken && fresh !== null && <p className="small bad-text" role="alert">「{taken}」用过了，换一个名字</p>}
          <button className="btn solid" disabled={playing || !fresher} onClick={record}>＋ 记下现在的样子</button>
        </section>
      </div>

      <footer className="card mv-bar">
        {player}
        <Menu label={`${speed} 倍`} value={speed} items={SPEEDS.map((s) => ({ id: s, name: `${s} 倍` }))} onPick={setSpeed} />
      </footer>
    </main>
  );
}

/** 打到一半的（空的、「0」）先留着，离开时还不成数就回到原来的 */
function Seconds({ label, value, zero, onChange }: { label: string; value: number; zero: boolean; onChange: (v: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <input
      type="number" min="0" step="0.5" value={draft ?? value} aria-label={label} onBlur={() => setDraft(null)}
      onChange={(e) => {
        setDraft(e.target.value);
        const v = Number(e.target.value);
        if (e.target.value !== '' && (v > 0 || (zero && v === 0))) onChange(v);
      }}
    />
  );
}

const copyText = (d: Bundle, m: Motion, told: ReturnType<typeof tell>) => [
  `零件：${d.name}`, `动作（pac.motion/1）：${JSON.stringify(m)}`, `用到的姿势：${JSON.stringify(Object.fromEntries([m.start, ...m.rows.map((r) => r.to)].flatMap((x) => (typeof x === 'string' ? [[x, d.poses[x]]] : []))))}`, `结果：${told.head}。${told.why}`, told.how && `办法：${told.how}`, told.open, ...told.items.map((i) => `- ${i.title}：${i.status_zh}。${i.summary}`), '线、受力、起步急停，引擎还不会查。',
].filter(Boolean).join('\n');
