// 动起来：拖关节、记下姿势排成动作、播放，看哪一刻碰上。结果都是引擎查的，这里只放。
import { type CSSProperties, type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { HERE } from '../assemble/pose';
import { severity } from '../model/model';
import type { Label, Role } from '../model/scene';
import type { Pose, Vec3 } from '../model/types';
import { useNarrow, useRect, useTight } from '../pages/useLayout';
import { back, setupPath } from '../route';
import type { Insets } from '../three/viewer';
import { CopyButton } from '../ui/CopyForAi';
import { Feedback } from '../ui/Feedback';
import { GistCard } from '../ui/GistCard';
import { Icon } from '../ui/icons';
import { Menu } from '../ui/Menu';
import { type Stop, Sheet } from '../ui/Sheet';
import { StatusMark } from '../ui/StatusMark';
import { MotionFiles } from './MotionFiles';
import { MotionText } from './MotionText';
import { MoveStage, type MoveStageProps, type Pivot } from './MoveStage';
import { Timeline } from './Timeline';
import { type Angles, type Joint, type Motion, angleAt, anglesOf, driven, legsOf, linksOf, nameOf, posesOf, secondsOf, times } from './motion';
import { type Bundle, type MotionReport, type Now, deg, itemMark, itemText, sec, tell, turnsText } from './result';

const INSETS: Insets = { top: 24, right: 420, bottom: 124, left: 288 };
const TIGHT: Insets = { ...INSETS, top: 120, right: 348, left: 272 };
/** 关节那栏收起来以后，左边只剩一个小卡 */
const FOLDED: Insets = { ...TIGHT, left: 132 };
const SPEEDS = ['0.25', '0.5', '1', '2'];
/** 记下的一行先给这么多秒 */
const SECONDS = 2;

/** 正在设关节：3D 和四块卡换成它给的，别的照旧 */
export interface Setting {
  small: string;
  big: string;
  /** 说不准跟谁走的，描虚线 */
  asking: string[];
  /** 没有就是还在挑孔 */
  joint: { j: Joint; now: number; limits: [number | null, number | null]; onTurn: (v: number) => void } | null;
  role: (part: string) => Role;
  onPick: (part: string | null, at?: Vec3) => void;
  ground?: MoveStageProps['ground'];
  path?: Vec3[];
  labels?: Label[];
  pivots?: { list: Pivot[]; onHover: (part: string) => void; onChoose: (p: Pivot) => void; lit: string | null };
  left: ReactNode;
  side: ReactNode;
  bar: ReactNode;
}
export interface MoveTableProps {
  data: Bundle;
  motion: Motion;
  onChange: (m: Motion, poses?: Bundle['poses']) => void;
  checked: MotionReport | null;
  /** 样例页上：换成看自己的零件 */
  onOwn?: () => void;
  /** 自己的零件才有 */
  own?: {
    /** 还没有结果时说什么；null 是有结果 */
    now: Now | null;
    /** 查的时候少算了什么，一句一行；有就不给绿勾 */
    partial: string[];
    /** 跟着转的件还是猜的那几个关节；有就不给绿勾 */
    guess: string[];
    act: ReactNode;
    /** 头里右边的「拼装｜动起来」 */
    pages: ReactNode;
    /** 关节名字后面的「改」 */
    onJoint: (id: string) => void;
    /** 引擎说不知道跟谁走的：去问 */
    onAsk: (parts: string[]) => void;
    /** 去填重量和电压 */
    onLoad: () => void;
    /** 左栏最上面 */
    top: ReactNode;
    foot: ReactNode;
    undo: ReactNode;
    setting: Setting | null;
  };
}

export function MoveTable({ data, motion, onChange, checked, onOwn, own: mine }: MoveTableProps) {
  const { joints } = data;
  const own = useMemo(() => driven(joints), [joints]);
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
  /** 点过的那一行，拖了以后能换掉它；-1 是开始 */
  const [chosen, choose1] = useState<number | null>(null);
  const [taken, setTaken] = useState('');
  const [opened, setOpened] = useState(false);
  /** 动作表换成几行字来改 */
  const [words, setWords] = useState(false);
  /** 哪个关节带着的正展开 */
  const [more, setMore] = useState<string | null>(null);
  /** 正拖着的那一行、停在哪一行上 */
  const [dragged, setDragged] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);

  const legs = useMemo(() => legsOf(joints, data.poses, motion), [joints, data.poses, motion]);
  // 从外面撤销掉的那一行，不能再点着
  useEffect(() => {
    if (chosen !== null && chosen >= motion.rows.length) choose1(null);
    if (fresh !== null && fresh >= motion.rows.length) setFresh(null);
  }, [motion.rows.length]);
  const total = secondsOf(legs);
  const told = useMemo(() => tell(motion, legs, data, checked, mine?.now, mine?.partial, mine?.guess), [motion, legs, data, checked, mine?.now?.word, mine?.now?.why, mine?.partial.join(), mine?.guess.join()]);
  const { hit } = told;
  /** 一行都没有的，停在开始的姿势 */
  const start = useMemo(() => legsOf(joints, data.poses, { start: motion.start, rows: [{ to: {} }] })[0].to, [joints, data.poses, motion.start]);
  /** 停在碰上的那一刻；已经放过去了的，两个件一直红着 */
  const onHit = !free && !!hit && Math.abs(t - hit.t) < 0.005;
  // 那一刻是几度照引擎说的写，不拿取过整的秒数再算一遍
  const pose = free ?? (onHit ? { ...angleAt(legs, t), ...Object.fromEntries(own.map((j) => [j.id, hit!.angles[j.id] ?? angleAt(legs, t)[j.id]])) } : legs.length ? angleAt(legs, t) : start);
  const angles = useMemo(() => anglesOf(joints, pose), [joints, JSON.stringify(pose)]);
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
  const seek = (x: number, row: number | null = null) => { setPlaying(false); setFree(null); setT(x); choose1(row); };
  const play = () => {
    setFree(null);
    if (t >= total - 0.005) setT(0);
    setPlaying(!playing);
  };

  const load = (m: Motion) => { change(m); setBase(m); setT(0); setFree(null); setFresh(null); choose1(null); };
  const change = (m: Motion, poses?: Bundle['poses']) => { onChange(m, poses); setPlaying(false); };
  /** 改了几秒，手臂留在这一行到的地方 */
  const retime = (i: number, by: Partial<Motion['rows'][number]>) => {
    const next = { ...motion, rows: motion.rows.map((r, k) => (k === i ? { ...r, ...by } : r)) };
    change(next);
    setFree(null);
    setT(legsOf(joints, data.poses, next)[i].t1);
  };
  /** 点过一行又拖了的，把那一行换成现在的样子 */
  const replace = (i: number) => {
    const to = Object.fromEntries(own.filter((j) => i < 0 || Math.abs(pose[j.id] - legs[i].from[j.id]) > 1e-9).map((j) => [j.id, pose[j.id]]));
    const next = i < 0 ? { ...motion, start: to } : { ...motion, rows: motion.rows.map((r, k) => (k === i ? { ...r, to } : r)) };
    change(next);
    setFree(null);
    setT(i < 0 ? 0 : legsOf(joints, data.poses, next)[i].t1);
  };
  /** 第 from 行挪到第 to 行的位置 */
  const reorder = (from: number, to: number) => {
    if (to < 0 || to >= motion.rows.length || to === from) return;
    const rows = motion.rows.filter((_, k) => k !== from);
    rows.splice(to, 0, motion.rows[from]);
    change({ ...motion, rows });
    setFresh(null);
    seek(legsOf(joints, data.poses, { ...motion, rows })[to].t1, to);
  };
  const turn = (id: string, v: number) => { setPlaying(false); pick(id); setFree({ ...pose, [id]: v }); };
  /** 停着的地方和最后一行到的不一样，才有东西可记 */
  const end = legs.at(-1)?.to ?? start;
  const fresher = own.some((j) => Math.abs(pose[j.id] - end[j.id]) > 1e-9);
  const record = () => {
    choose1(null);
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
    change({ ...motion, rows: motion.rows.map((r, k) => (k === i ? { ...r, to: name } : r)) }, { ...data.poses, [name]: legs[i].to });
  };
  const rowName = (i: number) => {
    const { to } = motion.rows[i];
    return typeof to === 'string' ? to : turnsText(joints, legs[i]) || '停着';
  };

  const setting = mine?.setting ?? null;
  /** 台上摆的位置，再跟着关节走 */
  const stood = (move: (part: string) => Pose) => (part: string) => {
    const p = data.parts[part].pose;
    return p ? times(move(part), p) : move(part);
  };
  const turning = setting?.joint;
  const shown = useMemo(() => (setting ? anglesOf(joints, turning ? { [turning.j.id]: turning.now } : {}) : angles), [!!setting, turning?.j.id, turning?.now, joints, angles]);
  const stop1 = onHit && !setting;
  const at = useMemo(() => {
    const placed = posesOf(joints, shown);
    return stood((part) => (stop1 && hit?.poses.get(part)) || placed(part));
  }, [joints, shown, stop1, hit, data.parts]);
  const links = useMemo(() => linksOf(joints, shown), [joints, shown]);
  const role = (part: string): Role => {
    if (setting) return setting.role(part);
    if (past && hit!.parts.includes(part)) return 'fail';
    return onHit ? 'dim' : 'plain';
  };
  const holding = (id: string) => joints.find((j) => j.moves.includes(id));
  const active = turning ? turning.j : setting ? undefined : !onHit && !playing && picked ? joints.find((j) => j.id === picked) : undefined;
  const [labels, look] = useMemo(() => [
    stop1 ? [{ at: hit!.point, lines: [hit!.names.join(' 碰 '), hit!.at], tone: 'bad' as const }] : [],
    stop1 ? { key: `hit${hit!.t}`, parts: [...hit!.parts], at: hit!.point } : { key: setting?.ground ? 'ground' : 'all', parts: [], poses: [start, ...legs.flatMap((l) => [l.from, l.to]), ...Object.values(data.poses)].map((a) => stood(posesOf(joints, anglesOf(joints, a)))) },
  ], [stop1, hit, legs, data.poses, joints, data.parts, !!setting?.ground]);

  const narrow = useNarrow();
  const tight = useTight();
  /** 小窗口里收起关节那栏，给 3D 让地方 */
  const [fold, setFold] = useState(false);
  const folded = tight && fold && !setting;
  const head = useRef<HTMLElement>(null);
  const root = useRef<HTMLElement>(null);
  const h = useRect(head);
  const box = useRect(root);
  const [stop, setStop] = useState<Stop>('half');
  const stops = useMemo(() => ({ low: 88, half: Math.max(88, Math.round(box.height * 0.42)), full: Math.max(88, Math.round(box.height - 56)) }), [box.height]);
  const low = stop === 'low' ? stops.low : stops.half;
  const insets = useMemo(() => (narrow ? { top: h.height + 16, right: 8, bottom: low, left: 8 } : folded ? FOLDED : tight ? TIGHT : INSETS), [narrow, tight, folded, h.height, low]);
  const clock = `${onHit ? sec(t, true) : t.toFixed(1)} / ${total.toFixed(1)} 秒`;
  const bad = onHit ? hit!.joints : [];
  const stage = (
    <MoveStage
      data={data} at={at} role={role} asking={setting?.asking} labels={setting?.labels ?? labels} look={look} insets={insets}
      joint={active && !narrow ? { j: active, base: links.get(holding(active.base)?.id ?? '') ?? HERE, now: shown[active.id], limits: turning?.limits ?? active.limits ?? [null, null] } : null}
      onTurn={(v) => (turning ? turning.onTurn(v) : turn(active!.id, v))} pivots={setting?.pivots} ground={setting?.ground} path={setting?.path} keep={!!mine}
      onPick={(part, at) => {
        if (setting) return setting.onPick(part, at);
        const j = part ? holding(part) : undefined;
        pick(j ? j.follows?.joint ?? j.id : null);
      }}
    />
  );
  const header = (
    <header className="card as-head mv-head" ref={head}>
      <div>
        <button className="icon-btn" aria-label="回去" onClick={back}><Icon name="back" size={20} /></button>
        <p className="muted small">{setting ? setting.small : <>{narrow ? /（([^，）]+)/.exec(data.name)?.[1] ?? data.name : data.name} · {motion.name}</>}{!mine && told.items.length > 0 && (narrow ? ' · 样例，事先查好的' : ' · 样例，结果是事先查好的')}</p>
        {mine?.pages}
        {onOwn && <button className="btn as-move" onClick={onOwn}>用自己的零件</button>}
      </div>
      <h1 className="as-state">{setting ? setting.big : <><StatusMark mark={told.mark} size={22} />{told.head}</>}</h1>
      <p className="sr-only" role="status">{setting ? setting.big : told.head}{stop1 && `，停在第 ${sec(t, true)} 秒`}</p>
    </header>
  );
  const names = [...new Set(data.motions.map((m) => m.motion.name))];
  // 只有一段的时候没得选，不给下拉
  const choose = mine || names.length < 2 ? <h2>{motion.name}</h2> : <Menu label={<><span className="muted">动作</span> {motion.name}</>} value={motion.name} items={names.map((n) => ({ id: n, name: n }))} onPick={(n) => load(data.motions.find((m) => m.motion.name === n)!.motion)} />;
  const card = (
    <GistCard
      mark={told.mark} word={told.word} why={told.why} how={told.how ? { text: told.how, tried: '' } : null} more="" bad={told.bad} open={[free && told.items.length ? '现在摆的样子没查' : '', told.open].filter(Boolean).join('；')} opened={opened} onOpen={(on) => {
        setOpened(on);
        if (on && narrow) setStop('full');
        // 细节在下面，点开就滚过去
        if (on) setTimeout(() => root.current?.querySelector('.gist-toggle')?.scrollIntoView?.({ block: 'start' }), narrow ? 350 : 0);
      }} plain={!told.items.length}
      act={told.better ? <button className="btn" onClick={() => { setUndo({ from: motion, to: told.better! }); load(told.better!); }}>改成这样</button> : undo?.to === motion ? <button className="btn" onClick={() => load(undo.from)}>改回去</button> : mine && told.fix && !('load' in told.fix && mine.act) ? <button className="btn" onClick={() => ('ask' in told.fix! ? mine.onAsk(told.fix.ask) : 'load' in told.fix! ? mine.onLoad() : mine.onJoint(told.fix!.joint))}>{'ask' in told.fix ? '去说' : 'load' in told.fix ? '去补' : '去改'}</button> : mine ? mine.act : !told.items.length && <p className="mv-acts"><a className="btn" href={setupPath()} target="_blank" rel="noreferrer">怎么装</a><button className="btn" onClick={() => load(base)}>改回去</button></p>}
      foot={<>{told.never && <p className="small muted mv-never">{told.never}</p>}{told.items.length > 0 && !opened && <span className="copy-row"><CopyButton text={() => copyText(data, motion, told)} /><Feedback step="动起来" /></span>}</>}
    >
      {told.by && <p className="small muted mv-by">{told.by}</p>}
      <ul className="mv-items">
        {[...told.items].sort((a, b) => severity(itemMark(a)) - severity(itemMark(b))).map((i) => <li key={i.id}><StatusMark mark={itemMark(i)} /><p><b>{i.title}</b><span className="small muted">{shorter(itemText(i, data.fill))}</span></p></li>)}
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

  if (setting) {
    return (
      <main className="assemble mv" style={{ '--below': `${h.height + 28}px` } as CSSProperties}>
        {stage}
        {header}
        {setting.left}
        {setting.side && <div className="mv-side">{setting.side}</div>}
        {setting.bar && <footer className={setting.joint ? 'card mv-bar' : 'card mv-bar short'}>{setting.bar}</footer>}
      </main>
    );
  }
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
  const edit = (j: Joint) => mine && <button className="mv-edit small" aria-label={`改${nameOf(j)}这个关节`} onClick={() => mine.onJoint(j.id)}>改</button>;
  return (
    <main className="assemble mv" style={{ '--below': `${h.height + 28}px` } as CSSProperties}>
      {stage}
      {header}

      <aside className={folded ? 'card as-parts mv-joints folded' : 'card as-parts mv-joints'} aria-label="关节">
        {!folded && mine?.top}
        <h2>关节{tight && <button className="link small" aria-expanded={!folded} aria-label={folded ? '展开关节' : '收起关节'} onClick={() => setFold(!fold)}>{folded ? '展开' : '收起'}</button>}</h2>
        {!folded && <ul>
          {own.map((j) => {
            const [lo, hi] = j.limits ?? [-180, 180];
            const v = angles[j.id];
            const led = joints.filter((x) => x.follows?.joint === j.id);
            return (
              <li key={j.id} className={bad.includes(j.id) ? 'slide bad' : picked === j.id ? 'slide on' : 'slide'}>
                <p><span>{nameOf(j)}{edit(j)}</span><b>{deg(v)}</b></p>
                <input type="range" min={lo} max={hi} step="any" value={v} aria-label={nameOf(j)} aria-valuetext={deg(v)} onChange={(e) => turn(j.id, Math.max(lo, Math.min(hi, Math.round(Number(e.target.value)))))} />
                <p className="small muted"><span>{deg(lo)}</span><span>{deg(hi)}</span></p>
                {led.length > 0 && <button className="link small mv-led" aria-expanded={more === j.id} aria-label={`${nameOf(j)}带着 ${led.length} 个`} onClick={() => setMore(more === j.id ? null : j.id)}>带着 {led.length} 个 {more === j.id ? '︿' : '›'}</button>}
                {more === j.id && led.map((x) => <p key={x.id} className="small muted"><span>{nameOf(x)}{edit(x)}</span><span>{deg(angles[x.id])}</span></p>)}
              </li>
            );
          })}
        </ul>}
        {!folded && mine?.foot}
      </aside>

      <div className="mv-side">
        <section className="card mv-told" aria-label="查出来怎么样">{card}</section>
        <section className="card mv-table" aria-label="动作">
          <header>
            {choose}
            <span className="small muted">一共 {sec(total)} 秒</span>
            {mine && own.length > 0 && !words && <><button className="btn" onClick={() => setWords(true)}>写成字</button><MotionFiles motion={motion} joints={joints} poses={data.poses} onLoad={load} /></>}
          </header>
          {words ? <MotionText motion={motion} joints={joints} poses={data.poses} onUse={(m) => { setWords(false); load(m); }} onClose={() => setWords(false)} /> : <>
          <table>
            <thead className="small muted"><tr><th colSpan={2}>到哪</th><th>用几秒</th><th>停几秒</th><th /></tr></thead>
            <tbody>
              <tr><td className="muted">开始</td><td><button aria-pressed={chosen === -1} onClick={() => seek(0, -1)}>{typeof motion.start === 'string' ? motion.start : '画的样子'}</button></td><td /><td /><td /></tr>
              {motion.rows.map((r, i) => (
                <tr
                  key={i} className={[told.rows[i] === 'fail' && 'bad', (fresh === i || chosen === i) && 'fresh', over === i && 'over'].filter(Boolean).join(' ')}
                  onDragOver={(e) => { if (dragged !== null) { e.preventDefault(); setOver(i); } }} onDrop={(e) => { e.preventDefault(); if (dragged !== null) reorder(dragged, i); setDragged(null); setOver(null); }}
                >
                  <td className="muted">
                    <button
                      className="mv-grip" draggable={motion.rows.length > 1} aria-label={`第 ${i + 1} 行，按上下键挪`} onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; setDragged(i); }} onDragEnd={() => { setDragged(null); setOver(null); }}
                      onKeyDown={(e) => { const by = { ArrowUp: -1, ArrowDown: 1 }[e.key]; if (by) { e.preventDefault(); reorder(i, i + by); (e.currentTarget.closest('tbody')!.querySelectorAll<HTMLElement>('.mv-grip')[i + by])?.focus(); } }}
                    >{i + 1}{told.items.length > 0 && told.rows[i] !== 'pass' && <StatusMark mark={told.rows[i]} size={16} />}</button>
                  </td>
                  <td>{fresh === i ? <input className="mv-row" autoFocus placeholder={rowName(i)} aria-label={`第 ${i + 1} 行的名字`} aria-invalid={!!taken} onChange={() => setTaken('')} onBlur={(e) => e.target.value.trim() && naming(i, e.target.value)} onKeyDown={(e) => e.key === 'Enter' && naming(i, e.currentTarget.value)} /> : <button aria-pressed={chosen === i} onClick={() => seek(legs[i].t1, i)}>{rowName(i)}</button>}</td>
                  {(['seconds', 'hold'] as const).map((k) => <td key={k}><Seconds label={`第 ${i + 1} 行${k === 'hold' ? '停' : '用'}几秒`} value={k === 'hold' ? r.hold ?? 0 : r.seconds ?? Math.round((legs[i].t1 - legs[i].t0) * 10) / 10} zero={k === 'hold'} onChange={(v) => retime(i, k === 'hold' ? { hold: v } : { seconds: v, speed: undefined })} /></td>)}
                  <td><button className="icon-btn" aria-label={`去掉第 ${i + 1} 行`} onClick={() => { change({ ...motion, rows: motion.rows.filter((_, x) => x !== i) }); setFresh(null); choose1(null); setT((x) => Math.min(x, legs[i].t0)); }}><Icon name="close" /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {taken && fresh !== null && <p className="small bad-text" role="alert">「{taken}」用过了，换一个名字</p>}
          <div className="mv-acts">
            <button className="btn solid" disabled={playing || !fresher} onClick={record}>＋ 记下现在的样子</button>
            {chosen !== null && chosen < legs.length && free && !playing && <button className="btn" onClick={() => replace(chosen)}>{chosen < 0 ? '改成从这开始' : `换掉第 ${chosen + 1} 行`}</button>}
          </div>
          </>}
        </section>
      </div>

      <footer className="card mv-bar">
        {mine?.undo}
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
        if (e.target.value !== '' && (v >= 0.001 || (zero && v === 0))) onChange(v);
      }}
    />
  );
}

/** 「肩的舵机没写行程；肘的舵机没写行程」合成一句 */
const shorter = (t: string) => t.replace(/^未查：/, '').replace(/[^；]+的舵机(没写[^；]+)(；[^；]+的舵机\1)+/, (all, what: string) => `${all.split('；').map((x) => x.split('的舵机')[0]).join('、')}的舵机${what}`);

const copyText = (d: Bundle, m: Motion, told: ReturnType<typeof tell>) => [
  `零件：${d.name}`, `动作（pac.motion/1）：${JSON.stringify(m)}`, `用到的姿势：${JSON.stringify(Object.fromEntries([m.start, ...m.rows.map((r) => r.to)].flatMap((x) => (typeof x === 'string' ? [[x, d.poses[x]]] : []))))}`, `结果：${told.head}。${told.why}`, told.how && `办法：${told.how}`, ...told.bad.map((b) => b.text), told.open, ...told.items.map((i) => `- ${i.title}：${i.status_zh}。${i.summary}`), told.by, told.never,
].filter(Boolean).join('\n');
